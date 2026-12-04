"""Offline resource bytes and synthetic Notepad-shape fixtures. Never UIA/GUI."""
import ast
import copy
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from integrations.passport_builder.passport_builder import build
from object_repository.semantics import read_label, validate_policy
from tools.offline_notepad_resources import (Reader, ROLES, parse_dialog, parse_menu,
                                             prepare_policies, read_resources)


def text(value):
    return value.encode('utf-16-le') + b'\0\0'


def baseline():
    items = [{'type': 'MenuItem', 'automationId': '', 'className': '', 'children': []} for _ in range(5)]
    bar = {'type': 'MenuBar', 'automationId': 'MenuBar', 'className': '', 'children': items}
    root = {'type': 'Window', 'automationId': '', 'className': 'Notepad', 'children': [bar]}
    source = {'windows': [{'elements': [root]}]}
    result = build({'sample-01': source, 'sample-02': copy.deepcopy(source)})
    result.update(schemaVersion='0.2', application={'id': 'notepad', 'version': '1.0', 'locale': 'und'})
    return result


def resources(prefix):
    return {'menus': {'1': [{'caption': '&' + prefix + key, 'commandId': None,
                            'children': [{'caption': prefix + '-command', 'commandId': command, 'children': []}]}
                           for key, command in ROLES.items()]}}


class ResourceTests(unittest.TestCase):
    def test_standard_menu_bytes_preserve_unicode_and_command_id(self):
        raw = struct.pack('<HHH', 0, 0, 0x90) + text('&Команда')
        raw += struct.pack('<HH', 0x80, 42) + text('Действие\tCtrl+N')
        result = parse_menu(raw)
        self.assertEqual(result[0]['caption'], '&Команда')
        self.assertEqual(result[0]['children'][0]['commandId'], 42)

    def test_extended_menu_bytes_without_creating_menu(self):
        raw = struct.pack('<HHIIIIH', 1, 4, 0, 0, 0, 10, 0x81) + text('Parent')
        raw += b'\0' * (-len(raw) % 4) + struct.pack('<I', 0)
        raw += struct.pack('<IIIH', 0, 0, 20, 0x80) + text('Child')
        self.assertEqual(parse_menu(raw)[0]['children'][0]['caption'], 'Child')

    def test_extended_dialog_bytes_are_data_not_windows(self):
        raw = struct.pack('<HHIIIHhhhh', 1, 0xffff, 0, 0, 0, 1, 0, 0, 100, 60)
        raw += b'\0\0\0\0' + text('Synthetic Dialog')
        raw += b'\0' * (-len(raw) % 4)
        raw += struct.pack('<IIIhhhhI', 0, 0, 0, 0, 0, 10, 10, 1)
        raw += struct.pack('<HH', 0xffff, 0x80) + text('OK') + b'\0\0'
        data = parse_dialog(raw)
        self.assertEqual(data['caption'], 'Synthetic Dialog')
        self.assertEqual(data['controls'][0]['id'], 1)
        self.assertEqual(data['controls'][0]['class'], {'ordinal': 128})

    def test_malformed_and_oversize_resources_rejected(self):
        for raw in (b'', b'\0\0', struct.pack('<HH', 99, 0), struct.pack('<HHH', 0, 0, 0x90) + b'A\0'):
            with self.assertRaises((ValueError, UnicodeError)):
                parse_menu(raw)
        with self.assertRaisesRegex(ValueError, 'BYTE_LIMIT'):
            Reader(b' ' * 1_000_001)

    def test_native_loader_uses_data_flags_and_frees_without_ui(self):
        api = SimpleNamespace(LoadLibraryEx=Mock(return_value=123), EnumResourceNames=Mock(return_value=[]), FreeLibrary=Mock())
        with patch.dict(sys.modules, {'win32api': api}):
            result = read_resources('synthetic.mui')
        api.LoadLibraryEx.assert_called_once_with('synthetic.mui', 0, 0x22)
        api.FreeLibrary.assert_called_once_with(123)
        self.assertEqual(result['errors'], [])


class PolicyTests(unittest.TestCase):
    def test_reviewed_policy_has_no_names_or_unconfirmed_contexts(self):
        reviewed, proposed, refs = prepare_policies(baseline(), resources('RU'), resources('EN'))
        validate_policy(reviewed)
        validate_policy(proposed)
        self.assertEqual(set(reviewed['contexts']), {'main'})
        self.assertEqual(reviewed['contexts']['main']['nameRules'], [])
        self.assertFalse(reviewed['contexts']['main']['staticContextConfirmed'])
        self.assertEqual(set(refs), {'ru-RU', 'en-US'})
        self.assertEqual(len(proposed['contexts']['main']['nameRules'][0]['allowedNames']), 20)
        self.assertFalse(proposed['contexts']['main']['nameRules'][0]['meaningConfirmed'])
        self.assertFalse(proposed['contexts']['main']['nameRules'][0]['noDynamicCommandsConfirmed'])

    def test_proposed_menu_selector_cannot_read_popup_recent_or_document_names(self):
        reviewed, proposed, _ = prepare_policies(baseline(), resources('RU'), resources('EN'))
        provider = Mock()
        node = {'type': 'MenuItem', 'automationId': '', 'className': '', 'isOffscreen': False}
        for parent in ({'type': 'Menu', 'automationId': ''}, {'type': 'MenuBar', 'automationId': 'SystemMenuBar'}):
            read_label(provider, None, node, (parent,), proposed['contexts']['main'])
        read_label(provider, None, dict(node, type='Document'), (), proposed['contexts']['main'])
        read_label(provider, None, node, ({'type': 'MenuBar', 'automationId': 'MenuBar'},), reviewed['contexts']['main'])
        provider.static_name.assert_not_called()

    def test_baseline_cannot_silently_substitute_wrong_menubar_shape(self):
        wrong = baseline()
        for row in wrong['catalog'].values():
            if row['type'] == 'MenuItem':
                for state in row['pages'].values(): state['count'] = 6
        with self.assertRaisesRegex(ValueError, 'SCOPE_UNPROVEN'):
            prepare_policies(wrong, resources('RU'), resources('EN'))

    def test_resource_ids_are_not_promoted_to_uia_ids_and_duplicates_rejected(self):
        _, proposed, _ = prepare_policies(baseline(), resources('RU'), resources('EN'))
        self.assertEqual(proposed['contexts']['main']['nameRules'][0]['selector']['automationId'], '')
        bad = resources('RU')
        bad['menus']['1'].append(copy.deepcopy(bad['menus']['1'][0]))
        with self.assertRaises(ValueError):
            prepare_policies(baseline(), bad, resources('EN'))

    def test_resource_helper_has_no_running_window_uia_or_gui_calls(self):
        path = Path(__file__).resolve().parents[1] / 'tools/offline_notepad_resources.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        forbidden = {'Name', 'GetForegroundWindow', 'EnumWindows', 'ControlFromHandle', 'GetRootControl',
                     'LoadMenu', 'LoadMenuIndirect', 'CreateDialog', 'CreateWindow', 'SetForegroundWindow',
                     'Invoke', 'GetText', 'GetClipboardData'}
        self.assertFalse({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & forbidden)
