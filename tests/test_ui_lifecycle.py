"""Exercise handlers with widget doubles; never instantiate Tk or open windows."""

from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from tutor_demo.scenario import load_lesson
from tutor_demo.session import Session
from tutor_demo.ui import TrainingWindow

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "training_lesson.json"


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        guard = patch("tkinter.Tk", side_effect=AssertionError("GUI forbidden"))
        guard.start()
        self.addCleanup(guard.stop)
        self.view = TrainingWindow.__new__(TrainingWindow)
        self.view.closed = False
        self.view.session = Session(load_lesson(EXAMPLE))
        for name in ("root", "canvas", "practice", "previous", "forward", "counter",
                     "feedback", "heading", "instruction"):
            setattr(self.view, name, Mock())
        self.view.target = 1
        self.view.canvas.bbox.return_value = (100, 100, 240, 150)
        self.view.canvas.winfo_width.return_value = 400
        self.view.canvas.winfo_height.return_value = 240

    def test_stop_clears_hints_and_disables_navigation_and_practice(self):
        self.view.next()
        self.view.canvas.reset_mock()
        self.view.stop()
        self.view.canvas.delete.assert_called_with("hint")
        self.view.canvas.create_oval.assert_not_called()
        self.view.canvas.create_rectangle.assert_not_called()
        for name in ("practice", "previous", "forward"):
            getattr(self.view, name).configure.assert_called_with(state="disabled")
        self.view.click()
        self.view.next()
        self.view.back()
        self.assertEqual(self.view.session.index, 1)
        self.assertEqual(self.view.session.total_clicks, 0)

    def test_close_cleans_canvas_once_and_late_layout_is_ignored(self):
        self.view.close()
        self.assertTrue(self.view.closed)
        self.assertTrue(self.view.session.stopped)
        self.view.canvas.delete.assert_called_with("all")
        self.view.root.destroy.assert_called_once()
        self.view.canvas.reset_mock()
        self.view.close()
        self.view.layout(Mock(width=999, height=999))
        self.view.draw_hint()
        self.view.canvas.coords.assert_not_called()
        self.view.canvas.delete.assert_not_called()

    def test_hint_uses_canvas_bounds_and_disappears_in_check(self):
        self.view.draw_hint()
        self.view.canvas.create_rectangle.assert_called_once()
        coords = self.view.canvas.create_rectangle.call_args.args
        self.assertEqual(coords, (88, 88, 252, 162))
        self.view.next()
        self.view.canvas.create_oval.assert_called_once()
        self.view.canvas.reset_mock()
        self.view.next()
        self.view.canvas.delete.assert_called_with("hint")
        self.view.canvas.create_oval.assert_not_called()
        self.view.canvas.create_rectangle.assert_not_called()


if __name__ == "__main__":
    unittest.main()
