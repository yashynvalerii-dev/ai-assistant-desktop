"""Synthetic structural anchors integrated with existing Scanner/Builder; no GUI."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from object_repository.structural_locator import locate, validate_locator
from object_repository.contexts import collect_context
from object_repository.context_export import export_contexts, verify_context_export
from object_repository.semantics import SEMANTIC_VERSION, validate_policy, validate_visit, empty_label
from test_object_repository import node, sample
from test_object_repository_contexts import spec, visit, rule
from test_object_repository_views import provider


def feature(typ, aid='', cls='', patterns=None):
    return dict(type=typ, automationId=aid, className=cls, patterns=patterns or {})


def locator():
    return dict(locatorVersion='structural-1',
                ancestorChain=[feature('Window', cls='SyntheticWindow'), feature('Pane', cls='SyntheticRibbon')],
                target=feature('ToolBar', patterns={'Selection': False}),
                children=[dict(features=feature('Button', patterns={'Invoke': True}), count=1),
                          dict(features=feature('TabItem', patterns={'SelectionItem': True}), count=1)])


def plan():
    return dict(schemaVersion='label-policy-1', contexts=dict(main=spec(), home=dict(spec('view'), viewRoot=locator())))


def fake(typ, children=None, aid='', cls='', patterns=None):
    return dict(node(aid, children), type=typ, className=cls, patterns=patterns or {})


def tree():
    target = fake('ToolBar', [fake('Button', patterns={'Invoke': True}),
                              fake('TabItem', patterns={'SelectionItem': True})], patterns={'Selection': False})
    return fake('Window', [fake('Pane', [target], cls='SyntheticRibbon')], cls='SyntheticWindow')


def scanned(root=None, policy=None, guard=lambda: None, **kwargs):
    source = provider()
    data, coverage = collect_context(root or tree(), source, guard, (policy or plan())['contexts']['home'], **kwargs)
    source.static_name.assert_not_called()
    return data, coverage


def view_visit(policy, index, root=None):
    value = visit(policy, index, context='main')
    data, coverage = scanned(root, policy)
    value.update(contextId='home', snapshot=data, coverage=coverage, scannerVersion=SEMANTIC_VERSION)
    return validate_visit(value)


class StructuralLocatorTests(unittest.TestCase):
    def test_scoped_empty_ids_match_without_name_and_ignore_sibling_order(self):
        p = validate_policy(plan())
        for reverse in (False, True):
            root = tree()
            if reverse:
                root['children'][0]['children'][0]['children'].reverse()
            data, coverage = scanned(root, p)
            result = locate(data, coverage, p['contexts']['home']['viewRoot'])
            self.assertEqual((result['type'], result['automationId']), ('ToolBar', ''))
            self.assertEqual(result['label'], empty_label())

    def test_child_fingerprint_distinguishes_idless_toolbars_without_position(self):
        for reverse in (False, True):
            root = tree()
            other = fake('ToolBar', [fake('CheckBox')], patterns={'Selection': False})
            parent = root['children'][0]
            parent['children'].append(other)
            if reverse: parent['children'].reverse()
            data, coverage = scanned(root)
            result = locate(data, coverage, locator())
            self.assertEqual({n['type'] for n in result['children']}, {'Button','TabItem'})

    def test_complete_reopened_pairs_export_v03_with_structural_evidence(self):
        p = plan()
        values = [visit(p, 1), visit(p, 2), view_visit(p, 3), view_visit(p, 4)]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'repository'
            export_contexts(values, p, out, reviewed=True)
            verify_context_export(out)
            data = json.loads((out / 'passport.json').read_text())
        self.assertEqual(data['schemaVersion'], '0.3')
        context = data['contexts']['home']
        self.assertEqual(context['presenceEvidence'], 'unique_reopened_structural_description')
        self.assertFalse(context['structuralEvidence']['semanticMeaningConfirmed'])
        self.assertFalse(context['structuralEvidence']['actionTested'])
        self.assertTrue(all(not r['actionTested'] for r in data['objects'].values()))

    def test_identical_targets_never_choose_first(self):
        for reverse in (False, True):
            root = tree(); parent = root['children'][0]
            parent['children'].append(copy.deepcopy(parent['children'][0]))
            if reverse: parent['children'].reverse()
            with self.assertRaisesRegex(ValueError, 'STRUCTURAL_TARGET_NOT_UNIQUE_OR_MISSING'):
                scanned(root)

    def test_duplicate_ancestor_refused_even_with_one_eligible_target(self):
        root = tree(); duplicate = copy.deepcopy(root['children'][0]); duplicate['children'] = []
        root['children'].append(duplicate)
        with self.assertRaisesRegex(ValueError, 'STRUCTURAL_ANCESTOR_NOT_UNIQUE_OR_MISSING'):
            scanned(root)

    def test_wrong_ancestor_and_direct_chain_refused(self):
        for change in ('class', 'type', 'depth'):
            root = tree()
            if change == 'class': root['children'][0]['className'] = 'Other'
            if change == 'type': root['children'][0]['type'] = 'Group'
            if change == 'depth': root['children'] = [fake('Pane', root['children'], cls='Extra')]
            with self.assertRaises(ValueError): scanned(root)

    def test_target_pattern_unknown_is_not_false(self):
        for value in (None, True, 0):
            root = tree();root['children'][0]['children'][0]['patterns']['Selection'] = value
            with self.assertRaisesRegex(ValueError, 'STRUCTURAL_TARGET_NOT_UNIQUE_OR_MISSING'):
                scanned(root)

    def test_child_fingerprint_missing_extra_changed_or_overlapping_refused(self):
        for case in ('missing', 'extra', 'type', 'pattern', 'overlap'):
            root = tree();target = root['children'][0]['children'][0];p = plan()
            if case == 'missing': target['children'].pop()
            if case == 'extra': target['children'].append(fake('Button', aid='unexpected'))
            if case == 'type': target['children'][0]['type'] = 'CheckBox'
            if case == 'pattern': target['children'][0]['patterns']['Invoke'] = None
            if case == 'overlap':
                p['contexts']['home']['viewRoot']['children'] = [dict(features=feature('Button'),count=1),dict(features=feature('Button',patterns={'Invoke':True}),count=1)]
                target['children'][1] = fake('Button', patterns={'Invoke':True})
            with self.assertRaisesRegex(ValueError, 'STRUCTURAL_TARGET_NOT_UNIQUE_OR_MISSING'):
                scanned(root,p)

    def test_incomplete_hidden_password_and_invisible_refused(self):
        for case in ('hidden', 'password', 'truncated', 'invisible', 'disabled'):
            root = tree()
            if case == 'hidden':
                data, coverage = scanned(); data['windows'][0]['elements'][0]['childrenHidden'] = True
                with self.assertRaisesRegex(ValueError, 'VIEW_CONTEXT_INCOMPLETE'): locate(data,coverage,locator())
                continue
            if case == 'password': root['children'].append(dict(fake('Pane'), password=True))
            if case == 'truncated': root['children'].extend(fake('Pane',aid=str(i)) for i in range(512))
            if case == 'invisible': root['children'][0]['isOffscreen'] = True
            if case == 'disabled': root['children'][0]['children'][0]['isEnabled'] = False
            with self.assertRaises(ValueError): scanned(root)

    def test_guards_and_deadline_propagate_before_name(self):
        for reason in ('FOREIGN_UIA_PROCESS','MAIN_CONTEXT_NOT_FOREGROUND','APPLICATION_VERSION_CHANGED','WINDOW_SESSION_EXPIRED','WINDOW_IDENTITY_OR_GEOMETRY_CHANGED'):
            guard = Mock(side_effect=ValueError(reason))
            with self.assertRaisesRegex(ValueError, reason): scanned(guard=guard)
        # Deadline expiry during new matcher also obeys original collect deadline.
        data, coverage = scanned()
        with self.assertRaisesRegex(ValueError, 'SCAN_DEADLINE'):
            locate(data,coverage,locator(),check=Mock(side_effect=ValueError('SCAN_DEADLINE')))

    def test_private_and_action_or_order_fields_in_policy_refused(self):
        for field in ('Name','Value','Text','runtimeId','index','coordinates','invoke'):
            value = locator();value['target'][field] = 'private'
            with self.assertRaises(ValueError): validate_locator(value)
        for text in ('C:/private', 'private@example', 'password', 'Afx:00007FF700000000:0'):
            value=locator();value['target']['className']=text
            with self.assertRaises(ValueError):validate_locator(value)
        for typ in ('Pane','Document','Edit','Text','Canvas','ListItem','Custom'):
            value=locator();value['target']['type']=typ
            with self.assertRaises(ValueError):validate_locator(value)

    def test_invalid_budget_types_and_unknown_patterns_refused(self):
        values=[]
        for count in (True,0,33):
            value=locator();value['children'][0]['count']=count;values.append(value)
        value=locator();value['ancestorChain']*=7;values.append(value)
        value=locator();value['children']*=33;values.append(value)
        value=locator();value['target']['patterns']['Unknown']=True;values.append(value)
        value=locator();value['target']['patterns']['Selection']=None;values.append(value)
        value=locator();value['children'].append(copy.deepcopy(value['children'][0]));values.append(value)
        for value in values:
            with self.assertRaises(ValueError): validate_locator(value)

    def test_no_names_allowed_even_with_structural_anchor_or_forged_evidence(self):
        p=plan();p['contexts']['home']['nameRules']=[rule()]
        with self.assertRaisesRegex(ValueError,'STRUCTURAL_NAMES_FORBIDDEN'):validate_policy(p)
        p=plan();value=view_visit(p,3)
        value['snapshot']['windows'][0]['elements'][0]['label']=empty_label('unapproved')
        with self.assertRaisesRegex(ValueError,'STRUCTURAL_NAMES_FORBIDDEN'):validate_visit(value)

    def test_root_class_must_be_confirmed_and_runtime_id_never_reused(self):
        p=plan();p['contexts']['home']['viewRoot']['ancestorChain'][0]['className']='OtherMain'
        with self.assertRaisesRegex(ValueError,'STRUCTURAL_ROOT_CLASS_MISMATCH'):validate_policy(p)
        p=plan();p['contexts']['home']['viewRoot']['runtimeId']=[1,2]
        with self.assertRaises(ValueError):validate_policy(p)

    def test_reopened_mismatch_and_mixed_session_policy_refused(self):
        p=plan()
        root=tree();root['children'][0]['children'][0]['children'].pop()
        with self.assertRaises(ValueError):view_visit(p,4,root)
        for case in ('session','policy','preliminary','not_reopened'):
            values=[visit(p,1),visit(p,2),view_visit(p,3),view_visit(p,4)]
            if case=='session':values[-1]['sessionId']='b'*32
            if case=='policy':values[-1]['policySha256']='c'*64
            if case=='preliminary':values[-1]['purpose']='preliminary'
            if case=='not_reopened':values[-1]['reopenedConfirmed']=False
            with tempfile.TemporaryDirectory() as tmp:
                out=Path(tmp)/'must-not-exist'
                with self.assertRaises(ValueError):export_contexts(values,p,out,reviewed=True)
                self.assertFalse(out.exists())

    def test_module_has_no_native_or_action_dependencies(self):
        import ast
        source=Path(__file__).resolve().parents[1]/'object_repository/structural_locator.py'
        parsed=ast.parse(source.read_text())
        self.assertFalse(any(isinstance(n,ast.Import) for n in ast.walk(parsed)))
        self.assertEqual({n.module for n in ast.walk(parsed) if isinstance(n,ast.ImportFrom)}, {'data'})
