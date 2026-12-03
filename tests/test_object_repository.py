"""Synthetic only: never query UIA or a real desktop."""
import ast
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

from integrations.passport_builder.passport_builder import build
from object_repository.__main__ import main
from object_repository.data import (MAX_NODES, dump, load_sources, loads, snapshot)
from object_repository.export import (BUILDER_SHA, export_capture, preview,
                                      validate_capture, verify_export)
from object_repository.scan import collect
from object_repository import supervisor
from object_repository.windows import Binding, Provider


def node(identifier='editor', children=None):
    return {'type': 'Edit', 'automationId': identifier, 'className': 'Edit',
            'isEnabled': True, 'isOffscreen': False, 'children': children or [],
            'patterns': {'Text': True, 'Value': None}}


def sample(root=None):
    return {'windows': [{'elements': [root or node()]}]}


def capture():
    return {'schemaVersion': 'capture-1', 'application': {
        'id': 'SyntheticApp', 'version': '1.0', 'locale': 'und',
        'versionSource': 'user_supplied', 'localeSource': 'unknown'},
        'tools': {'scannerVersion': '0.1.0', 'backend': 'offline-projection', 'backendVersion': 'unknown'},
        'context': 'main', 'samples': [sample(), sample()],
        'coverage': [{'truncated': False, 'excludedPasswordBranches': 0} for _ in range(2)]}


class InputTests(unittest.TestCase):
    def test_duplicates_nonfinite_and_bad_encoding_rejected(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                loads(raw)

    def test_nested_types_extra_private_fields_and_limits_rejected(self):
        variants = [dict(node(), name='private'), dict(node(), isEnabled=1),
                    dict(node(), children={}), dict(node(), patterns={'Text': 'yes'})]
        for n in variants:
            with self.assertRaises(ValueError):
                snapshot(sample(n))
        deep = node()
        for _ in range(13):
            deep = node(children=[deep])
        with self.assertRaises(ValueError):
            snapshot(sample(deep))
        with self.assertRaises(ValueError):
            snapshot(sample(node(children=[node() for _ in range(MAX_NODES)])))

    def test_bounded_directory_and_zip_reuse_upstream_shape(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ('one-full.json', 'two-full.json'):
                (root / name).write_bytes(dump(sample()))
            self.assertEqual(len(load_sources(root)), 2)
            archive = root / 'samples.zip'
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('folder/one-full.json', dump(sample()))
            self.assertEqual(list(load_sources(archive)), ['one'])
            for names in (('../one-full.json',), ('a/one-full.json', 'b/one-full.json')):
                with zipfile.ZipFile(archive, 'w') as z:
                    for name in names:
                        z.writestr(name, dump(sample()))
                with self.assertRaises(ValueError):
                    load_sources(archive)

    def test_compression_bomb_and_member_count_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / 'samples.zip'
            with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('one-full.json', b' ' * 500_000)
            with self.assertRaisesRegex(ValueError, 'ZIP_RESOURCE_LIMIT'):
                load_sources(archive)
            with zipfile.ZipFile(archive, 'w') as z:
                for i in range(65):
                    z.writestr(str(i), b'')
            with self.assertRaisesRegex(ValueError, 'ZIP_MEMBER_LIMIT'):
                load_sources(archive)


class ExportTests(unittest.TestCase):
    def test_uses_exact_kit_keys_and_hashes_exact_export_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'author'
            data = capture()
            with self.assertRaisesRegex(ValueError, 'REVIEW_REQUIRED'):
                export_capture(data, out)
            manifest = export_capture(data, out, True)
            passport = loads((out / 'passport.json').read_bytes())
            legacy = build({'sample-01': sample(), 'sample-02': sample()})
            self.assertEqual(set(passport['catalog']), set(legacy['catalog']))
            row = next(iter(passport['catalog'].values()))
            self.assertTrue(row['repeatStable'])
            self.assertEqual(row['patterns']['Text'], {'available': True, 'evidence': 'observed', 'actionTested': False})
            self.assertEqual(row['patterns']['Value']['evidence'], 'unknown')
            self.assertEqual(manifest['passportSha256'], hashlib.sha256((out / 'passport.json').read_bytes()).hexdigest())
            self.assertEqual(verify_export(out), manifest)
            (out / 'passport.json').write_bytes((out / 'passport.json').read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'HASH_MISMATCH'):
                verify_export(out)

    def test_kit_copy_has_recorded_provenance(self):
        path = Path(__file__).resolve().parents[1] / 'integrations/passport_builder/passport_builder.py'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), BUILDER_SHA)

    def test_ambiguity_instability_and_missing_ids_never_become_proven_targets(self):
        data = capture()
        data['samples'][0] = sample(node('root', [node(''), node('duplicate'), node('duplicate')]))
        data['samples'][1] = sample(node('root', [node('')]))
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'author'
            export_capture(data, out, True)
            passport = loads((out / 'passport.json').read_bytes())
            self.assertGreater(passport['coverage']['unstableStructuralGroups'], 0)
            self.assertIn('duplicate', passport['pages']['sample-01']['ambiguousAutomationIds'])
            self.assertTrue(all(not r['meaningVerified'] for r in passport['catalog'].values()))
            self.assertTrue(any(r['automationId'] == '' for r in passport['catalog'].values()))

    def test_private_identifier_branch_removed_without_rewriting_locator(self):
        data = capture()
        private = node('C:\\Users\\Synthetic\\private.txt', [node('child')])
        root = node('root', [private, node('safe')])
        data['samples'] = [sample(root), sample(copy.deepcopy(root))]
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'author'
            manifest = export_capture(data, out, True)
            text = ''.join(p.read_text(encoding='utf-8') for p in out.iterdir())
            self.assertNotIn('private.txt', text)
            self.assertNotIn('Synthetic\\', text)
            self.assertGreater(manifest['coverage']['excludedPrivateNodes'], 0)
            self.assertTrue(manifest['coverage']['truncated'])
            self.assertIn('safe', text)
            self.assertIn('private.txt', preview(data))  # Review is private, not exported.

    def test_metadata_and_capture_cardinality_fail_closed(self):
        data = capture()
        data['application']['version'] = 'C:/private/path'
        with self.assertRaises(ValueError):
            validate_capture(data)
        data = capture()
        data['samples'] = data['samples'][:1]
        with self.assertRaises(ValueError):
            validate_capture(data)


class FakeProvider:
    def check_owner(self, control):
        if control.get('foreign'):
            raise ValueError('FOREIGN')

    def password(self, control):
        return control.get('password', False)

    def structure(self, control):
        return {key: value for key, value in control.items() if key not in ('children', 'patterns', 'password', 'foreign', 'next')}

    def available(self, control, name):
        return control.get('patterns', {}).get(name)

    def first(self, control):
        children = control['children']
        for a, b in zip(children, children[1:]):
            a['next'] = b
        return children[0] if children else None

    def next(self, control):
        return control.get('next')


class ScannerTests(unittest.TestCase):
    def test_scope_password_branch_and_unknown_patterns(self):
        hidden = dict(node('secret', [node('never-read')]), password=True)
        root = node('root', [hidden, node('safe')])
        data, info = collect(root, FakeProvider(), lambda: None)
        self.assertEqual(info['excludedPasswordBranches'], 1)
        self.assertNotIn('never-read', json.dumps(data))
        self.assertEqual(data['windows'][0]['elements'][0]['children'][0]['patterns']['Value'], None)

    def test_deadline_focus_owner_and_node_limit(self):
        with self.assertRaisesRegex(ValueError, 'DEADLINE'):
            collect(node(), FakeProvider(), lambda: None, clock=Mock(side_effect=[0, 3]))
        with self.assertRaisesRegex(ValueError, 'FOREGROUND'):
            collect(node(), FakeProvider(), Mock(side_effect=ValueError('FOREGROUND')))
        with self.assertRaisesRegex(ValueError, 'FOREIGN'):
            collect(dict(node(), foreign=True), FakeProvider(), lambda: None)
        data, info = collect(node('root', [node(str(i)) for i in range(520)]), FakeProvider(), lambda: None, seconds=30)
        self.assertTrue(info['truncated'])
        self.assertEqual(snapshot(data), MAX_NODES)

    def test_provider_reads_only_declared_structure_and_pattern_properties(self):
        control = SimpleNamespace(ProcessId=7, NativeWindowHandle=42, IsPassword=False,
                                  ControlTypeName='EditControl', AutomationId='', ClassName='Edit',
                                  IsEnabled=True, IsOffscreen=False, GetPropertyValue=Mock(return_value=True))
        binding = SimpleNamespace(initial=(7, 0, ()), hwnd=42, gui=Mock())
        binding.gui.GetAncestor.return_value = 42
        uia = SimpleNamespace(PropertyId=SimpleNamespace(IsTextPatternAvailableProperty=30040))
        provider = Provider(uia, binding)
        provider.check_owner(control)
        self.assertEqual(provider.structure(control)['type'], 'Edit')
        self.assertTrue(provider.available(control, 'Text'))
        control.GetPropertyValue.assert_called_once_with(30040)

    def test_native_binding_rejects_wrong_executable_and_focus_without_titles(self):
        binding = Binding.__new__(Binding)
        binding.hwnd = 42
        binding.expected = Path('synthetic/notepad.exe').resolve()
        binding.gui, binding.process, binding.psutil = Mock(), Mock(), Mock()
        binding.gui.GetAncestor.return_value = 42
        binding.gui.IsWindowVisible.return_value = True
        binding.gui.IsWindow.return_value = True
        binding.gui.IsIconic.return_value = False
        binding.gui.GetForegroundWindow.return_value = 42
        binding.process.GetWindowThreadProcessId.return_value = (1, 7)
        process = binding.psutil.Process.return_value
        process.exe.return_value = 'synthetic/other.exe'
        with self.assertRaisesRegex(ValueError, 'EXECUTABLE_MISMATCH'):
            binding.state()
        process.exe.return_value = str(binding.expected)
        binding.gui.GetWindowRect.return_value = (0, 0, 100, 100)
        binding.initial = binding.state()
        binding.gui.GetWindowRect.return_value = (0, 0, 200, 200)
        with self.assertRaisesRegex(ValueError, 'GEOMETRY_CHANGED'):
            binding.guard()
        binding.gui.GetForegroundWindow.return_value = 99
        with self.assertRaisesRegex(ValueError, 'NOT_FOREGROUND'):
            binding.state()
        binding.gui.GetWindowText.assert_not_called()

    def test_production_has_no_text_action_desktop_or_capture_methods(self):
        root = Path(__file__).resolve().parents[1] / 'object_repository'
        forbidden = {'Name', 'Value', 'DocumentRange', 'GetText', 'GetSelection', 'Invoke',
                     'SetValue', 'SetFocus', 'GetRootControl', 'GetDesktopWindow', 'SetForegroundWindow',
                     'GetWindowText', 'click', 'screenshot', 'GetClipboardData'}
        for name in ('windows.py', 'scan.py', 'worker.py'):
            tree = ast.parse((root / name).read_text(encoding='utf-8'))
            self.assertFalse({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & forbidden)


class CLITests(unittest.TestCase):
    def test_worker_diagnostic_exposes_only_fixed_code_stage_and_count(self):
        for diagnostic, expected in (
                (b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:0\n', 'CAPTURE_FAILED_EXECUTABLE_MISMATCH_BINDING_0'),
                (b'private path or window title', 'CAPTURE_FAILED')):
            process = Mock()
            process.communicate.return_value = (b'', diagnostic)
            process.returncode = 2
            process.poll.return_value = 2
            with patch.object(supervisor.sys, 'version_info', (3, 14, 10)), patch.object(supervisor, 'stop_owned'):
                with self.assertRaises(ValueError) as error:
                    supervisor.run_capture(Path('synthetic.exe'), 'main', popen=Mock(return_value=process))
            self.assertEqual(str(error.exception), expected)

    def test_missing_gui_approval_never_loads_backend(self):
        with patch('object_repository.supervisor.run_capture') as run, contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(['capture', '--foreground', '--expected-exe', 'synthetic.exe', '--out', 'unused'])
        run.assert_not_called()

    def test_offline_cli_end_to_end_and_overwrite_refused(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            root = Path(temp)
            sources = root / 'sources'
            sources.mkdir()
            for name in ('one-full.json', 'two-full.json'):
                (sources / name).write_bytes(dump(sample()))
            out, author = root / 'local', root / 'author'
            args = ['prepare', '--source', str(sources), '--application', 'SyntheticApp', '--out', str(out)]
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args), 2)
            self.assertEqual(main(['export', str(out / 'capture.json'), '--out', str(author)]), 2)
            self.assertEqual(main(['export', str(out / 'capture.json'), '--out', str(author), '--reviewed-identifiers']), 0)
            self.assertEqual(main(['verify', str(author)]), 0)

    def test_worker_timeout_kills_only_owned_tree(self):
        process = Mock()
        process.communicate.side_effect = subprocess.TimeoutExpired('own-worker', 12)
        process.poll.return_value = 0
        with patch.object(supervisor.sys, 'version_info', (3, 14, 10)), patch.object(supervisor, 'stop_owned') as stop:
            with self.assertRaises(subprocess.TimeoutExpired):
                supervisor.run_capture(Path('synthetic.exe'), 'main', popen=Mock(return_value=process))
        stop.assert_called_once_with(process)

    @unittest.skipUnless(sys.version_info[:3] == (3, 14, 10), 'owned-process integration in worker runtime only')
    def test_real_owned_stall_cleanup_without_uia_or_gui(self):
        import psutil
        original = supervisor.stop_owned
        observed = []

        def spawn(*args, **kwargs):
            return subprocess.Popen([sys.executable, '-B', '-c', 'import time; time.sleep(10)'],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)

        def stop(process):
            parent = psutil.Process(process.pid)
            observed.extend(parent.children(recursive=True) + [parent])
            original(process)

        with patch.object(supervisor, 'stop_owned', side_effect=stop):
            with self.assertRaises(subprocess.TimeoutExpired):
                supervisor.run_capture(Path('synthetic.exe'), 'main', timeout=.4, popen=spawn)
        self.assertTrue(observed)
        self.assertTrue(all(not p.is_running() for p in observed))
