from pathlib import Path
import unittest

from tutor_demo.scenario import load_lesson
from tutor_demo.session import Session

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "training_lesson.json"


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(load_lesson(EXAMPLE))

    def test_show_and_check_never_accept_clicks(self):
        self.assertFalse(self.session.back())
        self.assertFalse(self.session.click())
        self.assertIsNone(self.session.result())
        self.session.next()
        self.session.next()
        self.assertFalse(self.session.click())
        self.assertFalse(self.session.next())
        self.assertEqual(self.session.total_clicks, 0)
        self.assertFalse(self.session.result())

    def test_manual_repeat_and_success(self):
        self.session.next()
        self.assertTrue(self.session.click())
        self.assertEqual(self.session.index, 1)  # A click never advances the lesson.
        self.assertIsNone(self.session.result())
        self.session.next()
        self.assertTrue(self.session.result())

    def test_extra_clicks_fail_and_back_starts_clean_attempt(self):
        self.session.next()
        self.session.click()
        self.session.click()
        self.session.next()
        self.assertFalse(self.session.result())
        self.session.back()
        self.assertEqual(self.session.attempt_clicks, 0)
        self.assertEqual(self.session.total_clicks, 2)
        self.session.click()
        self.session.next()
        self.assertTrue(self.session.result())
        self.assertEqual(self.session.total_clicks, 3)

    def test_back_to_show_does_not_restore_old_attempt(self):
        self.session.next()
        self.session.click()
        self.session.back()
        self.session.next()
        self.assertEqual(self.session.attempt_clicks, 0)

    def test_stop_is_terminal_and_idempotent_at_every_step(self):
        for index in range(3):
            with self.subTest(index=index):
                session = Session(self.session.lesson)
                for _ in range(index):
                    session.next()
                session.stop()
                session.stop()
                self.assertFalse(session.next())
                self.assertFalse(session.back())
                self.assertFalse(session.click())
                self.assertEqual(session.index, index)
                self.assertEqual(session.total_clicks, 0)
                self.assertIsNone(session.result())


if __name__ == "__main__":
    unittest.main()
