"""Only fakes: no native UIA construction or real show_capture_flash calls."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from calculator_pilot.core import Rect, Selection, Snapshot
from library_highlight.adapter import PulseSession, ScopedButtons, load_flash_backend, load_uia_backend_for_worker


class PulseTests(unittest.TestCase):
    def setUp(self):
        self.selection = Selection(123, "Calculator", "num1Button")
        self.backend = Mock()
        self.backend.cancel_active_flash.return_value = True
        self.session = PulseSession(self.selection, self.backend, clock=lambda: 10.)
        self.snapshot = Snapshot(123, (7, 100), Rect(-500, 20, -100, 620),
                                 Rect(-450, 200, -390, 260), True, 123, 96, 9.9)
        self.foreground = Mock(return_value=123)

    def test_explicit_physical_rect_and_one_pulse_per_step(self):
        self.assertTrue(self.session.update(self.snapshot, self.foreground))
        self.backend.show_capture_flash.assert_called_once_with(self.snapshot.control)
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.backend.cancel_active_flash.assert_called_once_with(timeout=0.25)
        self.assertTrue(self.session.update(self.snapshot, self.foreground, step=1))
        self.assertEqual(self.backend.show_capture_flash.call_count, 2)

    def test_invalid_snapshots_cancel_without_show(self):
        for value in (None, replace(self.snapshot, verified=False),
                      replace(self.snapshot, hwnd=456), replace(self.snapshot, foreground=456),
                      replace(self.snapshot, captured=9.), replace(self.snapshot, captured=11.),
                      replace(self.snapshot, captured=float('nan')),
                      replace(self.snapshot, control=Rect(0, 0, 50, 50)),
                      replace(self.snapshot, identity=(True, 1)), replace(self.snapshot, dpi=True)):
            with self.subTest(value=value):
                self.assertFalse(self.session.update(value, self.foreground))
        self.backend.show_capture_flash.assert_not_called()

    def test_focus_loss_before_or_after_show_cancels(self):
        self.assertTrue(self.session.update(self.snapshot, self.foreground))
        self.foreground.return_value = 456
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.assertIsNone(self.session._pulse)
        self.foreground.side_effect = [123, 123, 456]
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.assertIsNone(self.session._pulse)

    def test_resize_cancels_old_pulse_then_submits_new(self):
        self.session.update(self.snapshot, self.foreground)
        self.backend.reset_mock()
        s = replace(self.snapshot, window=Rect(-500, 20, -50, 650))
        self.assertTrue(self.session.update(s, self.foreground))
        self.assertEqual([call[0] for call in self.backend.mock_calls],
                         ['cancel_active_flash', 'show_capture_flash'])

    def test_identity_or_dpi_change_latches_stop(self):
        for change in ({'identity': (8, 101)}, {'dpi': 120}):
            with self.subTest(change=change):
                s = PulseSession(self.selection, self.backend, clock=lambda: 10.)
                self.assertTrue(s.update(self.snapshot, self.foreground))
                self.assertFalse(s.update(replace(self.snapshot, **change), self.foreground))
                self.assertTrue(s.stopped)
                self.assertTrue(s.fault)

    def test_cancel_timeout_prevents_show_and_stop_retries(self):
        self.backend.cancel_active_flash.return_value = False
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.assertTrue(self.session.fault)
        self.backend.show_capture_flash.assert_not_called()
        self.backend.cancel_active_flash.return_value = True
        self.assertTrue(self.session.stop())
        self.assertFalse(self.session.update(self.snapshot, self.foreground))

    def test_show_error_cancels_and_stops(self):
        self.backend.show_capture_flash.side_effect = OSError('native error')
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.assertTrue(self.session.fault)
        self.assertEqual(self.backend.cancel_active_flash.call_count, 2)

    def test_ttl_rechecked_after_cancel_and_submission(self):
        self.session.clock = Mock(side_effect=[10., 10.3])
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.backend.show_capture_flash.assert_not_called()
        self.session.clock = Mock(side_effect=[10., 10., 10.3])
        self.assertFalse(self.session.update(self.snapshot, self.foreground))
        self.assertIsNone(self.session._pulse)

    def test_version_gate_before_import(self):
        with patch('library_highlight.adapter.importlib.metadata.version', return_value='0.9.2'), \
             patch('library_highlight.adapter.importlib.import_module') as load:
            with self.assertRaises(RuntimeError):
                load_flash_backend()
            load.assert_not_called()

    def test_uia_rejects_existing_com_apartment(self):
        with patch.dict('sys.modules', {'comtypes': Mock()}), \
             patch('library_highlight.adapter.importlib.import_module') as load:
            with self.assertRaises(RuntimeError):
                load_uia_backend_for_worker()
            load.assert_not_called()

    def test_uia_worker_selects_mta_before_import(self):
        import sys
        import os
        # No real comtypes/UIA import. Restore all process-local test settings.
        with patch.dict('sys.modules'), patch.dict(os.environ), \
             patch.object(sys, 'coinit_flags', None, create=True), \
             patch('library_highlight.adapter.importlib.metadata.version', return_value='0.9.1'), \
             patch('library_highlight.adapter.importlib.import_module') as load:
            sys.modules.pop('comtypes', None)
            sys.modules.pop('windows_mcp.uia', None)
            load_uia_backend_for_worker()
            self.assertEqual(sys.coinit_flags, 0)
            self.assertEqual(os.environ['ANONYMIZED_TELEMETRY'], 'false')
            load.assert_called_once_with('windows_mcp.uia')


def node(hwnd=0, children=(), control_type=50000, automation_id='num1Button'):
    return SimpleNamespace(NativeWindowHandle=hwnd, ControlType=control_type,
                           AutomationId=automation_id, IsOffscreen=False,
                           BoundingRectangle=Rect(10, 10, 30, 30), ProcessId=7,
                           GetChildren=Mock(return_value=list(children)))


class ScopedTests(unittest.TestCase):
    def setUp(self):
        self.selection = Selection(123, 'Calculator', 'num1Button')
        self.uia = Mock()
        self.button = node()
        self.root = node(123, [self.button], 50032, '')
        self.uia.ControlFromHandle.return_value = self.root

    def test_only_selected_root_and_unique_button(self):
        result = ScopedButtons(self.uia).read(self.selection)
        self.assertEqual(result, (Rect(10, 10, 30, 30), 7))
        self.uia.ControlFromHandle.assert_called_once_with(123)
        self.assertEqual([c[0] for c in self.uia.mock_calls], ['ControlFromHandle'])

    def test_missing_ambiguous_offscreen_or_wrong_root_rejected(self):
        for children in ([], [self.button, node()]):
            self.root.GetChildren.return_value = children
            with self.assertRaises(ValueError):
                ScopedButtons(self.uia).read(self.selection)
        self.root.GetChildren.return_value = [self.button]
        self.button.IsOffscreen = True
        with self.assertRaises(ValueError):
            ScopedButtons(self.uia).read(self.selection)
        self.root.NativeWindowHandle = 456
        with self.assertRaises(ValueError):
            ScopedButtons(self.uia).read(self.selection)

    def test_bounded_traversal_and_timeout(self):
        with self.assertRaises(ValueError):
            ScopedButtons(self.uia, max_nodes=1).read(self.selection)
        with self.assertRaises(ValueError):
            ScopedButtons(self.uia, max_depth=0).read(self.selection)
        with self.assertRaises(TimeoutError):
            ScopedButtons(self.uia, clock=Mock(side_effect=[0., 1.])).read(self.selection)

    def test_no_default_selection(self):
        with self.assertRaises(TypeError):
            ScopedButtons(self.uia).read(None)
        self.uia.ControlFromHandle.assert_not_called()


if __name__ == '__main__':
    unittest.main()
