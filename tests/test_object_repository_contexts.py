"""Synthetic context/name fixtures only. No UIA/GUI activity."""
import copy
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import time
import ast
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from object_repository.context_cli import main
from object_repository.context_export import export_contexts, verify_context_export
from object_repository.contexts import ContextBinding, SemanticProvider, owner_chain, reserve_visit, validate_session
from object_repository.data import PATTERNS, dump
from object_repository import supervisor
from object_repository import context_export
from object_repository.export import export_capture
from object_repository.scan import collect
from object_repository.semantics import (empty_label, normalize_name, policy_hash, read_label,
                                         validate_policy, validate_visit)
from test_object_repository import FakeProvider, capture as baseline_capture, node, sample


def rule(names=('&Команда\tCtrl+N',), typ='MenuItem', aid=None, parent='MenuBar'):
    return {'selector': {'type': typ, 'automationId': aid, 'className': None,
                         'parentType': parent, 'parentAutomationId': 'MenuBar' if parent == 'MenuBar' else None,
                         'directChildrenOnly': False},
            'allowedNames': list(names), 'meaningConfirmed': False, 'underscoreAccelerators': False,
            'readShortcut': False, 'staticLabelConfirmed': False, 'noDynamicCommandsConfirmed': False}


def spec(kind='main', rules=None):
    return {'kind': kind, 'parent': None if kind == 'main' else 'main',
            'trigger': None if kind == 'main' else 'declared-command',
            'returnTo': None if kind == 'main' else 'main', 'relationConfirmed': True,
            'staticContextConfirmed': True, 'rootClass': 'SyntheticWindow', 'nameRules': rules or []}


def policy():
    return {'schemaVersion': 'label-policy-1', 'contexts': {'main': spec(rules=[rule()]), 'menu': spec('menu')}}


def annotated(root, spec):
    p = FakeProvider()
    p.static_name = lambda control: control.get('testName', '')
    original = p.structure
    p.structure = lambda control: {k: v for k, v in original(control).items() if k != 'testName'}
    return collect(root, p, lambda: None, annotate=lambda control, n, a: read_label(p, control, n, a, spec))


def visit(plan, index, root=None, context='main'):
    if root is None:
        root = dict(node('root', [dict(node('MenuBar', [dict(node('', []), type='MenuItem', testName='&Команда\tCtrl+N')]), type='MenuBar')]), type='Window')
    data, coverage = annotated(root, plan['contexts'][context])
    return {'schemaVersion': 'context-visit-1', 'contextId': context, 'context': {'policyContexts': plan['contexts']},
            'application': baseline_capture()['application'], 'snapshot': data, 'coverage': coverage,
            'visitId': f'{index:032x}', 'sessionId': 'a' * 32, 'reopenedConfirmed': index % 2 == 0,
            'policySha256': policy_hash(plan), 'scannerVersion': '0.2.0'}


class LabelTests(unittest.TestCase):
    def test_unicode_accelerators_original_and_shortcut_separate(self):
        self.assertEqual(normalize_name('&Файл\tCtrl+N'), ('Файл', 'Ф', 'Ctrl+N'))
        self.assertEqual(normalize_name('A&&B'), ('A&B', None, None))
        self.assertEqual(normalize_name('_Test', True), ('Test', 'T', None))
        self.assertEqual(normalize_name('_Test'), ('_Test', None, None))
        self.assertEqual(normalize_name('Cafe\u0301')[0], 'Café')
        self.assertEqual(normalize_name('Размер:')[0], 'Размер:')
        self.assertEqual(normalize_name('Zoom\tCtrl++')[2], 'Ctrl++')
        self.assertEqual(normalize_name('Zoom\tCtrl+-')[2], 'Ctrl+-')
        value = validate_visit(visit(policy(), 1))
        evidence = value['snapshot']['windows'][0]['elements'][0]['children'][0]['children'][0]['label']
        self.assertEqual(evidence['observedName'], '&Команда\tCtrl+N')
        self.assertEqual(evidence['authorName'], 'Команда')
        self.assertFalse(evidence['meaningConfirmed'])

    def test_window_document_edit_status_dynamic_types_never_read_name(self):
        provider = Mock()
        for typ in ('Window', 'Document', 'Edit', 'TitleBar', 'StatusBar', 'ListItem', 'TreeItem'):
            value = read_label(provider, None, dict(node(), type=typ), (), spec())
            self.assertEqual(value, empty_label())
        provider.static_name.assert_not_called()

    def test_recent_private_label_is_not_persisted_and_default_deny_reads_nothing(self):
        provider = Mock()
        control = dict(node(), type='MenuItem')
        parent = dict(node('MenuBar'), type='MenuBar')
        read_label(provider, None, control, (parent,), spec())
        provider.static_name.assert_not_called()
        provider.static_name.return_value = 'C:\\Users\\Synthetic\\private.txt'
        value = read_label(provider, None, control, (parent,), spec(rules=[rule()]))
        self.assertEqual(value, empty_label('private_excluded'))
        self.assertNotIn('private.txt', json.dumps(value))
        provider.static_name.return_value = 'UnknownRecentDocument.txt'
        self.assertEqual(read_label(provider, None, control, (parent,), spec(rules=[rule()])), empty_label('unapproved'))
        provider.static_name.reset_mock()
        parent['label'] = empty_label('private_excluded')
        read_label(provider, None, control, (parent,), spec(rules=[rule()]))
        provider.static_name.assert_not_called()

    def test_policy_rejects_dynamic_scope_and_static_text_without_proof(self):
        for typ in ('Document', 'StatusBar', 'ListItem'):
            plan = policy()
            plan['contexts']['main']['nameRules'] = [rule(typ=typ)]
            with self.assertRaises(ValueError):
                validate_policy(plan)
        plan = policy()
        plan['contexts']['main']['nameRules'] = [rule(typ='Text', aid='static-label', parent=None)]
        with self.assertRaisesRegex(ValueError, 'STATIC_LABEL'):
            validate_policy(plan)
        plan = policy()
        plan['contexts']['menu']['nameRules'] = [rule(parent=None)]
        with self.assertRaisesRegex(ValueError, 'NO_ID_NAME_SCOPE'):
            validate_policy(plan)

    def test_duplicate_selectors_and_tampered_meaning_fail_closed(self):
        plan = policy()
        plan['contexts']['main']['nameRules'] *= 2
        data = visit(plan, 1)
        evidence = data['snapshot']['windows'][0]['elements'][0]['children'][0]['children'][0]['label']
        self.assertEqual(evidence['status'], 'unapproved')
        data = visit(policy(), 1)
        data['snapshot']['windows'][0]['elements'][0]['children'][0]['children'][0]['label']['meaningConfirmed'] = True
        with self.assertRaisesRegex(ValueError, 'EVIDENCE_MISMATCH'):
            validate_visit(data)

    def test_unknown_shortcuts_and_control_characters_excluded(self):
        for name in ('safe\u202esecret', 'safe\ntext', 'http://private', 'name\tprivate.docx'):
            with self.assertRaises(ValueError):
                normalize_name(name)


class OwnershipTests(unittest.TestCase):
    def test_visit_budget_lock_and_expiration_are_local_only(self):
        session = {'schemaVersion': 'window-session-2', 'mainHwnd': 1, 'pid': 7, 'createdTime': 10,
                   'expectedExe': 'synthetic.exe', 'sessionId': 'a' * 32, 'startedAt': time.time(), 'attempts': 0}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'session.json'
            path.write_bytes(dump(session))
            with reserve_visit(path) as value:
                self.assertEqual(value['attempts'], 1)
                with self.assertRaises(FileExistsError):
                    with reserve_visit(path):
                        self.fail('Parallel reservation allowed')
            self.assertFalse(Path(str(path) + '.lock').exists())
            session['attempts'] = 32
            path.write_bytes(dump(session))
            with self.assertRaisesRegex(ValueError, 'ATTEMPT_LIMIT'):
                with reserve_visit(path): pass
        session['startedAt'] -= 4000
        with self.assertRaisesRegex(ValueError, 'EXPIRED'):
            validate_session(session)

    def test_owner_chain_rejects_foreign_popup_cycles_and_depth(self):
        gui = Mock()
        gui.GetWindow.side_effect = lambda h, _: {3: 2, 2: 1}.get(h, 0)
        self.assertEqual(owner_chain(gui, 3, 1), (3, 2))
        with self.assertRaisesRegex(ValueError, 'UNPROVEN'):
            owner_chain(gui, 9, 1)
        gui.GetWindow.side_effect = lambda h, _: h
        with self.assertRaises(ValueError):
            owner_chain(gui, 2, 1)
        gui.GetWindow.side_effect = lambda h, _: 1
        process = Mock()
        process.GetWindowThreadProcessId.return_value = (1, 99)
        with self.assertRaisesRegex(ValueError, 'FOREIGN'):
            owner_chain(gui, 2, 1, process, 7)

    def test_owned_menu_foreground_still_requires_pinned_owner(self):
        binding = ContextBinding.__new__(ContextBinding)
        binding.session = {'mainHwnd': 1, 'pid': 7, 'createdTime': 10}
        binding.spec = spec('menu')
        binding.hwnd = 2
        binding.expected = Path('synthetic.exe').resolve()
        binding.gui, binding.process, binding.psutil = Mock(), Mock(), Mock()
        g = binding.gui
        g.IsWindow.return_value = g.IsWindowVisible.return_value = True
        g.IsIconic.return_value = False
        g.GetAncestor.side_effect = lambda h, _: h
        g.GetClassName.return_value = binding.spec['rootClass']
        g.GetWindow.return_value = 1
        g.GetForegroundWindow.return_value = 1
        g.GetWindowRect.return_value = (0, 0, 100, 100)
        binding.process.GetWindowThreadProcessId.return_value = (1, 7)
        process = binding.psutil.Process.return_value
        process.exe.return_value = str(binding.expected)
        process.create_time.return_value = 10
        binding.initial = binding.state()
        binding.guard()
        g.GetForegroundWindow.return_value = 999
        with self.assertRaisesRegex(ValueError, 'FOREGROUND'):
            binding.guard()
        g.GetForegroundWindow.return_value = 1
        process.create_time.return_value = 11
        with self.assertRaisesRegex(ValueError, 'IDENTITY_CHANGED'):
            binding.guard()

    def test_session_and_context_graph_validation(self):
        with self.assertRaises(ValueError):
            validate_session({'schemaVersion': 'window-session-1'})
        plan = policy()
        plan['contexts']['menu']['parent'] = 'menu'
        with self.assertRaisesRegex(ValueError, 'CYCLE'):
            validate_policy(plan)


class MergeTests(unittest.TestCase):
    def test_hash_collision_does_not_merge_different_approved_commands(self):
        plan = policy()
        plan['contexts']['main']['nameRules'] = [rule(('&One', '&Two'))]
        root = dict(node('root', [dict(node('MenuBar', [dict(node(''), type='MenuItem', testName=n) for n in ('&One', '&Two')]), type='MenuBar')]), type='Window')
        visits = [visit(plan, 1, copy.deepcopy(root)), visit(plan, 2, copy.deepcopy(root))]
        original = hashlib.sha256
        def colliding(raw):
            if raw.startswith(b'{'):
                value = json.loads(raw)
                if value.get('locatorVersion') == 1 and value.get('type') == 'MenuItem':
                    return SimpleNamespace(hexdigest=lambda: '0' * 64)
            return original(raw)
        with tempfile.TemporaryDirectory() as temp, patch.object(context_export, 'hashlib', SimpleNamespace(sha256=colliding)):
            with self.assertRaisesRegex(ValueError, 'SEMANTIC_KEY_COLLISION'):
                self.export(Path(temp), plan, visits)

    def test_five_menus_disambiguate_by_approved_names_not_index(self):
        plan = policy()
        names = [f'&Command{i}' for i in range(5)]  # Explicitly synthetic captions.
        plan['contexts']['main']['nameRules'] = [rule(names)]
        commands = [dict(node(''), type='MenuItem', testName=name) for name in names]
        first = dict(node('root', [dict(node('MenuBar', commands), type='MenuBar')]), type='Window')
        second = dict(node('root', [dict(node('MenuBar', list(reversed(copy.deepcopy(commands)))), type='MenuBar')]), type='Window')
        with tempfile.TemporaryDirectory() as temp:
            _, p, _ = self.export(Path(temp), plan, [visit(plan, 1, first), visit(plan, 2, second)])
            menus = [r for r in p['objects'].values() if r['type'] == 'MenuItem']
            self.assertEqual(len(menus), 5)
            self.assertTrue(all(r['uniqueAcrossVisits'] and r['repeatStable'] for r in menus))
            self.assertEqual(len({r['legacyStructuralKey'] for r in menus}), 1)
            self.assertEqual(len(p['contexts']['main']['quality']['mainMenuLabels']), 5)

    def test_safe_dialog_controls_are_a_separate_owned_context_contract(self):
        plan = policy()
        dialog_rule = rule(('Synthetic Find',), typ='Button', aid='100', parent='Window')
        plan['contexts']['find'] = spec('dialog', [dialog_rule])
        dialog = dict(node('dialog', [dict(node('100'), type='Button', testName='Synthetic Find'), node('edit')]), type='Window')
        visits = [visit(plan, 1), visit(plan, 2), visit(plan, 3, copy.deepcopy(dialog), 'find'), visit(plan, 4, copy.deepcopy(dialog), 'find')]
        with tempfile.TemporaryDirectory() as temp:
            _, p, _ = self.export(Path(temp), plan, visits)
            self.assertEqual(p['contexts']['find']['parent'], 'main')
            self.assertEqual(p['contexts']['find']['relationEvidence'], 'human_confirmed')
            self.assertEqual(p['contexts']['find']['quality']['approvedNames'], 1)
            self.assertTrue(all(not r['actionTested'] for r in p['objects'].values()))

    def export(self, root, plan, visits, **kwargs):
        out = root / 'author'
        result = export_contexts(visits, plan, out, reviewed=True, **kwargs)
        return result, json.loads((out / 'passport.json').read_text(encoding='utf-8')), out

    def test_context_hash_locators_keep_legacy_keys_and_exact_approved_name(self):
        plan = policy()
        with tempfile.TemporaryDirectory() as temp:
            manifest, passport, out = self.export(Path(temp), plan, [visit(plan, 1), visit(plan, 2)])
            labelled = [r for r in passport['objects'].values() if r['label']['status'] == 'approved']
            self.assertEqual(len(labelled), 1)
            row = labelled[0]
            self.assertTrue(row['uniqueAcrossVisits'])
            self.assertEqual(row['locator']['approvedName'], '&Команда\tCtrl+N')
            self.assertIn(row['legacyStructuralKey'], passport['catalog'])
            self.assertFalse(row['actionTested'])
            self.assertEqual(passport['coverage']['missingContexts'], {'menu': 'NOT_OPENED'})
            verify_context_export(out)
            (out / 'ai_reference.md').write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'HASH_MISMATCH'):
                verify_context_export(out)

    def test_no_reopen_duplicate_visits_old_schema_and_session_mix_rejected(self):
        plan = policy()
        for case in ('no_reopen', 'duplicate', 'old', 'session'):
            visits = [visit(plan, 1), visit(plan, 2)]
            if case == 'no_reopen': visits[1]['reopenedConfirmed'] = False
            if case == 'duplicate': visits[1]['visitId'] = visits[0]['visitId']
            if case == 'old': visits[1] = baseline_capture()
            if case == 'session': visits[1]['sessionId'] = 'b' * 32
            with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
                self.export(Path(temp), plan, visits)

    def test_duplicate_names_ids_truncation_and_private_ancestor_not_unique(self):
        plan = policy()
        command = dict(node('', []), type='MenuItem', testName='&Команда\tCtrl+N')
        root = dict(node('root', [dict(node('MenuBar', [command, copy.deepcopy(command)]), type='MenuBar')]), type='Window')
        with tempfile.TemporaryDirectory() as temp:
            _, p, _ = self.export(Path(temp), plan, [visit(plan, 1, copy.deepcopy(root)), visit(plan, 2, copy.deepcopy(root))])
            self.assertTrue(any(r['uniqueness'] == 'ambiguous' for r in p['objects'].values()))
        visits = [visit(plan, 1), visit(plan, 2)]
        visits[0]['coverage']['truncated'] = True
        with tempfile.TemporaryDirectory() as temp:
            _, p, _ = self.export(Path(temp), plan, visits)
            self.assertFalse(any(r['uniqueAcrossVisits'] for r in p['objects'].values()))

    def test_denied_ancestor_blocks_dependent_locator(self):
        plan = policy()
        parent = dict(node('MenuBar', [node('child')]), type='MenuBar')
        parent['label'] = empty_label('unapproved')
        visits = [visit(plan, 1), visit(plan, 2)]
        for v in visits:
            n = v['snapshot']['windows'][0]['elements'][0]['children'][0]
            n['label'] = empty_label('unapproved')
            for child in n['children']:
                child['label'] = empty_label('unapproved')
        with tempfile.TemporaryDirectory() as temp:
            _, p, _ = self.export(Path(temp), plan, visits)
            commands = [r for r in p['objects'].values() if r['type'] == 'MenuItem']
            self.assertTrue(commands)
            self.assertTrue(all(r['locator'] is None and not r['locatorCandidate'] for r in commands))

    def test_baseline_v02_editor_identity_preserved_not_reconstructed(self):
        plan = policy()
        data = baseline_capture()
        root = dict(node('editor'), type='Document')
        data['samples'] = [sample(root), sample(copy.deepcopy(root))]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            baseline = folder / 'baseline'
            export_capture(data, baseline, True)
            _, p, _ = self.export(folder, plan, [visit(plan, 1, copy.deepcopy(root)), visit(plan, 2, copy.deepcopy(root))], baseline_dir=baseline)
            self.assertEqual(p['baselineComparison']['mainKeysMissing'], 0)
            self.assertTrue(all(p['baselineComparison']['editorCandidates'].values()))

    def test_extended_capabilities_remain_observed_not_tested(self):
        plan = policy()
        root = node('editor')
        root['patterns'] = {name: True for name in PATTERNS}
        with tempfile.TemporaryDirectory() as temp:
            _, p, _ = self.export(Path(temp), plan, [visit(plan, 1, copy.deepcopy(root)), visit(plan, 2, copy.deepcopy(root))])
            for row in p['objects'].values():
                self.assertEqual(set(row['patterns']), set(PATTERNS))
                self.assertTrue(all(v['actionTested'] is False for v in row['patterns'].values()))


class CommandTests(unittest.TestCase):
    def test_offline_cli_preview_merge_verify_produces_four_files(self):
        plan = policy()
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(temp)
            p = root / 'policy.json'
            p.write_bytes(dump(plan))
            files = [root / 'first.json', root / 'reopened.json']
            for index, file in enumerate(files, 1):
                file.write_bytes(dump(visit(plan, index)))
            self.assertEqual(main(['preview', str(files[0])]), 0)
            out = root / 'author'
            self.assertEqual(main(['merge', '--visits', str(files[0]), str(files[1]), '--policy', str(p),
                                  '--reviewed-labels-and-identifiers', '--out', str(out)]), 0)
            self.assertEqual(main(['verify', str(out)]), 0)
            self.assertEqual({f.name for f in out.iterdir()}, {'passport.json', 'ai_reference.md', 'manifest.json', 'REPORT.txt'})

    def test_context_supervisor_pins_policy_and_uses_only_closed_worker_module(self):
        plan = policy()
        value = visit(plan, 1)
        process = Mock()
        process.communicate.return_value = (dump(value), b'')
        process.returncode = process.poll.return_value = 0
        popen = Mock(return_value=process)
        request = {'session': Path('private-session'), 'policy': Path('private-policy'),
                   'policySha256': policy_hash(plan), 'ownedPopup': False, 'reopened': False}
        with patch.object(supervisor.sys, 'version_info', (3, 14, 10)):
            result = supervisor.run_capture(Path('synthetic.exe'), 'main', popen=popen, context_request=request)
        self.assertEqual(result, value)
        args = popen.call_args.args[0]
        self.assertIn('object_repository.context_worker', args)
        self.assertIn('--policy-sha256', args)
        self.assertIn(policy_hash(plan), args)

    def test_extension_never_calls_actions_or_reads_forbidden_content(self):
        root = Path(__file__).resolve().parents[1] / 'object_repository'
        forbidden = {'Invoke', 'SetValue', 'SetFocus', 'GetText', 'GetSelection', 'DocumentRange',
                     'HelpText', 'Value', 'GetRootControl', 'GetWindowText', 'GetClipboardData',
                     'SetForegroundWindow', 'SendInput', 'screenshot'}
        for file in ('contexts.py', 'context_worker.py', 'semantics.py'):
            tree = ast.parse((root / file).read_text(encoding='utf-8'))
            self.assertFalse({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} & forbidden)

    def test_no_live_permission_never_reaches_native_or_worker(self):
        with patch('object_repository.supervisor.run_capture') as run, contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(['capture', '--foreground', '--session', 'unused', '--policy', 'unused', '--context', 'main', '--out', 'unused'])
        run.assert_not_called()

    def test_worker_missing_name_approval_never_reaches_capture(self):
        from object_repository.context_worker import main as worker_main
        with patch('object_repository.contexts.capture_visit') as capture, contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            worker_main(['--approved-readonly', '--confirm-empty-document', '--session', 'unused',
                         '--policy', 'unused', '--expected-exe', 'synthetic.exe', '--context', 'main'])
        capture.assert_not_called()

    def test_template_is_default_deny_and_needs_review(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            path = Path(temp) / 'policy.json'
            self.assertEqual(main(['policy-init', '--out', str(path)]), 0)
            value = json.loads(path.read_text(encoding='utf-8'))
            self.assertTrue(all(not c['nameRules'] for c in value['contexts'].values()))
            with self.assertRaises(ValueError):
                validate_policy(value)
