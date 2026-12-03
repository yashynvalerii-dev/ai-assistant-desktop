"""Panel handlers on widget doubles only. Tk() is never constructed."""
import contextlib
import io
import unittest
from unittest.mock import Mock, patch

from calculator_tutor.__main__ import main
from calculator_tutor.lesson import LessonSession
from calculator_tutor.panel import TeacherPanel, progress_text, visible_actions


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
        panel.pending_op = None
        panel.demo_pending = False
        panel.check_attempted = False
        panel.completed, panel.skipped = {}, set()
        for key in ('title','phase_label','progress','controls','explanation','restore','message'):
            setattr(panel, key, Mock())
        panel.buttons = {key:Mock() for key in ('bind','ready','show','practice','check','repeat','next','close')}
        return panel

    def test_ready_click_confirms_restoration_and_pending_blocks_duplicate(self):
        panel = self.panel()
        panel.view['phase'] = 'restore'
        panel.refresh()
        panel.buttons['ready'].configure.assert_called_with(state='normal')
        panel.command('ready')
        panel.client.send.assert_called_once_with('ready', True)
        panel.client.send.reset_mock()
        panel.client.pending = (1, 10.)
        panel.command('ready')
        panel.client.send.assert_not_called()

    def test_ready_outside_restoration_never_sends_confirmation(self):
        panel = self.panel()
        for phase in ('unbound', 'ready', 'showing', 'demonstrated', 'practice', 'complete', 'stopped'):
            panel.view['phase'] = phase
            panel.command('ready')
        panel.client.send.assert_not_called()

    def test_combined_ready_button_runs_one_demo_after_ack_only(self):
        panel = self.panel()
        panel.view.update(phase='restore', mode='demo')
        panel.refresh()
        self.assertIn(unittest.mock.call(text='Готов — показать'),
                      panel.buttons['ready'].configure.call_args_list)
        panel.command('ready')
        panel.client.send.assert_called_once_with('ready', True)
        self.reply(panel, 'ready')
        self.reply(panel, 'demonstrated')
        self.assertEqual(panel.client.send.call_args_list,
                         [unittest.mock.call('ready', True), unittest.mock.call('show', False)])
        self.assertFalse(panel.demo_pending)

    def test_practice_ready_never_schedules_show(self):
        panel = self.panel()
        panel.view.update(phase='restore', mode='practice')
        panel.command('ready')
        self.reply(panel, 'practice')
        panel.client.send.assert_called_once_with('ready', True)
        self.assertFalse(panel.demo_pending)

    def test_yes_enters_practice_without_second_click_or_automated_show(self):
        for phase in ('demonstrated', 'practice'):
            with self.subTest(phase=phase):
                panel = self.panel()
                panel.view.update(phase=phase, mode='demo' if phase == 'demonstrated' else 'practice')
                panel.command('practice')
                panel.view['mode'] = 'practice'
                self.reply(panel, 'restore')
                self.reply(panel, 'practice')
                self.assertEqual(panel.client.send.call_args_list,
                                 [unittest.mock.call('practice', False), unittest.mock.call('ready', True)])
                self.assertFalse(panel.demo_pending)
                self.assertFalse(panel.check_attempted)
                self.assertEqual(panel.completed, {})
                self.assertEqual(panel.view['phase'], 'practice')

    def test_practice_failure_stop_and_wrong_mode_do_not_continue(self):
        for cause in ('error', 'stop', 'wrong_mode', 'connection'):
            with self.subTest(cause=cause):
                panel = self.panel()
                panel.view['phase'] = 'demonstrated'
                panel.command('practice')
                panel.client.send.reset_mock()
                panel.view['mode'] = 'demo' if cause == 'wrong_mode' else 'practice'
                if cause == 'stop':
                    panel.stop()
                if cause == 'connection':
                    panel.client.error = True
                self.reply(panel, 'restore', ok=cause != 'error')
                panel.client.send.assert_not_called()
                self.assertFalse(panel.demo_pending)

    def test_failed_or_cancelled_combined_ready_never_shows(self):
        for cancel in (False, True):
            panel = self.panel()
            panel.view.update(phase='restore',mode='demo')
            panel.command('ready')
            if cancel:
                panel.stop()
            panel.client.send.reset_mock()
            self.reply(panel, 'ready' if cancel else 'restore', ok=cancel)
            panel.client.send.assert_not_called()
            self.assertFalse(panel.demo_pending)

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

    def test_next_uses_check_result_without_a_practice_checkbox(self):
        panel = self.panel()
        panel.view.update(phase='practice', checked=True)
        panel.check_attempted = True
        panel.refresh()
        panel.buttons['next'].configure.assert_called_with(state='normal')
        panel.command('next')
        panel.client.send.assert_called_once_with('next', True)

    def test_readonly_check_does_not_confirm_navigation(self):
        panel = self.panel()
        panel.view['phase'] = 'practice'
        panel.command('check')
        panel.client.send.assert_called_once_with('check', False)

    def test_next_blocks_mismatch_and_unchecked_but_unknown_is_not_success(self):
        panel = self.panel()
        panel.view.update(phase='practice',checked=False)
        panel.check_attempted = True
        panel.command('next')
        panel.client.send.assert_not_called()
        panel.view['checked'] = None
        panel.check_attempted = False
        panel.command('next')
        panel.client.send.assert_not_called()
        panel.check_attempted = True
        panel.command('next')
        panel.client.send.assert_called_once_with('next', True)
        next_view = dict(panel.view, index=1, phase='restore')
        panel.client.poll.return_value = [dict(ok=True,view=next_view)]
        panel.poll()
        self.assertEqual(panel.completed, {0:False})
        text = progress_text(panel.view,panel.completed,set())
        self.assertIn('проверено: 0/5',text)
        self.assertIn('Пройдено без подтверждённого результата',text)
        self.assertNotIn('✓',text)

    def test_completion_signal_and_fault_reason_survive_refresh(self):
        panel = self.panel()
        view = LessonSession().view()
        view['phase'] = 'demonstrated'
        panel.client.poll.return_value = [dict(ok=True,view=view)]
        panel.poll()
        panel.root.bell.assert_called_once()
        view = LessonSession().view()
        view.update(phase='stopped', message='Остановлено (FOCUS_TIMEOUT).')
        panel.client.poll.return_value = [dict(ok=False,view=view)]
        panel.poll()
        self.assertIn('FOCUS_TIMEOUT',panel.view['message'])

    def test_missing_approval_rejected_before_tk_or_process(self):
        with patch('tkinter.Tk', side_effect=AssertionError('GUI forbidden')) as tk, \
             patch('subprocess.Popen', side_effect=AssertionError('Process forbidden')) as process, \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([])
        tk.assert_not_called()
        process.assert_not_called()

    def test_only_current_actions_visible_and_progress_never_invents_completion(self):
        panel = self.panel()
        panel.refresh()
        panel.buttons['bind'].grid.assert_called_once()
        panel.buttons['show'].grid_remove.assert_called_once()
        self.assertEqual(visible_actions('demonstrated'),('practice','repeat'))
        self.assertEqual(visible_actions('practice'),('check','repeat'))
        self.assertEqual(visible_actions('practice',True,True),('next','repeat'))
        self.assertEqual(visible_actions('practice',None,True),('next','repeat'))
        panel.view.update(index=4)
        text=progress_text(panel.view,{},set(range(4)))
        self.assertIn('0/5',text)
        self.assertIn('Вне этого прохода',text)
        self.assertNotIn('✓',text)

    def test_manual_next_updates_progress_and_not_demonstration(self):
        panel = self.panel()
        panel.view.update(phase='practice',checked=True)
        panel.pending_op='next'
        next_view=LessonSession().view()
        next_view.update(index=1,phase='restore')
        panel.client.poll.return_value=[dict(ok=True,view=next_view)]
        panel.poll()
        self.assertEqual(panel.completed,{0:True})
        self.assertIn('1/5',progress_text(panel.view,panel.completed,set()))

    def reply(self, panel, phase, ok=True):
        view = dict(panel.view, phase=phase)
        panel.client.pending = None
        panel.client.poll.return_value = [dict(ok=ok, view=view)]
        panel.poll()

    def test_explicit_repeat_runs_one_ready_show_chain_without_extra_clicks(self):
        panel = self.panel()
        panel.view['phase'] = 'demonstrated'
        panel.command('repeat')
        self.reply(panel, 'restore')
        self.reply(panel, 'ready')
        self.reply(panel, 'demonstrated')
        self.assertEqual(panel.client.send.call_args_list,
                         [unittest.mock.call('repeat', False), unittest.mock.call('ready', True),
                          unittest.mock.call('show', False)])
        self.assertFalse(panel.demo_pending)

    def test_repeat_failure_and_stop_never_continue_the_chain(self):
        for stage in ('repeat', 'ready'):
            with self.subTest(stage=stage):
                panel = self.panel()
                panel.view['phase'] = 'demonstrated'
                panel.command('repeat')
                if stage == 'ready':
                    self.reply(panel, 'restore')
                panel.client.send.reset_mock()
                self.reply(panel, 'restore', ok=False)
                self.assertFalse(panel.demo_pending)
                panel.client.send.assert_not_called()
        panel = self.panel()
        panel.view['phase'] = 'demonstrated'
        panel.command('repeat')
        panel.stop()
        panel.client.send.reset_mock()
        self.reply(panel, 'restore')
        panel.client.send.assert_not_called()
        self.assertFalse(panel.demo_pending)

    def test_failed_show_returns_to_manual_restoration_without_replay(self):
        panel = self.panel()
        panel.view['phase'] = 'demonstrated'
        panel.command('repeat')
        self.reply(panel, 'restore')
        self.reply(panel, 'ready')
        panel.client.send.reset_mock()
        self.reply(panel, 'restore', ok=False)
        panel.client.send.assert_not_called()
        self.assertFalse(panel.demo_pending)

    def test_readonly_mode_never_automatically_replays(self):
        panel = self.panel()
        panel.client.allow_input = False
        panel.view['phase'] = 'demonstrated'
        panel.command('repeat')
        self.reply(panel, 'restore')
        panel.client.send.assert_called_once_with('repeat', False)
