"""Own-worker timeout/interrupt cleanup. Never touches the target application's process."""
import os
import re
from pathlib import Path
import subprocess
import sys

from .data import MAX_TOTAL, fail, loads
from .export import validate_capture
from .diagnostics import parse_worker_diagnostic


def stop_owned(process):
    import psutil
    try:
        parent = psutil.Process(process.pid)
        owned = parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        return
    for item in reversed(owned):
        try:
            item.kill()  # psutil checks PID reuse; only the explicitly owned tree.
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(owned, timeout=2)
    if alive:
        fail('OWN_WORKER_CLEANUP_FAILED')


def run_capture(expected_exe, context, hwnd=None, timeout=12, popen=subprocess.Popen, context_request=None, environment=None, environment_only=False, environment_prepare_only=False):
    if sys.version_info[:3] != (3, 14, 10):
        fail('EXISTING_PYTHON_31410_REQUIRED')
    if type(environment_prepare_only) is not bool or environment_prepare_only and not environment_only:
        fail('INVALID_ENVIRONMENT_REQUEST')
    if type(environment_only) is not bool or environment_only and (context_request is not None or hwnd is not None or environment is not None or expected_exe is not None):
        fail('INVALID_ENVIRONMENT_REQUEST')
    module = 'object_repository.context_worker' if context_request is not None else 'object_repository.worker'
    command = [sys.executable, '-E', '-s', '-B', '-m', module,
               '--approved-readonly', '--confirm-empty-document', '--expected-exe', str(expected_exe),
               '--context', context]
    if environment_only:
        command = [sys.executable, '-E', '-s', '-B', '-m', 'object_repository.worker',
                   '--approved-readonly', '--environment-check']
        if environment_prepare_only:
            command.append('--environment-prepare-only')
    if hwnd is not None:
        command.extend(('--hwnd', str(hwnd)))
    if context_request is not None:
        base_fields = {'session', 'policy', 'policySha256', 'ownedPopup', 'reopened'}
        if (not base_fields <= set(context_request) <= base_fields | {'preliminary', 'foregroundDiagnostic'}
                or any(type(context_request.get(f, False)) is not bool for f in ('preliminary','foregroundDiagnostic'))
                or any(type(context_request[f]) is not bool for f in ('ownedPopup', 'reopened'))
                or type(context_request['policySha256']) is not str
                or not re.fullmatch(r'[a-f0-9]{64}', context_request['policySha256'])
                or context_request.get('foregroundDiagnostic', False) and any(context_request.get(f, False) for f in ('ownedPopup','reopened','preliminary'))):
            fail('INVALID_CONTEXT_REQUEST')
        command.extend(('--session', str(context_request['session']), '--policy', str(context_request['policy']),
                        '--policy-sha256', context_request['policySha256'], '--approved-static-names'))
        if context_request.get('foregroundDiagnostic', False):
            command.append('--foreground-check')
        if context_request.get('preliminary', False):
            command.append('--preliminary')
        if context_request['ownedPopup']:
            command.append('--owned-popup')
        if context_request['reopened']:
            command.append('--confirm-reopened')
    env = os.environ.copy()
    env.update(ANONYMIZED_TELEMETRY='false', DO_NOT_TRACK='1', OTEL_SDK_DISABLED='true')
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONHOME', None)
    if environment is not None:
        environment.check(force=True)
    process = popen(command, cwd=Path(__file__).resolve().parents[1], env=env,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        raw, diagnostic = process.communicate(timeout=timeout)
        if environment is not None:
            environment.check(force=True)
        if process.returncode != 0:
            raise parse_worker_diagnostic(diagnostic)
        if len(raw) > MAX_TOTAL:
            fail('CAPTURE_BYTE_LIMIT')
        if environment_only:
            from .diagnostics import validate_environment_report
            return validate_environment_report(loads(raw))
        if context_request is not None and context_request.get('foregroundDiagnostic', False):
            from .foreground import validate_result
            return validate_result(loads(raw))
        if context_request is not None:
            from .semantics import validate_visit
            return validate_visit(loads(raw))
        return validate_capture(loads(raw))
    except BaseException as error:
        stop_owned(process)
        if environment is not None and not isinstance(error, KeyboardInterrupt):
            environment.check(force=True)
        raise
    finally:
        if process.poll() is None:
            stop_owned(process)
        process.wait(timeout=2)
