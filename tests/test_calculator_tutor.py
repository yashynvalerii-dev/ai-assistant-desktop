"""Mock-only T-006 acceptance: no windows, native constructors or real Invoke."""
import copy
import io
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from calculator_pilot.core import Rect
from calculator_tutor.engine import Engine, Executor, Journal, Observation
from calculator_tutor.flash import FlashLease
from calculator_tutor.lesson import LessonSession, STEPS, normalize_state
from calculator_tutor.protocol import decode, encode, request, response
from calculator_tutor.windows import Ticket, WindowsTarget


class Timer:
    def __init__(self, duration, callback):
        self.duration, self.callback = duration, callback
        self.started = self.cancelled = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


class PublicBackend:
    """No internal attributes or methods of Windows-MCP exist on this fake."""
    def __init__(self):
        self.shows, self.cancels = [], 0
        self.ack = True

    def show_capture_flash(self, rect):
        self.shows.append(rect)

    def cancel_active_flash(self, timeout):
        assert timeout == 0.25
        self.cancels += 1
        return self.ack


class FlashTests(unittest.TestCase):
    def test_external_short_duration_only_uses_public_api(self):
        backend = PublicBackend()
        lease = FlashLease(backend, .2, Timer)
        rect = Rect(-100, 10, -50, 50)
        lease.start(rect)
        self.assertEqual(backend.shows, [rect])
        self.assertEqual(lease.timer.duration, .2)
        self.assertTrue(lease.timer.started)
        lease.timer.callback()
        self.assertTrue(lease.ack)
        self.assertTrue(lease.done.is_set())
        self.assertEqual(backend.cancels, 1)

    def test_timer_stop_race_idempotent_cancel(self):
        backend = PublicBackend()
        lease = FlashLease(backend, timer_factory=Timer)
        lease.start(Rect(0, 0, 20, 20))
        barrier = threading.Barrier(3)
        def finish():
            barrier.wait()
            lease.cancel()
        threads = [threading.Thread(target=finish) for _ in range(2)]
        for t in threads:
            t.start()
        barrier.wait()
        for t in threads:
            t.join(timeout=1)
            self.assertFalse(t.is_alive())
        lease.timer.callback()
        self.assertEqual(backend.cancels, 1)
        self.assertTrue(lease.timer.cancelled)
        with self.assertRaises(RuntimeError):
            lease.start(Rect(0, 0, 20, 20))

    def test_stop_before_start_and_invalid_duration_or_rect(self):
        backend = PublicBackend()
        for duration in (0, -1, 3.6, float('nan'), True):
            with self.assertRaises(ValueError):
                FlashLease(backend, duration)
        lease = FlashLease(backend, timer_factory=Timer)
        with self.assertRaises(ValueError):
            lease.start(None)
        self.assertTrue(lease.cancel())
        with self.assertRaises(RuntimeError):
            lease.start(Rect(0, 0, 20, 20))
        self.assertEqual(backend.shows, [])

    def test_cancel_failure_is_not_cleanup_success(self):
        backend = PublicBackend()
        backend.ack = False
        lease = FlashLease(backend, timer_factory=Timer)
        lease.start(Rect(0, 0, 20, 20))
        self.assertFalse(lease.cancel())
        self.assertFalse(lease.cancel())
        self.assertEqual(backend.cancels, 1)

    def test_show_exception_still_cancels(self):
        backend = PublicBackend()
        backend.show_capture_flash = Mock(side_effect=OSError())
        lease = FlashLease(backend, timer_factory=Timer)
        with self.assertRaises(OSError):
            lease.start(Rect(0, 0, 20, 20))
        self.assertTrue(lease.closed)
        self.assertEqual(backend.cancels, 1)


class InstantLease:
    def __init__(self, backend):
        self.backend = backend
        self.done = threading.Event()
        self.after_start = lambda: None

    def start(self, rect):
        self.backend.show_capture_flash(rect)
        self.after_start()
        self.done.set()

    def cancel(self):
        return self.backend.cancel_active_flash(.25)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.target = Mock()
        self.target.foreground.return_value = True
        self.target.invoke.return_value = True
        self.target.observe.side_effect = lambda step: Observation(Rect(0, 0, 20, 20), step.before, 10., object())
        self.target.read_state.side_effect = lambda: self.engine.session.step.after
        self.backend = PublicBackend()
        self.executor = Executor(self.target, self.backend, self.stop, True,
                                 clock=lambda: 10., sleep=lambda _: None, lease_factory=InstantLease)
        self.engine = Engine(self.executor)

    def prepare(self):
        self.engine.handle('bind')
        self.engine.handle('ready', True)

    def test_full_lesson_manual_transitions_one_action_per_show(self):
        self.engine.handle('bind')
        for index, step in enumerate(STEPS):
            self.assertEqual(self.engine.session.index, index)
            self.engine.handle('ready', True)
            self.engine.handle('show')
            self.assertEqual(self.engine.session.phase, 'demonstrated')
            self.assertEqual(self.engine.session.index, index)
            self.assertEqual(self.target.invoke.call_count, index + 1)
            self.engine.handle('practice')
            self.assertEqual(self.engine.session.phase, 'restore')
            self.engine.handle('ready', True)
            self.engine.handle('check')
            self.assertTrue(self.engine.session.checked)
            self.engine.handle('next', True)
        self.assertEqual(self.engine.session.phase, 'complete')
        self.assertEqual(len(self.backend.shows), 5)

    def test_no_confirmation_and_no_practice_input(self):
        self.engine.handle('bind')
        with self.assertRaises(ValueError):
            self.engine.handle('ready', False)
        self.engine.handle('ready', True)
        self.engine.handle('show')
        self.engine.handle('practice')
        self.engine.handle('ready', True)
        for op in ('show', 'next'):
            with self.assertRaises(ValueError):
                self.engine.handle(op)
        self.target.invoke.assert_called_once()

    def test_repeat_requires_manual_restore_again(self):
        self.prepare()
        self.engine.handle('show')
        self.engine.handle('repeat')
        with self.assertRaises(ValueError):
            self.engine.handle('show')
        self.engine.handle('ready', True)
        self.engine.handle('show')
        self.assertEqual(self.target.invoke.call_count, 2)
        self.assertEqual(self.engine.session.index, 0)

    def test_confidence_follows_checked_or_manual_result_not_next_step(self):
        self.prepare()
        self.engine.handle('show')
        self.engine.handle('practice')
        self.engine.handle('ready', True)
        self.engine.handle('check')
        self.engine.handle('next', True)
        event = self.engine.journal.events[-1]
        self.assertEqual((event['step'], event['confidence']), (0, 'verified'))
        self.engine.handle('ready', True)
        self.engine.handle('show')
        self.engine.handle('practice')
        self.engine.handle('ready', True)
        self.engine.handle('next', True)
        self.assertEqual(self.engine.journal.events[-1]['confidence'], 'unknown')

    def test_geometry_or_state_changes_during_hint_cancel_before_input(self):
        self.prepare()
        lease = InstantLease(self.backend)
        lease.start = lambda rect: self.backend.show_capture_flash(rect)
        self.executor.lease_factory = lambda _: lease
        self.target.observe.side_effect = [
            Observation(Rect(0, 0, 20, 20), None, 10., object()),
            Observation(Rect(1, 0, 21, 20), None, 10., object())]
        with self.assertRaises(ValueError):
            self.engine.handle('show')
        self.target.invoke.assert_not_called()
        self.assertGreater(self.backend.cancels, 0)

    def test_wrong_state_focus_or_disabled_input_never_invokes(self):
        for cause in ('state', 'focus', 'permission'):
            with self.subTest(cause=cause):
                self.setUp()
                self.prepare()
                self.engine.session.index = 1
                if cause == 'state':
                    self.target.observe.return_value = Observation(Rect(0, 0, 20, 20), ('5', ''), 10., object())
                    self.target.observe.side_effect = None
                elif cause == 'focus':
                    self.target.foreground.return_value = False
                else:
                    self.executor.allow_input = False
                with self.assertRaises(ValueError):
                    self.engine.handle('show')
                self.target.invoke.assert_not_called()
                self.assertEqual(self.engine.session.phase, 'restore' if cause == 'state' else 'stopped')

    def test_precondition_block_requires_fresh_manual_ready_not_whole_lesson_restart(self):
        self.prepare()
        self.engine.session.index = 1
        original = self.target.observe.side_effect
        self.target.observe.side_effect = lambda step: Observation(Rect(0,0,20,20),('5',''),10.,object())
        with self.assertRaises(ValueError): self.engine.handle('show')
        self.assertEqual(self.engine.session.phase,'restore')
        self.assertFalse(self.stop.is_set())
        with self.assertRaises(ValueError): self.engine.handle('show')
        self.target.invoke.assert_not_called()
        self.target.observe.side_effect = original
        self.engine.handle('ready',True)
        self.engine.handle('show')
        self.target.invoke.assert_called_once()

    def test_explicit_resume_starts_unbound_and_not_ready(self):
        engine = Engine(self.executor,start_index=2)
        self.assertEqual((engine.session.index,engine.session.phase),(2,'unbound'))
        with self.assertRaises(ValueError): engine.handle('show')
        self.target.invoke.assert_not_called()
        for invalid in (True,-1,5):
            with self.assertRaises(ValueError): LessonSession(invalid)

    def test_stop_before_input_and_after_hint(self):
        self.prepare()
        self.executor.cancel()
        with self.assertRaises(RuntimeError):
            self.engine.handle('show')
        self.target.invoke.assert_not_called()
        self.setUp()
        self.prepare()
        def factory(backend):
            lease = InstantLease(backend)
            lease.after_start = self.executor.cancel
            return lease
        self.executor.lease_factory = factory
        with self.assertRaises(RuntimeError):
            self.engine.handle('show')
        self.target.invoke.assert_not_called()

    def test_focus_loss_after_hint_and_unknown_invoke_never_retry(self):
        self.prepare()
        self.target.guard.side_effect = [None, ValueError('FOREGROUND_CHANGED')]
        with self.assertRaises(ValueError):
            self.engine.handle('show')
        self.target.invoke.assert_not_called()
        self.setUp()
        self.prepare()
        self.target.invoke.side_effect = OSError('provider failed after possible delivery')
        with self.assertRaises(OSError):
            self.engine.handle('show')
        self.target.invoke.assert_called_once()
        with self.assertRaises(RuntimeError):
            self.engine.handle('show')
        self.target.invoke.assert_called_once()

    def test_stop_terminal_and_idempotent(self):
        self.prepare()
        self.engine.handle('stop')
        self.engine.handle('stop')
        self.assertEqual(self.engine.session.phase, 'stopped')
        for op in ('ready', 'next', 'repeat', 'practice', 'check', 'show', 'bind'):
            with self.assertRaises(RuntimeError):
                self.engine.handle(op, True)
        self.target.invoke.assert_not_called()

    def test_activation_only_for_explicit_demo_not_practice(self):
        self.prepare()
        self.target.foreground.side_effect = [False, True]
        self.engine.handle('show')
        self.target.request_focus.assert_called_once()
        self.engine.handle('practice')
        self.engine.handle('ready', True)
        self.engine.handle('check')
        self.engine.handle('next', True)
        self.target.request_focus.assert_called_once()

    def test_restoration_sequence_and_local_journal_bound(self):
        self.assertEqual([s.restore for s in STEPS[1:]], [
            'Нажмите вручную: C.', 'Нажмите вручную: C → 9.',
            'Нажмите вручную: C → 9 → +.', 'Нажмите вручную: C → 9 → + → 5.'])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'journal.jsonl'
            journal = Journal(path)
            for _ in range(200):
                journal.add('check', self.engine.session, 'ok')
            self.assertEqual(len(path.read_text().splitlines()), 160)
            data = json.loads(path.read_text().splitlines()[-1])
            self.assertEqual(set(data), {'sequence', 'op', 'step', 'phase', 'result', 'elapsed_ms', 'confidence'})
            self.assertLess(path.stat().st_size, 65536)


class ProtocolTests(unittest.TestCase):
    def test_roundtrip_strict_request_and_replay(self):
        value = dict(v=1, id=1, op='show', confirmed=False)
        self.assertEqual(request(decode(encode(value))), value)
        for change in ({'id': True}, {'id': 0}, {'op': 'exec'}, {'confirmed': True}, {'path': 'x'}):
            changed = dict(value, **change)
            with self.assertRaises(ValueError):
                request(changed)
        with self.assertRaises(ValueError):
            request(value, previous=1)

    def test_bad_json_duplicate_large_nan_and_non_object(self):
        for data in (b'{"v":1,"v":1}\n', b'{"x":NaN}\n', b'[]\n', b'{}', b' ' * 4097 + b'\n'):
            with self.subTest(data=data[:30]), self.assertRaises(ValueError):
                decode(data)

    def test_response_view_validation(self):
        value = dict(v=1, id=1, ok=True, view=LessonSession().view())
        self.assertEqual(response(value), value)
        for key, invalid in (('index', True), ('phase', 'exec'), ('checked', 1), ('message', 'x' * 651)):
            changed = copy.deepcopy(value)
            changed['view'][key] = invalid
            with self.assertRaises(ValueError):
                response(changed)

    def test_exact_locale_labels_unknown_fail_closed(self):
        self.assertEqual(normalize_state('Отображать как 9', 'Выражение — 9 плюс'), ('9', '9+'))
        self.assertEqual(normalize_state('Display is 14', 'Expression is 9 plus 5 equals'), ('14', '9+5='))
        self.assertEqual(normalize_state('0', 'Пусто'), ('0', ''))
        self.assertEqual(normalize_state('Отображать как 0', 'Выражение — '), ('0', ''))
        for display, expression in (('109', ''), ('unknown 9', ''), ('9', '109+'), ('9', 'evil')):
            with self.assertRaises(ValueError):
                normalize_state(display, expression)

    def test_production_no_gui_internal_interception(self):
        import ast
        for file in (Path(__file__).parents[1] / 'calculator_tutor').glob('*.py'):
            tree = ast.parse(file.read_text(encoding='utf-8'))
            for item in ast.walk(tree):
                if isinstance(item, ast.Attribute):
                    self.assertNotIn(item.attr, {'_create_layered_window', '_run_overlay', '_push_bitmap',
                                                '_set_window_opacity', '_all_overlays', '_active_overlay', '_DURATION_MS'})


class WindowsBoundaryTests(unittest.TestCase):
    def target(self):
        target = WindowsTarget.__new__(WindowsTarget)
        target.stop_event = threading.Event()
        target.allow_input = True
        target.hwnd = 123
        target.binding = ((7, 100), Rect(0, 0, 100, 100), 96)
        target.native_state = Mock(return_value=target.binding)
        target.gui = Mock()
        target.gui.GetForegroundWindow.return_value = 123
        target.ticket = Ticket(SimpleNamespace(IsEnabled=True, IsOffscreen=False), Mock(), 10.)
        return target

    def test_wrong_foreground_identity_disabled_stop_or_stale_blocks_invoke(self):
        for cause in ('focus', 'identity', 'permission', 'stop', 'stale', 'disabled', 'wrong_ticket'):
            with self.subTest(cause=cause), patch('calculator_tutor.windows.time.monotonic', return_value=10.):
                target = self.target()
                ticket = target.ticket
                if cause == 'focus': target.gui.GetForegroundWindow.return_value = 456
                if cause == 'identity': target.native_state.return_value = ((8, 100), Rect(0, 0, 100, 100), 96)
                if cause == 'permission': target.allow_input = False
                if cause == 'stop': target.stop_event.set()
                if cause == 'stale': target.ticket = Ticket(ticket.control, ticket.pattern, 1.)
                if cause == 'disabled': ticket.control.IsEnabled = False
                if cause == 'wrong_ticket': target.ticket = None
                with self.assertRaises(ValueError): target.invoke(ticket)
                ticket.pattern.Invoke.assert_not_called()

    def test_ready_invoke_exactly_once_no_mouse_fallback(self):
        with patch('calculator_tutor.windows.time.monotonic', return_value=10.):
            target = self.target()
            ticket = target.ticket
            ticket.pattern.Invoke.return_value = True
            self.assertTrue(target.invoke(ticket))
            with self.assertRaises(ValueError): target.invoke(ticket)
            ticket.pattern.Invoke.assert_called_once_with(waitTime=0)

    def test_focus_request_only_to_bound_target_and_guarded(self):
        target = self.target()
        self.assertTrue(target.request_focus())
        target.gui.SetForegroundWindow.assert_called_once_with(123)
        target.native_state.return_value = None
        with self.assertRaises(ValueError): target.request_focus()
        target.gui.SetForegroundWindow.assert_called_once()

    def test_readonly_layout_may_move_but_demo_needs_explicit_repin(self):
        target = self.target()
        moved = (target.binding[0],Rect(10,10,110,110),96)
        target.native_state.return_value = moved
        target.guard(require_focus=False)
        with self.assertRaises(ValueError): target.guard()
        target.scan = Mock(return_value={})
        target.refresh_geometry()
        self.assertEqual(target.binding,moved)
        target.guard()
        target.native_state.return_value = (moved[0],moved[1],120)
        with self.assertRaises(ValueError):target.refresh_geometry()

    def test_scoped_scan_duplicate_missing_and_no_desktop_root(self):
        target = self.target()
        header = SimpleNamespace(AutomationId='Header', Name='Standard', IsOffscreen=False,
                                 ProcessId=7, GetChildren=lambda: [])
        target.uia = Mock()
        target.owner = Mock(return_value=(7, 100))
        root = SimpleNamespace(NativeWindowHandle=123, AutomationId='', GetChildren=lambda: [header])
        target.uia.ControlFromHandle.return_value = root
        self.assertIs(target.scan({'Header'})['Header'], header)
        target.uia.ControlFromHandle.assert_called_once_with(123)
        header.Name = 'Режим калькулятора Обычный'
        self.assertIs(target.scan({'Header'})['Header'], header)
        header.Name = 'Режим калькулятора Инженерный'
        with self.assertRaises(ValueError): target.scan({'Header'})
        header.Name = 'Standard'
        with self.assertRaises(ValueError): target.scan({'num9Button'})
        root.GetChildren = lambda: [header, header]
        with self.assertRaises(ValueError): target.scan({'Header'})
        self.assertEqual({c[0] for c in target.uia.mock_calls}, {'ControlFromHandle'})
