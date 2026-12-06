"""Runner preflight tests only. No Calculator, UIA, flash, input or subprocess."""
import contextlib
import io
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.calculator_flash_smoke import error_code, expected_cancellation, find_calculator, find_digit, main


class SmokePreflightTests(unittest.TestCase):
    def test_expected_policy_cancellation_is_not_render_failure(self):
        self.assertTrue(expected_cancellation('STOP_REQUESTED', 'EXTERNAL_STOP'))
        self.assertTrue(expected_cancellation('FOREGROUND_CHANGED'))
        self.assertFalse(expected_cancellation('STOP_REQUESTED'))
        self.assertFalse(expected_cancellation('OSERROR', 'EXTERNAL_STOP'))

    def test_exact_lookup_without_desktop_enumeration(self):
        gui = Mock()
        gui.FindWindowEx.side_effect = lambda parent, after, cls, title: (
            123 if not after and cls == 'ApplicationFrameWindow' and title == 'Calculator' else 0)
        self.assertEqual(find_calculator(gui), (123, 'Calculator'))
        self.assertEqual({c[0] for c in gui.mock_calls}, {'FindWindowEx'})

    def test_empty_or_ambiguous_window_rejected(self):
        gui = Mock()
        gui.FindWindowEx.return_value = 0
        with self.assertRaises(ValueError):
            find_calculator(gui)
        gui.FindWindowEx.side_effect = lambda parent, after, cls, title: (
            (123 if title == 'Calculator' else 124) if not after else 0)
        with self.assertRaises(ValueError):
            find_calculator(gui)

    def root(self, button):
        return SimpleNamespace(NativeWindowHandle=123, ControlType=50032,
                               GetChildren=lambda: [button])

    def test_discovers_actual_digit_in_selected_subtree(self):
        button = SimpleNamespace(ControlType=50000, AutomationId='num7Button', IsOffscreen=False)
        uia = Mock()
        uia.ControlFromHandle.return_value = self.root(button)
        self.assertEqual(find_digit(uia, 123), 'num7Button')
        uia.ControlFromHandle.assert_called_once_with(123)
        self.assertEqual([c[0] for c in uia.mock_calls], ['ControlFromHandle'])

    def test_offscreen_and_non_digit_are_not_selected(self):
        for identifier, hidden in (('num1Button', True), ('plusButton', False)):
            button = SimpleNamespace(ControlType=50000, AutomationId=identifier,
                                     IsOffscreen=hidden, GetChildren=lambda: [])
            with self.assertRaises(ValueError):
                find_digit(SimpleNamespace(ControlFromHandle=lambda h: self.root(button)), 123)

    def test_wrong_root_and_deadline(self):
        with self.assertRaises(ValueError):
            find_digit(SimpleNamespace(ControlFromHandle=lambda h: None), 123)
        with self.assertRaises(TimeoutError):
            find_digit(SimpleNamespace(ControlFromHandle=lambda h: self.root(None)), 123,
                       clock=Mock(side_effect=[0., 1.]))

    def test_tree_bound(self):
        root = SimpleNamespace(NativeWindowHandle=123, ControlType=50032,
                               GetChildren=lambda: [None] * 256)
        with self.assertRaises(ValueError):
            find_digit(SimpleNamespace(ControlFromHandle=lambda h: root), 123)

    def test_no_accidental_cli_launch_and_no_sensitive_error_output(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([])
        self.assertEqual(error_code(ValueError('WINDOW_INVALID')), 'WINDOW_INVALID')
        self.assertEqual(error_code(OSError('private path or pid 456')), 'OSERROR')


if __name__ == '__main__':
    unittest.main()
