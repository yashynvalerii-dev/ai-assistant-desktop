"""Own-worker timeout/interrupt cleanup. Never touches the target application's process."""
import os
import re
from pathlib import Path
import subprocess
import sys

from .data import MAX_TOTAL, fail, loads
from .export import validate_capture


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


def run_capture(expected_exe, context, hwnd=None, timeout=12, popen=subprocess.Popen, context_request=None, metadata_only=False, result_request=None):
    if sys.version_info[:3] != (3, 14, 10):
        fail('EXISTING_PYTHON_31410_REQUIRED')
    module = 'object_repository.context_worker' if context_request is not None else 'object_repository.worker'
    command = [sys.executable, '-E', '-s', '-B', '-m', module,
               '--approved-readonly', '--confirm-empty-document', '--expected-exe', str(expected_exe),
               '--context', context]
    if metadata_only:
        if context_request is not None or hwnd is not None:
            fail('METADATA_FAILED')
        command = [sys.executable, '-E', '-s', '-B', '-m', 'object_repository.worker',
                   '--metadata-only', '--approved-native-metadata']
    if result_request is not None:
        if metadata_only or context_request is not None or hwnd is not None or set(result_request)!={'source','session'}:
            fail('RESULT_READ_NOT_AUTHORIZED')
        command=[sys.executable,'-E','-s','-B','-m','calculator_tutor.worker','--approved-result-probe',
                 '--real-source',str(result_request['source']),'--runtime-session',str(result_request['session'])]
    if hwnd is not None:
        command.extend(('--hwnd', str(hwnd)))
    if context_request is not None:
        if (set(context_request) != {'session', 'policy', 'policySha256', 'ownedPopup', 'reopened'}
                or any(type(context_request[f]) is not bool for f in ('ownedPopup', 'reopened'))
                or type(context_request['policySha256']) is not str
                or not re.fullmatch(r'[a-f0-9]{64}', context_request['policySha256'])):
            fail('INVALID_CONTEXT_REQUEST')
        command.extend(('--session', str(context_request['session']), '--policy', str(context_request['policy']),
                        '--policy-sha256', context_request['policySha256'], '--approved-static-names'))
        if context_request['ownedPopup']:
            command.append('--owned-popup')
        if context_request['reopened']:
            command.append('--confirm-reopened')
    env = os.environ.copy()
    env.update(ANONYMIZED_TELEMETRY='false', DO_NOT_TRACK='1', OTEL_SDK_DISABLED='true')
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONHOME', None)
    process = popen(command, cwd=Path(__file__).resolve().parents[1], env=env,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        raw, diagnostic = process.communicate(timeout=timeout)
        if result_request is not None:
            if process.returncode!=0:
                from calculator_tutor.real_passport import PROBE_ERRORS
                code=diagnostic.decode('ascii',errors='ignore').strip()
                fail(code if code in PROBE_ERRORS else 'RESULT_READ_FAILED')
            if len(raw)>8192:fail('RESULT_READ_FAILED')
            value=loads(raw)
            if (type(value) is not dict or set(value)!={'code','verificationStatus','reason','nameReadCount','liveExecutionAuthorized','privateName'}
                    or value['code']!='RESULT_PROPERTY_OBSERVED' or value['verificationStatus']!='UNKNOWN'
                    or value['reason']!='DISPLAY_SEMANTICS_AND_LOCALE_NOT_REVIEWED'
                    or type(value['nameReadCount']) is not int or value['nameReadCount']!=1
                    or value['liveExecutionAuthorized'] is not False
                    or value['privateName'] is not None and (type(value['privateName']) is not str or len(value['privateName'])>160)):
                fail('RESULT_READ_FAILED')
            return value
        if metadata_only:
            if process.returncode != 0:
                from calculator_tutor.windows import METADATA_CODES
                code=diagnostic.decode('ascii',errors='ignore').strip()
                fail(code if code in METADATA_CODES else 'METADATA_FAILED')
            if len(raw)>8192: fail('METADATA_LIMIT')
            from calculator_tutor.windows import validate_calculator_metadata
            return validate_calculator_metadata(loads(raw))
        if process.returncode != 0:
            match = re.fullmatch(rb'CAPTURE_FAILED:([A-Z_]{1,64}):([a-z_0-9]{1,24}):([0-2])\r?\n', diagnostic[:256])
            if match:
                fail('CAPTURE_FAILED_' + '_'.join(s.decode('ascii').upper() for s in match.groups()))
            fail('CAPTURE_FAILED')
        if len(raw) > MAX_TOTAL:
            fail('CAPTURE_BYTE_LIMIT')
        if context_request is not None:
            from .semantics import validate_visit
            return validate_visit(loads(raw))
        return validate_capture(loads(raw))
    except BaseException:
        stop_owned(process)
        raise
    finally:
        if process.poll() is None:
            stop_owned(process)
        process.wait(timeout=2)
