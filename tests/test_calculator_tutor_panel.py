"""Panel handlers on widget doubles only. Tk() is never constructed."""
import contextlib
import io
import unittest
from unittest.mock import Mock, patch

from calculator_tutor.__main__ import main
from calculator_tutor.lesson import LessonSession
from calculator_tutor.panel import TeacherPanel


class PanelTests(unittest.TestCase):
    def panel(self):
        panel = TeacherPanel.__new__(TeacherPanel)
        panel.root, panel.client = Mock(), Mock()
        panel.client.pending = None
        panel.client.error = panel.client.closed = False
        panel.client.allow_input = True
        panel.view = LessonSession().view()
        panel.stopped = panel.closing = False
        panel.timer = None
        for key in ('title','explanation','restore','message','prepared','practiced'):
            setattr(panel, key, Mock())
        panel.prepared.get.return_value = panel.practiced.get.return_value = False
        panel.buttons = {key:Mock() for key in ('bind','ready','show','practice','check','repeat','next')}
        return panel

    def test_confirmation_and_pending_disable_action(self):
        panel = self.panel()
        panel.view['phase'] = 'restore'
        panel.refresh()
        panel.buttons['ready'].configure.assert_called_with(state='disabled')
        panel.prepared.get.return_value = True
        panel.refresh()
        panel.buttons['ready'].configure.assert_called_with(state='normal')
        panel.client.pending = (1, 10.)
        panel.command('ready')
        panel.client.send.assert_not_called()

    def test_stop_and_close_do_not_send_further_lessons(self):
        panel = self.panel()
        panel.stop()
        panel.stop()
        panel.command('show')
        panel.client.stop.assert_called_once()
        panel.client.send.assert_not_called()
        panel.close()
        self.assertTrue(panel.closing)
        panel.root.destroy.assert_not_called()
        panel.client.closed = True
        panel.client.poll.return_value = []
        panel.poll()
        panel.root.destroy.assert_called_once()

    def test_late_response_cannot_resume_after_stop(self):
        panel = self.panel()
        panel.stop()
        panel.client.poll.return_value = [dict(view=LessonSession().view())]
        panel.poll()
        self.assertEqual(panel.view['phase'], 'stopped')
        panel.client.send.assert_not_called()

    def test_practice_ui_does_not_allow_show(self):
        panel = self.panel()
        panel.view['phase'] = 'practice'
        panel.refresh()
        panel.buttons['show'].configure.assert_called_with(state='disabled')
        panel.buttons['check'].configure.assert_called_with(state='normal')

    def test_missing_approval_rejected_before_tk_or_process(self):
        with patch('tkinter.Tk', side_effect=AssertionError('GUI forbidden')) as tk, \
             patch('subprocess.Popen', side_effect=AssertionError('Process forbidden')) as process, \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([])
        tk.assert_not_called()
        process.assert_not_called()
