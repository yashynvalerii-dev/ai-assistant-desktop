"""Mock-only geometry/lifecycle tests. No native adapter is constructed."""
import unittest
from unittest.mock import Mock

from calculator_pilot.core import Controller, Rect, Selection, Snapshot


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.selection = Selection(123, "Калькулятор", "num1Button")
        self.view = Mock()
        self.controller = Controller(self.selection, self.view, clock=lambda: 10.0)
        self.snapshot = Snapshot(123, (7, 100), Rect(-500, 20, -100, 620),
                                 Rect(-450, 200, -390, 260), True, 123, 96, 9.9)

    def test_strict_selection_and_geometry(self):
        for hwnd in (True, 0, -1, "123", 2**64):
            with self.subTest(hwnd=hwnd), self.assertRaises(ValueError):
                Selection(hwnd, "Calculator", "num1Button")
        for title, control in (("", "num1Button"), ("Calculator\n", "num1Button"),
                               ("Calculator", "anything")):
            with self.subTest(title=title), self.assertRaises(ValueError):
                Selection(1, title, control)
        for coords in ((0, 0, 0, 10), (0, 0, 10.0, 10), (True, 0, 10, 10),
                       (0, 0, 20000, 10), (-2000000, 0, 10, 10)):
            with self.subTest(coords=coords), self.assertRaises(ValueError):
                Rect(*coords)

    def test_verified_negative_coordinates_convert_to_local(self):
        self.assertTrue(self.controller.update(self.snapshot, 123))
        self.view.hide.assert_called_once()
        self.view.show.assert_called_once_with(self.snapshot.window, (50, 180, 110, 240))

    def test_fail_closed_cases(self):
        from dataclasses import replace
        cases = [None, replace(self.snapshot, verified=False),
                 replace(self.snapshot, foreground=999), replace(self.snapshot, hwnd=999),
                 replace(self.snapshot, captured=9.0), replace(self.snapshot, captured=11.0),
                 replace(self.snapshot, control=Rect(-600, 200, -550, 250))]
        for snapshot in cases:
            with self.subTest(snapshot=snapshot):
                view = Mock()
                controller = Controller(self.selection, view, clock=lambda: 10.0)
                self.assertFalse(controller.update(snapshot, 123))
                view.hide.assert_called()
                view.show.assert_not_called()

    def test_foreground_is_rechecked_and_stop_is_terminal(self):
        self.assertFalse(self.controller.update(self.snapshot, 999))
        self.controller.stop()
        self.controller.stop()
        self.assertFalse(self.controller.update(self.snapshot, 123))
        self.view.show.assert_not_called()
        self.view.close.assert_called_once()

    def test_identity_reuse_or_dpi_change_requires_restart(self):
        from dataclasses import replace
        for changed in (replace(self.snapshot, identity=(8, 200)), replace(self.snapshot, dpi=144)):
            view = Mock()
            controller = Controller(self.selection, view, clock=lambda: 10.0)
            self.assertTrue(controller.update(self.snapshot, 123))
            view.reset_mock()
            self.assertFalse(controller.update(changed, 123))
            self.assertFalse(controller.update(self.snapshot, 123))
            view.show.assert_not_called()

    def test_render_error_clears_and_latches_fault(self):
        self.view.show.side_effect = OSError("transparency failed")
        self.assertFalse(self.controller.update(self.snapshot, 123))
        self.assertTrue(self.controller.fault)
        self.assertGreaterEqual(self.view.hide.call_count, 2)

    def test_hide_failure_destroys_layer(self):
        self.view.hide.side_effect = [OSError("hidden state unknown"), None]
        self.assertFalse(self.controller.update(self.snapshot, 123))
        self.view.close.assert_called_once()
        self.assertTrue(self.controller.stopped)

    def test_resize_recomputes_local_bounds(self):
        from dataclasses import replace
        self.controller.update(self.snapshot, 123)
        moved = replace(self.snapshot, window=Rect(100, 100, 700, 800),
                        control=Rect(200, 300, 260, 360))
        self.assertTrue(self.controller.update(moved, 123))
        self.view.show.assert_called_with(moved.window, (100, 200, 160, 260))


class NativeBoundaryTests(unittest.TestCase):
    def test_reader_only_queries_selected_hwnd_and_exact_control(self):
        from calculator_pilot.native import Reader
        reader = Reader.__new__(Reader)
        reader.selection = Selection(123, "Calculator", "num1Button")
        reader.win32, reader.uia = Mock(), Mock()
        reader.win32.root_info.return_value = ((7, 100), Rect(0, 0, 400, 500), 96)
        reader.uia.button.return_value = (8, Rect(20, 100, 60, 140))
        reader.win32.process.return_value = ("verified-package", 123)
        reader.win32.calculator_path.return_value = True
        reader.win32.foreground.return_value = 123
        snapshot = reader.snapshot()
        reader.uia.button.assert_called_once_with(123, "num1Button")
        self.assertEqual(snapshot.hwnd, 123)
        self.assertTrue(snapshot.verified)
        reader.win32.calculator_path.return_value = False
        with self.assertRaises(ValueError):
            reader.snapshot()

    def test_process_allowlist_rejects_same_name_elsewhere(self):
        from calculator_pilot.native import Win32
        self.assertFalse(Win32.calculator_path("calculator.exe"))
        self.assertFalse(Win32.calculator_path("/untrusted/CalculatorApp.exe"))

    def test_x64_variant_and_rect_abi_without_native_calls(self):
        import ctypes
        from calculator_pilot.native import RECT, VARIANT
        self.assertEqual(ctypes.sizeof(RECT), 16)
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(VARIANT), 24)


class LayerBoundaryTests(unittest.TestCase):
    def setUp(self):
        from calculator_pilot.overlay import Layer, STYLES
        self.layer = Layer.__new__(Layer)
        self.layer.closed = False
        self.layer.hwnd = 1
        self.layer.selection = Selection(123, "Calculator", "num1Button")
        self.layer.native, self.layer.canvas, self.layer.window = Mock(), Mock(), Mock()
        self.layer.native.u.GetWindowLongPtrW.return_value = STYLES
        self.layer.native.u.IsWindowVisible.return_value = False

    def test_transparency_readback_failure_rejects_show(self):
        from calculator_pilot.overlay import KEY

        def attrs(_hwnd, color, alpha, flags):
            color._obj.value, alpha._obj.value, flags._obj.value = KEY, 255, 1
            return 1

        self.layer.native.u.GetLayeredWindowAttributes.side_effect = attrs
        self.layer.verify()
        self.layer.native.u.GetWindowLongPtrW.return_value = 0
        with self.assertRaises(OSError):
            self.layer.show(Rect(0, 0, 400, 500), (10, 10, 40, 40))
        self.layer.native.u.SetWindowPos.assert_not_called()

    def test_hide_and_close_do_not_send_input_or_leave_canvas(self):
        self.layer.hide()
        self.layer.native.u.ShowWindow.assert_called_once_with(1, 0)
        self.layer.canvas.delete.assert_called_once_with("all")
        self.layer.close()
        self.layer.close()
        self.layer.window.destroy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
