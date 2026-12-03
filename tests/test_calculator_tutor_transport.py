"""Private transport tests with fake processes/streams; never spawn a worker."""
import io
import logging
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch

from calculator_tutor.client import WorkerClient
from calculator_tutor.engine import Engine, Executor
from calculator_tutor.lesson import LessonSession
from calculator_tutor.protocol import decode, encode
from calculator_tutor.worker import RenderFailureHandler, safe_error_code, serve


class ClientTests(unittest.TestCase):
    def client(self):
        client = WorkerClient(Path('worker-python'), Path('package'), Path('journal'), clock=lambda: 10., foreground_grant=Mock(return_value=True))
        client.process = Mock()
        client.process.poll.return_value = None
        client.process.pid = 123
        client.process.stdin = io.BytesIO()
        client.process.stdout = io.BytesIO()
        return client

    def test_one_pending_and_no_replay_after_stop(self):
        client = self.client()
        client.send('bind')
        with self.assertRaises(RuntimeError): client.send('show')
        client.messages.put(dict(v=1, id=1, ok=True, view=LessonSession().view()))
        self.assertEqual(len(client.poll()), 1)
        client.send('ready', True)
        client.stop()
        client.messages.put(dict(v=1, id=2, ok=True, view=LessonSession().view()))
        self.assertEqual(client.poll(), [])
        with self.assertRaises(RuntimeError): client.send('show')
        requests = [decode(s + b'\n') for s in client.process.stdin.getvalue().splitlines()]
        self.assertEqual([r['op'] for r in requests], ['bind', 'ready', 'stop'])

    def test_only_explicit_show_grants_only_owned_child_foreground(self):
        client = self.client()
        client.send('show')
        client.foreground_grant.assert_called_once_with(123)
        self.assertTrue(client.last_foreground_grant)
        client.stop()
        client.foreground_grant.assert_called_once()
        client = self.client()
        client.send('check')
        client.foreground_grant.assert_not_called()

    def test_command_timeout_stops_then_terminates_only_owned_process(self):
        client = self.client()
        client.send('show')
        client.clock = lambda: 23.
        client.poll()
        self.assertTrue(client.stopping)
        self.assertTrue(client.error)
        client.process.terminate.assert_not_called()
        client.clock = lambda: 25.
        client.poll()
        client.process.terminate.assert_called_once()

    def test_bad_output_oversize_or_unsolicited_stops(self):
        for output in (b'{"v":1}\n', b' ' * 4097, encode(dict(v=1,id=4,ok=True,view=LessonSession().view()))):
            client = self.client()
            client.process.stdout = io.BytesIO(output)
            client._read()
            client.poll()
            self.assertTrue(client.error)
            self.assertTrue(client.stopping)

    def test_exit_closes_pipes_and_no_retry(self):
        client = self.client()
        client.process.poll.return_value = 2
        client.poll()
        self.assertTrue(client.closed)
        self.assertTrue(client.stopping)
        self.assertTrue(client.process.stdin.closed)
        with self.assertRaises(RuntimeError): client.send('bind')

    def test_launch_command_no_shell_or_server_and_input_default_disabled(self):
        process = Mock()
        process.poll.return_value = None
        process.stdout = io.BytesIO()
        popen = Mock(return_value=process)
        client = WorkerClient(Path('python'), Path('package'), Path('journal'), popen=popen)
        with patch('calculator_tutor.client.threading.Thread'):
            client.start()
        args, kwargs = popen.call_args
        self.assertNotIn('--approved-demo-input', args[0])
        self.assertNotIn('shell', kwargs)
        self.assertIn('calculator_tutor.worker', args[0])
        self.assertEqual(kwargs['env']['ANONYMIZED_TELEMETRY'], 'false')
        self.assertNotIn('PYTHONPATH', kwargs['env'])


class WorkerTests(unittest.TestCase):
    def test_error_code_does_not_expose_paths_or_raw_provider_text(self):
        self.assertEqual(safe_error_code(ValueError('FOCUS_TIMEOUT')), 'FOCUS_TIMEOUT')
        self.assertEqual(safe_error_code(OSError('private file or window 123')), 'OSERROR')

    def test_invalid_operation_cancels_without_target_or_input(self):
        target = Mock()
        executor = Executor(target, Mock(), threading.Event())
        result = serve(Engine(executor), io.BytesIO(encode(dict(v=1,id=1,op='exec',confirmed=False))), io.BytesIO())
        self.assertEqual(result, 2)
        target.bind.assert_not_called()
        target.invoke.assert_not_called()

    def test_eof_and_stop_are_terminal_without_input(self):
        for data in (b'', encode(dict(v=1,id=1,op='stop',confirmed=False))):
            target = Mock()
            executor = Executor(target, Mock(), threading.Event())
            self.assertEqual(serve(Engine(executor), io.BytesIO(data), io.BytesIO()), 0)
            self.assertTrue(executor.stop_event.is_set())
            target.invoke.assert_not_called()

    def test_render_error_sets_stop_without_gui_internal_access(self):
        stop = threading.Event()
        handler = RenderFailureHandler(stop)
        record = logging.LogRecord('windows_mcp.desktop.flash_overlay', logging.DEBUG,
                                   '', 0, 'render failed', (), (RuntimeError, RuntimeError(), None))
        handler.emit(record)
        self.assertTrue(stop.is_set())
