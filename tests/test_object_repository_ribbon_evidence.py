"""Synthetic fail-closed checks for Ribbon proposal; no new runtime locator."""
import copy
import unittest
from object_repository.semantics import validate_policy
from object_repository.contexts import collect_context
from test_object_repository_views import plan, tree, provider


class RibbonEvidenceTests(unittest.TestCase):
    def test_empty_ribbon_id_is_not_promoted_to_exact_anchor(self):
        for field in ('automationId', 'parentAutomationId'):
            policy = plan(False)
            policy['contexts']['home']['viewRoot'][field] = ''
            with self.assertRaises(ValueError):
                validate_policy(policy)

    def test_runtime_identity_order_coords_and_name_are_not_persistent_selectors(self):
        for field, value in (('runtimeId', [1,2]), ('index', 0), ('coordinates', [1,2]), ('Name', 'Synthetic')):
            policy = plan(False)
            policy['contexts']['home']['viewRoot'][field] = value
            with self.assertRaises(ValueError):
                validate_policy(policy)

    def test_same_shape_candidates_are_not_disambiguated_by_order(self):
        for reverse in (False, True):
            root = tree()
            parent = root['children'][0]
            parent['children'].append(copy.deepcopy(parent['children'][0]))
            if reverse:
                parent['children'].reverse()
            source = provider()
            with self.assertRaisesRegex(ValueError, 'VIEW_ROOT_NOT_UNIQUE_OR_MISSING'):
                collect_context(root, source, lambda: None, plan()['contexts']['home'])
            source.static_name.assert_not_called()

    def test_foreign_or_stale_guard_stops_before_label_read(self):
        for reason in ('FOREIGN_UIA_PROCESS', 'APPLICATION_VERSION_CHANGED', 'WINDOW_SESSION_EXPIRED', 'MAIN_CONTEXT_NOT_FOREGROUND'):
            source = provider()
            def guard():
                raise ValueError(reason)
            with self.assertRaisesRegex(ValueError, reason):
                collect_context(tree(), source, guard, plan()['contexts']['home'])
            source.static_name.assert_not_called()
