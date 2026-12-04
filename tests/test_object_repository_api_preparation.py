"""Mock every DLL/export/signature and worker; no actual Windows API calls."""
import contextlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock,patch

from object_repository.environment import NativeEnvironment,EnvironmentGuard
from object_repository import diagnostics as d,worker,supervisor,environment_check

FUNCTIONS=(
 ('kernel32','GetCurrentThreadId','GET_CURRENT_THREAD_ID'),
 ('user32','GetThreadDesktop','GET_THREAD_DESKTOP'),
 ('user32','GetUserObjectInformationW','GET_USER_OBJECT_INFORMATION_W'),
 ('wtsapi32','WTSQuerySessionInformationW','WTS_QUERY_SESSION_INFORMATION_W'),
 ('wtsapi32','WTSFreeMemory','WTS_FREE_MEMORY'),
 ('kernel32','QueryInterruptTime','QUERY_INTERRUPT_TIME'),
 ('kernel32','QueryUnbiasedInterruptTime','QUERY_UNBIASED_INTERRUPT_TIME'))


def dlls():
    modules={name:SimpleNamespace() for name in ('user32','kernel32','wtsapi32')}
    for module,name,_ in FUNCTIONS:setattr(modules[module],name,Mock())
    return modules


class ApiPreparationTests(unittest.TestCase):
    def test_missing_each_dll_is_precise_sticky_and_never_retried(self):
        for bad in ('user32','kernel32','wtsapi32'):
            for malformed in (False,True):
                modules=dlls()
                def load(name,**kwargs):
                    if name==bad:
                        if malformed:return None
                        raise OSError('private loader path')
                    return modules[name]
                with patch('ctypes.WinDLL',side_effect=load) as loader:
                    guard=EnvironmentGuard()
                    for i in range(2):
                        with self.assertRaises(d.EnvironmentPause) as error:guard.check(force=True)
                        self.assertEqual(error.exception.environment_api_step,'DLL_LOAD_'+bad.upper())
                        self.assertEqual(error.exception.environment_subreason,'API_RESOLUTION')
                    self.assertEqual(loader.call_count,('user32','kernel32','wtsapi32').index(bad)+1)

    def test_every_missing_or_noncallable_export_is_precise(self):
        for module,name,token in FUNCTIONS:
            for missing in (True,False):
                modules=dlls()
                if missing:delattr(modules[module],name)
                else:setattr(modules[module],name,object())
                with patch('ctypes.WinDLL',side_effect=lambda n,**kw:modules[n]):
                    with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
                self.assertEqual(error.exception.environment_api_step,'DLL_LOAD_REALTIME_APISET' if name=='QueryInterruptTime' else 'EXPORT_'+token)
                for obj in modules.values():
                    for fn in vars(obj).values():
                        if isinstance(fn,Mock):fn.assert_not_called()

    def test_argtypes_and_restype_failure_for_every_function(self):
        for module,name,token in FUNCTIONS:
            for field in ('argtypes','restype'):
                modules=dlls()
                class BadSignature:
                    def __call__(self,*args):raise AssertionError('No native calls')
                    def __setattr__(self,key,value):
                        if key==field:raise TypeError('private ctypes details')
                        object.__setattr__(self,key,value)
                setattr(modules[module],name,BadSignature())
                with patch('ctypes.WinDLL',side_effect=lambda n,**kw:modules[n]):
                    with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
                self.assertEqual(error.exception.environment_api_step,'SIGNATURE_'+token)

    def test_signature_silently_not_applied_is_rejected(self):
        modules=dlls()
        class IgnoredSignature:
            def __call__(self,*args):raise AssertionError('No native calls')
            @property
            def argtypes(self):return None
            @argtypes.setter
            def argtypes(self,value):pass
        setattr(modules['kernel32'],'QueryInterruptTime',IgnoredSignature())
        with patch('ctypes.WinDLL',side_effect=lambda n,**kw:modules[n]):
            with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
        self.assertEqual(error.exception.environment_api_step,'SIGNATURE_QUERY_INTERRUPT_TIME')

    def test_signature_type_factory_failure_does_not_escape_as_unknown(self):
        modules=dlls()
        with patch('ctypes.WinDLL',side_effect=lambda n,**kw:modules[n]),patch('ctypes.POINTER',side_effect=TypeError('private')):
            with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
        self.assertEqual(error.exception.environment_api_step,'SIGNATURE_GET_USER_OBJECT_INFORMATION_W')

    def test_ctypes_import_failure_has_own_closed_step(self):
        import builtins
        original=builtins.__import__
        def importing(name,*args,**kwargs):
            if name=='ctypes':raise ImportError('private package path')
            return original(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=importing),patch('ctypes.WinDLL') as load:
            with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
        self.assertEqual(error.exception.environment_api_step,'CTYPES_IMPORT');load.assert_not_called()

    def test_success_prepares_exactly_three_dlls_and_no_function_is_called(self):
        modules=dlls()
        with patch('ctypes.WinDLL',side_effect=lambda n,**kw:modules[n]) as load:NativeEnvironment()
        self.assertEqual([x.args[0] for x in load.call_args_list],['user32','kernel32','wtsapi32'])
        for obj in modules.values():
            for fn in vars(obj).values():fn.assert_not_called();self.assertIn('argtypes',vars(fn));self.assertIn('restype',vars(fn))

    def test_all_steps_roundtrip_closed_ipc_and_safe_json_including_digits(self):
        for step in d.ENVIRONMENT_API_STEPS:
            error=d.EnvironmentPause('API_RESOLUTION',step)
            wire=d.worker_diagnostic(error,'binding',0).encode()
            self.assertLessEqual(len(wire),256)
            parsed=d.parse_worker_diagnostic(wire)
            self.assertEqual(parsed.environment_api_step,step)
            report=json.loads(d.format_error(parsed));d.validate_environment_report({k:v for k,v in report.items() if k not in ('stage','completed')})
            self.assertEqual(report['code'],'PAUSE_ENVIRONMENT_UNKNOWN')
            self.assertEqual(report['environmentApiStep'],step)
        old=d.parse_worker_diagnostic(b'CAPTURE_FAILED:PAUSE_ENVIRONMENT_UNKNOWN:binding:0:API_RESOLUTION\n')
        self.assertNotIn('environmentApiStep',d.environment_report(old))

    def test_invalid_steps_scopes_and_extra_fields_never_publish_raw(self):
        for bad in ('PRIVATE_PATH',123,object(),'DLL_LOAD_USER32\nprivate'):
            report=d.environment_report(d.EnvironmentPause('API_RESOLUTION',bad))
            self.assertEqual(report['environmentApiStep'],'UNKNOWN')
            self.assertNotIn('private',json.dumps(report).lower())
        for report in (dict(d.environment_report(),environmentApiStep='DLL_LOAD_USER32'),
                       dict(d.environment_report(d.EnvironmentPause('API_RESOLUTION')),environmentApiStep='PRIVATE'),
                       dict(d.environment_report(),checkScope='PRIVATE'),dict(d.environment_report(),handle=1)):
            with self.assertRaises(ValueError):d.validate_environment_report(report)
        for raw in (b'CAPTURE_FAILED:PAUSE_ENVIRONMENT_UNKNOWN:binding:0:API_RESOLUTION:DLL_LOAD_EVIL\n',
                    b'CAPTURE_FAILED:PAUSE_ENVIRONMENT_UNKNOWN:binding:0:WTS_QUERY:DLL_LOAD_USER32\n',
                    b'CAPTURE_FAILED:PAUSE_ENVIRONMENT_UNKNOWN:binding:0:API_RESOLUTION:DLL_LOAD_USER32\nprivate'):
            self.assertEqual(d.parse_worker_diagnostic(raw).reason,'UNKNOWN_ERROR')

    def test_prepare_only_worker_never_samples_environment_or_reads_app(self):
        out=io.BytesIO()
        with patch.object(worker.sys,'version_info',(3,14,10)),patch('object_repository.environment.NativeEnvironment') as native,patch('object_repository.environment.EnvironmentGuard') as guard,patch('object_repository.windows.capture') as capture,patch.object(worker.sys,'stdout',SimpleNamespace(buffer=out)):
            native.return_value.interrupt_time_source='KERNEL32'
            self.assertEqual(worker.main(['--approved-readonly','--environment-check','--environment-prepare-only']),0)
        native.assert_called_once_with();native.return_value.sample.assert_not_called()
        guard.assert_not_called();capture.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())['code'],'READY')

    def test_prepare_mode_requires_environment_only_request_and_approval(self):
        with patch.object(worker.sys,'version_info',(3,14,10)),contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            worker.main(['--approved-readonly','--confirm-empty-document','--expected-exe','not-read','--environment-prepare-only'])
        with patch.object(supervisor.sys,'version_info',(3,14,10)),self.assertRaisesRegex(ValueError,'INVALID_ENVIRONMENT_REQUEST'):
            supervisor.run_capture(None,'main',environment_prepare_only=True)

    def test_supervisor_forwards_mode_and_preserves_timeout_cleanup_stop(self):
        import subprocess
        from object_repository.data import dump
        for error in (None,subprocess.TimeoutExpired('private',12),KeyboardInterrupt()):
            process=Mock();process.communicate.return_value=(dump(d.environment_report()),b'');process.communicate.side_effect=error
            process.poll.return_value=process.returncode=0;popen=Mock(return_value=process)
            with patch.object(supervisor.sys,'version_info',(3,14,10)),patch.object(supervisor,'stop_owned') as stop:
                if error:
                    with self.assertRaises(type(error)):supervisor.run_capture(None,'main',environment_only=True,environment_prepare_only=True,popen=popen)
                    stop.assert_called_once_with(process)
                else:supervisor.run_capture(None,'main',environment_only=True,environment_prepare_only=True,popen=popen)
            self.assertIn('--environment-prepare-only',popen.call_args.args[0]);self.assertEqual(process.communicate.call_args.kwargs['timeout'],12)
            process.wait.assert_called_once()

    def test_probe_cli_preserves_step_scope_single_attempt_and_no_followup(self):
        for failure in (None,d.CaptureFailure('PAUSE_ENVIRONMENT_UNKNOWN','binding',0,'API_RESOLUTION','EXPORT_QUERY_INTERRUPT_TIME')):
            with tempfile.TemporaryDirectory() as tmp:
                out=Path(tmp)/'new.json'
                with patch.object(environment_check.sys,'version_info',(3,14,10)),patch('object_repository.supervisor.run_capture',return_value=d.environment_report(),side_effect=failure) as run,contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(environment_check.main(['--approved-native-check','--prepare-only','--out',str(out)]),0 if failure is None else 2)
                run.assert_called_once_with(None,'main',environment_only=True,environment_prepare_only=True)
                report=json.loads(out.read_text());self.assertEqual(report['checkScope'],'API_PREPARATION');d.validate_environment_report(report)
                if failure:self.assertEqual(report['environmentApiStep'],'EXPORT_QUERY_INTERRUPT_TIME')
