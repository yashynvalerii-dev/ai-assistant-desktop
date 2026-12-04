"""Offline IPC regressions. Mock workers only; no native backend or GUI."""
import contextlib
import io
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

from object_repository import diagnostics as d, supervisor
from object_repository import context_cli, __main__ as baseline_cli
from calculator_tutor.worker import safe_error_code


class DiagnosticTests(unittest.TestCase):
    def run_failure(self, stderr):
        process = Mock()
        process.communicate.return_value = (b'private output', stderr)
        process.returncode = process.poll.return_value = 2
        with patch.object(supervisor.sys, 'version_info', (3, 14, 10)), patch.object(supervisor, 'stop_owned') as stop:
            with self.assertRaises(d.CaptureFailure) as error:
                supervisor.run_capture(Path('synthetic.exe'), 'main', popen=Mock(return_value=process))
        stop.assert_called_once_with(process)
        process.wait.assert_called_once_with(timeout=2)
        return error.exception

    def test_numeric_fields_survive_worker_supervisor_cli_boundary(self):
        for count in (0, 1, 2):
            for stage in d.STAGES:
                wire = d.worker_diagnostic(ValueError('MAIN_CONTEXT_NOT_FOREGROUND'), stage, count)
                error = self.run_failure(wire.encode())
                self.assertEqual(str(error), 'CAPTURE_FAILED')
                self.assertEqual((error.reason, error.stage, error.completed), ('MAIN_CONTEXT_NOT_FOREGROUND', stage, count))
                self.assertEqual(d.format_error(error), wire.strip())
        # T-006's legacy contract remains unchanged; Scanner no longer routes here.
        self.assertEqual(safe_error_code(ValueError('FOCUS_TIMEOUT')), 'FOCUS_TIMEOUT')
        self.assertEqual(safe_error_code(ValueError('CAPTURE_FAILED_REASON_STAGE_0')), 'VALUEERROR')

    def test_unknown_private_and_malformed_worker_stderr_fail_closed(self):
        for raw in (b'', b'CAPTURE_FAILED:PRIVATE_UPPERCASE:binding:0\n',
                    b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:unknown_stage:0\n',
                    b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:3\n',
                    b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:-1\n',
                    b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:True\n',
                    b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:0\nprivate',
                    b'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:0\n' + b'x'*300,
                    b'Traceback private document', b'\xff', b'x'*257):
            with self.subTest(raw=raw[:50]):
                error = self.run_failure(raw)
                self.assertEqual(d.format_error(error), 'CAPTURE_FAILED:UNKNOWN_ERROR:unknown:0')

    def test_worker_emitter_never_forwards_unknown_message_or_class_name(self):
        class PRIVATE_CLASS(Exception):
            def __str__(self):
                raise AssertionError('Provider str must never be called')
        for error in (ValueError('PRIVATE_UPPERCASE'), ValueError('private document'),
                      OSError('private file'), PRIVATE_CLASS()):
            self.assertEqual(d.worker_diagnostic(error, 'sample_1', 1), 'CAPTURE_FAILED:UNKNOWN_ERROR:sample_1:1\n')
        self.assertEqual(d.worker_diagnostic(ValueError('SCAN_DEADLINE'), 'private stage', True),
                         'CAPTURE_FAILED:SCAN_DEADLINE:unknown:0\n')
        self.assertEqual(d.worker_diagnostic(ValueError('SCAN_DEADLINE'), 'binding', 999),
                         'CAPTURE_FAILED:SCAN_DEADLINE:binding:0\n')

    def test_crlf_supported_and_typed_fields_revalidated(self):
        error = self.run_failure(b'CAPTURE_FAILED:FOREIGN_UIA_PROCESS:sample_2:1\r\n')
        error.reason, error.stage, error.completed = 'PRIVATE', 'private', -1
        self.assertEqual(d.format_error(error), 'CAPTURE_FAILED:UNKNOWN_ERROR:unknown:0')

    def test_both_cli_boundaries_preserve_fields_without_traceback(self):
        for module in (context_cli, baseline_cli):
            stderr = io.StringIO()
            with patch.object(module, 'read_json', side_effect=d.CaptureFailure('EXECUTABLE_MISMATCH', 'binding', 0)), contextlib.redirect_stderr(stderr):
                self.assertEqual(module.main(['preview', 'not-read.json']), 2)
            self.assertEqual(stderr.getvalue(), 'CAPTURE_FAILED:EXECUTABLE_MISMATCH:binding:0\n')

    def test_both_worker_emitters_use_closed_contract_without_loading_uia(self):
        from object_repository import worker, context_worker
        for module in (worker, context_worker):
            stderr = io.StringIO()
            with patch.object(module.sys, 'version_info', (3, 14, 10)), patch.object(module, 'label', side_effect=ValueError('EXECUTABLE_MISMATCH')), contextlib.redirect_stderr(stderr):
                args = ['--approved-readonly', '--confirm-empty-document', '--expected-exe', 'synthetic.exe', '--context', 'main']
                if module is context_worker:
                    args += ['--approved-static-names', '--session', 'not-read', '--policy', 'not-read', '--policy-sha256', 'not-read']
                self.assertEqual(module.main(args), 2)
            self.assertEqual(stderr.getvalue(), 'CAPTURE_FAILED:EXECUTABLE_MISMATCH:validation:0\n')

    def test_timeout_and_stop_clean_up_owned_worker_and_expose_no_command(self):
        for failure in (subprocess.TimeoutExpired('private command', 12, output='private'), KeyboardInterrupt()):
            process = Mock()
            process.communicate.side_effect = failure
            process.poll.return_value = 0
            with patch.object(supervisor.sys, 'version_info', (3, 14, 10)), patch.object(supervisor, 'stop_owned') as stop:
                with self.assertRaises(type(failure)):
                    supervisor.run_capture(Path('synthetic.exe'), 'main', popen=Mock(return_value=process))
            stop.assert_called_once_with(process)
            process.wait.assert_called_once_with(timeout=2)
        self.assertEqual(d.format_error(subprocess.TimeoutExpired('private command', 12)), 'WORKER_TIMEOUT')
        for module in (context_cli, baseline_cli):
            stderr = io.StringIO()
            with patch.object(module, 'read_json', side_effect=KeyboardInterrupt), contextlib.redirect_stderr(stderr):
                self.assertEqual(module.main(['preview', 'not-read.json']), 130)
            self.assertEqual(stderr.getvalue(), 'STOPPED\n')

    def test_timeout_cli_does_not_render_raw_exception(self):
        for module in (context_cli, baseline_cli):
            stderr = io.StringIO()
            with patch.object(module, 'read_json', side_effect=subprocess.TimeoutExpired('private command', 12)), contextlib.redirect_stderr(stderr):
                self.assertEqual(module.main(['preview', 'not-read.json']), 2)
            self.assertEqual(stderr.getvalue(), 'WORKER_TIMEOUT\n')

    def test_literal_scanner_codes_are_explicitly_reviewed_in_allowlist(self):
        import ast
        for path in (Path(__file__).resolve().parents[1] / 'object_repository').glob('*.py'):
            if path.name == 'diagnostics.py':
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ('fail', 'ValueError') and node.args and isinstance(node.args[0], ast.Constant) and type(node.args[0].value) is str:
                    self.assertIn(node.args[0].value, d.REASONS)
