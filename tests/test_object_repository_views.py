"""Synthetic injected providers/native mocks only; never load a desktop backend."""
import copy
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from object_repository.contexts import (ContextBinding, check_version, collect_context,
                                        reserve_visit, validate_session)
from object_repository.context_export import export_contexts, verify_context_export
from object_repository.data import dump
from object_repository.semantics import SEMANTIC_VERSION, policy_hash, validate_policy, validate_visit
from test_object_repository import FakeProvider, node
from test_object_repository_contexts import spec, rule, visit


def selector(typ, aid, parent, parent_id):
    return {'type': typ, 'automationId': aid, 'className': 'Edit', 'parentType': parent,
            'parentAutomationId': parent_id, 'directChildrenOnly': False}


def plan(named=True):
    view = dict(spec('view'), viewRoot=selector('Group', 'panel', 'Pane', 'ribbon'))
    if named:
        value = rule(('Synthetic static caption',), typ='TabItem', aid='command', parent='Group')
        value.update(selector=selector('TabItem', 'command', 'Group', 'panel'), staticLabelConfirmed=True)
        view['nameRules'] = [value]
    return {'schemaVersion': 'label-policy-1', 'contexts': {'main': spec(), 'home': view}}


def tree(children=None):
    item = dict(node('command'), type='TabItem', testName='Synthetic static caption')
    group = dict(node('panel', children if children is not None else [item]), type='Group')
    return dict(node('root', [dict(node('ribbon', [group]), type='Pane')]), type='Window')


def provider():
    p = FakeProvider()
    structure = p.structure
    p.structure = lambda c: {k: v for k, v in structure(c).items() if k != 'testName'}
    p.static_name = Mock(side_effect=lambda c: c['testName'])
    return p


def view_visit(p, index, root=None):
    data, coverage = collect_context(root or tree(), provider(), lambda: None, p['contexts']['home'])
    result = visit(p, index)
    result.update(contextId='home', snapshot=data, coverage=coverage, scannerVersion=SEMANTIC_VERSION)
    return validate_visit(result)


def session(budget=16):
    return {'schemaVersion': 'window-session-3', 'mainHwnd': 1, 'pid': 7, 'createdTime': 10,
            'expectedExe': 'synthetic.exe', 'sessionId': 'a' * 32, 'startedAt': time.time(),
            'attempts': 0, 'expectedVersion': '1.0.0.0', 'preliminaryBudget': budget,
            'preliminaryVisits': {}, 'finalVisits': {}, 'finalPolicySha256': None}


class ViewTests(unittest.TestCase):
    def test_scoped_name_and_legacy_visits_export_one_v03_repository(self):
        p = validate_policy(plan())
        values = [visit(p, 1), visit(p, 2), view_visit(p, 3), view_visit(p, 4)]
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'export'
            export_contexts(values, p, out, reviewed=True)
            verify_context_export(out)
            value = json.loads((out / 'passport.json').read_text())
        self.assertEqual(value['schemaVersion'], '0.3')
        self.assertEqual(value['contexts']['home']['presenceEvidence'], 'unique_visible_structural_anchor')
        labels = [r for r in value['objects'].values() if r['label']['status'] == 'approved']
        self.assertEqual(len(labels), 1)
        self.assertTrue(labels[0]['uniqueAcrossVisits'])
        self.assertFalse(labels[0]['actionTested'])

    def test_all_new_static_types_require_exact_scoped_rule(self):
        for typ in ('TabItem', 'Group', 'ListItem', 'SplitButton'):
            p = plan();p['contexts']['home']['nameRules'][0]['selector']['type'] = typ
            root = tree();root['children'][0]['children'][0]['children'][0]['type'] = typ
            source = provider();validate_policy(p)
            data, _ = collect_context(root, source, lambda: None, p['contexts']['home'])
            source.static_name.assert_called_once()
            self.assertIn('Synthetic static caption', json.dumps(data))

    def test_missing_or_duplicate_root_reads_no_names(self):
        for root in (dict(node('root'), type='Window'), tree()):
            if root['children']:
                root['children'][0]['children'].append(copy.deepcopy(root['children'][0]['children'][0]))
            p = provider()
            with self.assertRaisesRegex(ValueError, 'VIEW_ROOT_NOT_UNIQUE'):
                collect_context(root, p, lambda: None, plan()['contexts']['home'])
            p.static_name.assert_not_called()

    def test_duplicate_static_target_is_rejected_before_name(self):
        child = dict(node('command'), type='TabItem', testName='Synthetic static caption')
        p = provider()
        with self.assertRaisesRegex(ValueError, 'VIEW_LABEL_NOT_UNIQUE'):
            collect_context(tree([child, copy.deepcopy(child)]), p, lambda: None, plan()['contexts']['home'])
        p.static_name.assert_not_called()

    def test_incomplete_or_password_hidden_context_reads_no_names(self):
        for i, root in enumerate((tree(), tree())):
            if i == 0:
                root['children'].append(dict(node('hidden'), password=True))
            else:
                root['children'].append(node('wide', [node(str(i)) for i in range(512)]))
            p = provider()
            with self.assertRaisesRegex(ValueError, 'VIEW_CONTEXT_INCOMPLETE'):
                collect_context(root, p, lambda: None, plan()['contexts']['home'])
            p.static_name.assert_not_called()

    def test_offscreen_root_and_foreign_control_fail_before_names(self):
        for field in ('isOffscreen', 'foreign'):
            root = tree()
            root['children'][0]['children'][0][field] = True
            p = provider()
            with self.assertRaises(ValueError):
                collect_context(root, p, lambda: None, plan()['contexts']['home'])
            p.static_name.assert_not_called()

    def test_dynamic_list_canvas_window_and_unmatched_ids_are_not_named(self):
        items = [dict(node('dynamic'), type=t, testName='PRIVATE')
                 for t in ('ListItem', 'Document', 'Edit', 'Window', 'Custom', 'TitleBar', 'StatusBar')]
        p = provider()
        data, _ = collect_context(tree(items), p, lambda: None, plan()['contexts']['home'])
        p.static_name.assert_not_called()
        self.assertNotIn('PRIVATE', json.dumps(data))

    def test_unknown_private_and_control_character_names_not_persisted(self):
        for value in ('Unknown caption', 'C:\\Synthetic\\private.txt', 'hidden\u202evalue'):
            root = tree();root['children'][0]['children'][0]['children'][0]['testName'] = value
            data, _ = collect_context(root, provider(), lambda: None, plan()['contexts']['home'])
            self.assertNotIn(value, json.dumps(data, ensure_ascii=False))

    def test_wildcard_or_no_static_proof_new_types_rejected(self):
        for field, value in (('automationId', ''), ('className', None), ('parentAutomationId', None),
                             ('parentType', None), ('automationId', 'private/path')):
            p = plan();p['contexts']['home']['nameRules'][0]['selector'][field] = value
            with self.assertRaises(ValueError):validate_policy(p)
        p = plan();p['contexts']['home']['nameRules'][0]['staticLabelConfirmed'] = False
        with self.assertRaises(ValueError):validate_policy(p)
        p = plan();p['contexts']['main']['nameRules'] = p['contexts']['home']['nameRules']
        with self.assertRaisesRegex(ValueError, 'VIEW_ONLY'):validate_policy(p)

    def test_no_anchor_structural_mode_has_no_machine_presence_claim(self):
        p = plan(False);p['contexts']['home']['viewRoot'] = None
        p['contexts']['home']['staticContextConfirmed'] = False
        validate_policy(p)
        source = provider()
        collect_context(tree(), source, lambda: None, p['contexts']['home'])
        source.static_name.assert_not_called()
        p['contexts']['home']['nameRules'] = plan()['contexts']['home']['nameRules']
        with self.assertRaises(ValueError):validate_policy(p)

    def test_foreground_failure_mid_scan_prevents_all_names(self):
        p = provider();calls = [0]
        def guard():
            calls[0] += 1
            if calls[0] > 4:raise ValueError('MAIN_CONTEXT_NOT_FOREGROUND')
        with self.assertRaisesRegex(ValueError, 'FOREGROUND'):
            collect_context(tree(), p, guard, plan()['contexts']['home'])
        p.static_name.assert_not_called()

    def test_structure_changes_before_labels_and_deadline_fail_closed(self):
        p = provider();original = p.structure;seen = set()
        def changed(c):
            value = original(c)
            if id(c) in seen:value['isOffscreen'] = True
            seen.add(id(c));return value
        p.structure = changed
        with self.assertRaisesRegex(ValueError, 'VIEW_STRUCTURE_CHANGED'):
            collect_context(tree(), p, lambda: None, plan()['contexts']['home'])
        p.static_name.assert_not_called()
        clock = [0.0];p = provider()
        def slow(c):clock[0] = 3.0;return c['testName']
        p.static_name.side_effect = slow
        with self.assertRaisesRegex(ValueError, 'SCAN_DEADLINE'):
            collect_context(tree(), p, lambda: None, plan()['contexts']['home'], clock=lambda: clock[0])

    def test_tampered_view_coverage_and_label_scope_rejected_offline(self):
        p = plan();v = view_visit(p, 3)
        v['coverage']['truncated'] = True
        with self.assertRaisesRegex(ValueError, 'VIEW_CONTEXT_INCOMPLETE'):validate_visit(v)
        p['contexts']['home']['rootClass'] = 'Different'
        with self.assertRaisesRegex(ValueError, 'VIEW_MAIN_RELATION'):validate_policy(p)


class BudgetTests(unittest.TestCase):
    def test_sixteen_probes_and_thirty_two_finals_separate_and_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json';path.write_bytes(dump(session()))
            for i in range(16):
                with reserve_visit(path, context=f'c{i}', preliminary=True):pass
            with self.assertRaisesRegex(ValueError, 'PRELIMINARY_BUDGET'):
                with reserve_visit(path, context='extra', preliminary=True):pass
            for i in range(16):
                for reopened in (False, True):
                    with reserve_visit(path, context=f'c{i}', reopened=reopened, policy_sha256='b' * 64):pass
            value = validate_session(json.loads(path.read_text()))
            self.assertEqual(value['attempts'], 32)
            self.assertEqual(sum(value['preliminaryVisits'].values()), 16)
            with self.assertRaises(ValueError):
                with reserve_visit(path, context='c0', reopened=True, policy_sha256='b' * 64):pass

    def test_failed_attempt_is_counted_and_policy_change_or_prelim_after_final_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json';path.write_bytes(dump(session(2)))
            with self.assertRaises(RuntimeError):
                with reserve_visit(path, context='home', preliminary=True):raise RuntimeError('synthetic')
            with self.assertRaisesRegex(ValueError, 'CONTEXT_VISIT_BUDGET'):
                with reserve_visit(path, context='home', preliminary=True):pass
            with reserve_visit(path, context='home', policy_sha256='b' * 64):pass
            with self.assertRaisesRegex(ValueError, 'FINAL_POLICY_CHANGED'):
                with reserve_visit(path, context='home', reopened=True, policy_sha256='c' * 64):pass
            with self.assertRaisesRegex(ValueError, 'PRELIMINARY_BUDGET'):
                with reserve_visit(path, context='other', preliminary=True):pass

    def test_context_preparation_reopen_and_session_ttl_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'session.json';path.write_bytes(dump(session()))
            with self.assertRaisesRegex(ValueError, 'PRELIMINARY_CONTEXT_REQUIRED'):
                with reserve_visit(path, context='home', policy_sha256='b' * 64):pass
            with reserve_visit(path, context='home', preliminary=True):pass
            with self.assertRaisesRegex(ValueError, 'REOPEN'):
                with reserve_visit(path, context='home', reopened=True, policy_sha256='b' * 64):pass
        value = session();value['startedAt'] -= 3601
        with self.assertRaisesRegex(ValueError, 'EXPIRED'):validate_session(value)
        value = session();value['preliminaryBudget'] = True
        with self.assertRaises(ValueError):validate_session(value)

    def test_preliminary_evidence_never_merged_and_names_rejected(self):
        p = plan(False);v = visit(p, 1);v['purpose'] = 'preliminary'
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'PRELIMINARY_NOT_FINAL'):
                export_contexts([v, visit(p, 2)], p, Path(tmp) / 'export', reviewed=True)
        v = visit(plan(), 1);v['purpose'] = 'preliminary'
        with self.assertRaisesRegex(ValueError, 'PRELIMINARY_MUST_DENY_NAMES'):validate_visit(v)

    def test_version_change_and_unavailable_version_fail_closed(self):
        b = SimpleNamespace(api=Mock(), expected=Path('synthetic.exe'))
        b.api.GetFileVersionInfo.return_value = {'FileVersionMS': 2 << 16, 'FileVersionLS': 0}
        with self.assertRaisesRegex(ValueError, 'APPLICATION_VERSION_CHANGED'):check_version(b, session())
        b.api.GetFileVersionInfo.side_effect = RuntimeError('private provider text')
        with self.assertRaisesRegex(ValueError, '^APPLICATION_VERSION_UNAVAILABLE$'):check_version(b, session())

    def test_foreign_hwnd_owned_popup_and_unversioned_view_session_rejected(self):
        p = plan()['contexts']['home']
        for hwnd, popup in ((2, False), (None, True)):
            with self.assertRaisesRegex(ValueError, 'VIEW_REQUIRES_PINNED_MAIN'):
                ContextBinding(session(), p, hwnd, popup)
        old = session();old['schemaVersion'] = 'window-session-2'
        for k in ('expectedVersion', 'preliminaryBudget', 'preliminaryVisits', 'finalVisits', 'finalPolicySha256'):old.pop(k)
        with self.assertRaisesRegex(ValueError, 'VERSIONED_PHASE_SESSION'):ContextBinding(old, p)


    def test_final_unproven_view_rejected_but_preliminary_allowed(self):
        p = plan(False);p['contexts']['home']['viewRoot'] = None
        data, coverage = collect_context(tree(), provider(), lambda: None, p['contexts']['home'])
        v = visit(p, 1);v.update(contextId='home', snapshot=data, coverage=coverage)
        with self.assertRaisesRegex(ValueError, 'VIEW_ROOT_REQUIRED_FOR_FINAL'):validate_visit(v)
        v['purpose'] = 'preliminary';validate_visit(v)

    def test_version_gate_before_deferred_names_and_password_flip(self):
        p = provider()
        with self.assertRaisesRegex(ValueError, 'VERSION_CHANGED'):
            collect_context(tree(), p, lambda: None, plan()['contexts']['home'],
                            before_labels=Mock(side_effect=ValueError('VERSION_CHANGED')))
        p.static_name.assert_not_called()
        p = provider();calls = [0]
        def password(c):
            calls[0] += 1
            return calls[0] > 4
        p.password = password
        with self.assertRaisesRegex(ValueError, 'VIEW_PASSWORD_STATE_CHANGED'):
            collect_context(tree(), p, lambda: None, plan()['contexts']['home'])
        p.static_name.assert_not_called()

    def test_native_view_identity_focus_and_geometry_guards(self):
        b = ContextBinding.__new__(ContextBinding)
        b.session, b.spec, b.hwnd = session(), plan()['contexts']['home'], 1
        b.expected = Path('synthetic.exe').resolve()
        b.gui, b.process, b.psutil = Mock(), Mock(), Mock()
        g = b.gui
        g.IsWindow.return_value = g.IsWindowVisible.return_value = True
        g.IsIconic.return_value = False
        g.GetAncestor.side_effect = lambda h, _: h
        g.GetClassName.return_value = 'SyntheticWindow'
        g.GetForegroundWindow.return_value = 1
        g.GetWindowRect.return_value = (0, 0, 100, 100)
        b.process.GetWindowThreadProcessId.return_value = (1, 7)
        process = b.psutil.Process.return_value
        process.exe.return_value = str(b.expected)
        process.create_time.return_value = 10
        b.initial = b.state();b.guard()
        g.GetForegroundWindow.return_value = 9
        with self.assertRaisesRegex(ValueError, 'FOREGROUND'):b.guard()
        g.GetForegroundWindow.return_value = 1
        g.GetWindowRect.return_value = (0, 0, 101, 100)
        with self.assertRaisesRegex(ValueError, 'GEOMETRY'):b.guard()
        g.GetWindowRect.return_value = (0, 0, 100, 100)
        process.exe.return_value = str(Path('foreign.exe').resolve())
        with self.assertRaisesRegex(ValueError, 'IDENTITY_CHANGED'):b.guard()
        process.exe.return_value = str(b.expected)
        b.process.GetWindowThreadProcessId.return_value = (1, 8)
        with self.assertRaisesRegex(ValueError, 'IDENTITY_CHANGED'):b.guard()
