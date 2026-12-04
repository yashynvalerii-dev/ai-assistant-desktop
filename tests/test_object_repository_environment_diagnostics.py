"""Mock all native APIs and process launch. No real Windows API/GUI is called."""
import contextlib
import ctypes as c
from ctypes import wintypes as w
import io
import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from unittest.mock import Mock,patch

from object_repository.environment import NativeEnvironment,EnvironmentGuard
from object_repository import diagnostics as d,environment_check,supervisor,worker


def native_fixture():
    n=NativeEnvironment.__new__(NativeEnvironment);n.c,n.w=c,w
    n.state=c.c_int(0)
    def query(server,sid,info,ptr,size):
        ptr._obj.value=c.addressof(n.state);size._obj.value=c.sizeof(n.state);return True
    def info(handle,kind,value,size,needed):
        value._obj.value=1;needed._obj.value=size;return True
    n.query=Mock(side_effect=query);n.free=Mock()
    n.thread=Mock(return_value=4);n.desktop=Mock(return_value=8);n.info=Mock(side_effect=info)
    n.unbiased=Mock(side_effect=lambda p:setattr(p._obj,'value',100) or True)
    n.biased=Mock(side_effect=lambda p:setattr(p._obj,'value',100))
    return n


def assert_pause(test,backend,subreason):
    g=EnvironmentGuard(backend)
    for _ in range(2):
        with test.assertRaises(d.EnvironmentPause) as caught:g.check(force=True)
        test.assertEqual(str(caught.exception),'PAUSE_ENVIRONMENT_UNKNOWN')
        test.assertEqual(caught.exception.environment_subreason,subreason)
        test.assertEqual(d.environment_report(caught.exception)['environmentSubreason'],subreason)
    return g


class EnvironmentDiagnosticTests(unittest.TestCase):
    def test_api_resolution_failure_is_closed_and_sticky_without_native_call(self):
        for failure in (OSError('private DLL path'),AttributeError('private symbol')):
            with patch('ctypes.WinDLL',side_effect=failure) as load:
                g=EnvironmentGuard()
                for _ in range(2):
                    with self.assertRaises(d.EnvironmentPause) as error:g.check(force=True)
                    self.assertEqual(error.exception.environment_subreason,'API_RESOLUTION')
                self.assertEqual(load.call_count,1)

    def test_abi_declarations_match_documented_pointer_and_scalar_types_mock_only(self):
        dlls=[SimpleNamespace() for _ in range(3)]
        user,kernel,wts=dlls
        for obj,functions in ((user,('GetThreadDesktop','GetUserObjectInformationW')),(kernel,('GetCurrentThreadId','QueryInterruptTime','QueryUnbiasedInterruptTime')),(wts,('WTSQuerySessionInformationW','WTSFreeMemory'))):
            for name in functions:setattr(obj,name,Mock())
        with patch('ctypes.WinDLL',side_effect=dlls) as load:n=NativeEnvironment()
        self.assertEqual([x.args[0] for x in load.call_args_list],['user32','kernel32','wtsapi32'])
        self.assertEqual(n.query.argtypes,[w.HANDLE,w.DWORD,c.c_int,c.POINTER(c.c_void_p),c.POINTER(w.DWORD)])
        self.assertEqual(n.info.argtypes,[w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)])
        self.assertIs(n.query.restype,w.BOOL);self.assertIs(n.desktop.restype,w.HANDLE)
        self.assertIsNone(n.biased.restype);self.assertIs(n.unbiased.restype,w.BOOL)
        self.assertEqual(c.sizeof(c.c_int),4);self.assertEqual(c.sizeof(w.BOOL),4)
        self.assertEqual(c.sizeof(w.DWORD),4);self.assertEqual(c.sizeof(c.c_ulonglong),8)
        for obj in dlls:
            for fn in vars(obj).values():fn.assert_not_called()

    def test_wts_query_failure_and_exception(self):
        for response in (False,OSError('private')):
            n=native_fixture();n.query.side_effect=response if isinstance(response,Exception) else None;n.query.return_value=response
            assert_pause(self,n,'WTS_QUERY');n.desktop.assert_not_called();n.free.assert_not_called()

    def test_wts_shape_null_short_oversize_or_invalid_enum(self):
        for case in ('null','short','long','enum'):
            n=native_fixture()
            if case=='enum':n.state.value=10
            else:
                def query(server,sid,kind,ptr,size):
                    ptr._obj.value=0 if case=='null' else c.addressof(n.state)
                    size._obj.value=2 if case=='short' else 8 if case=='long' else 4
                    return True
                n.query.side_effect=query
            assert_pause(self,n,'WTS_SHAPE');n.desktop.assert_not_called()
            self.assertEqual(n.free.call_count,0 if case=='null' else 1)

    def test_wts_cleanup_failure_is_safe(self):
        n=native_fixture();n.free.side_effect=OSError('private handle')
        assert_pause(self,n,'WTS_RELEASE')
        n=native_fixture();n.free.side_effect=OSError('private')
        def short(server,sid,kind,ptr,size):
            ptr._obj.value=c.addressof(n.state);size._obj.value=2;return True
        n.query.side_effect=short
        assert_pause(self,n,'WTS_SHAPE') # Cleanup must not mask first safe failure.

    def test_desktop_handle_fault_sites(self):
        for field,response in (('thread',0),('desktop',None),('desktop',OSError('private'))):
            n=native_fixture();fn=getattr(n,field)
            if isinstance(response,Exception):fn.side_effect=response
            else:fn.return_value=response
            assert_pause(self,n,'DESKTOP_HANDLE');n.info.assert_not_called()

    def test_uoi_io_failure_and_shape_are_distinct(self):
        for case in ('failure','exception','shape'):
            n=native_fixture()
            if case=='failure':n.info.side_effect=None;n.info.return_value=False
            if case=='exception':n.info.side_effect=OSError('private desktop')
            if case=='shape':n.info.side_effect=lambda *args:True
            assert_pause(self,n,'DESKTOP_IO_SHAPE' if case=='shape' else 'DESKTOP_IO_QUERY')
            n.unbiased.assert_not_called()

    def test_clock_query_failure_first_second_and_void_exception(self):
        for case in ('first','second','biased'):
            n=native_fixture()
            if case=='first':n.unbiased.side_effect=None;n.unbiased.return_value=False
            if case=='second':
                calls=iter((True,False))
                def query_clock(ptr):
                    ptr._obj.value=100
                    return next(calls)
                n.unbiased.side_effect=query_clock
            if case=='biased':n.biased.side_effect=OSError('private')
            assert_pause(self,n,'CLOCK_QUERY')
            if case=='second':self.assertEqual(n.unbiased.call_count,2)
        # QueryInterruptTime is VOID; None return is success, not a BOOL failure.
        EnvironmentGuard(native_fixture()).check(force=True)

    def test_sample_shape_uncertainty_and_unknown_provider(self):
        for case in ('shape','window','unknown'):
            backend=Mock()
            if case=='shape':backend.sample.return_value={'private':'not preserved'}
            if case=='window':backend.sample.return_value=dict(active=True,inputDesktop=True,unbiasedBefore=0,biased=0,unbiasedAfter=2_500_001)
            if case=='unknown':backend.sample.side_effect=ValueError('PRIVATE_UPPERCASE')
            assert_pause(self,backend,{'shape':'SAMPLE_SHAPE','window':'CLOCK_SAMPLE_WINDOW','unknown':'UNKNOWN'}[case])

    def test_monotonic_clock_failure_is_also_closed_and_sticky(self):
        for clock,expected in ((Mock(side_effect=OSError('private')),'CLOCK_QUERY'),(lambda:float('nan'),'SAMPLE_SHAPE')):
            guard=EnvironmentGuard(Mock(),clock=clock)
            for _ in range(2):
                with self.assertRaises(d.EnvironmentPause) as error:guard.check(force=True)
                self.assertEqual(error.exception.environment_subreason,expected)

    def test_non_active_and_non_input_remain_original_pause_codes(self):
        for code in ('PAUSE_SESSION_NOT_ACTIVE','PAUSE_LOCKED_OR_SECURE_DESKTOP'):
            backend=Mock();backend.sample.side_effect=ValueError(code)
            with self.assertRaisesRegex(ValueError,code):EnvironmentGuard(backend).check()
            self.assertIsNone(d.environment_report(ValueError(code))['environmentSubreason'])

    def test_all_subreasons_survive_worker_supervisor_formatter_and_stay_closed(self):
        for sub in d.ENVIRONMENT_SUBREASONS:
            original=d.EnvironmentPause(sub)
            parsed=d.parse_worker_diagnostic(d.worker_diagnostic(original,'binding',0).encode())
            self.assertEqual((parsed.reason,parsed.stage,parsed.completed,parsed.environment_subreason),('PAUSE_ENVIRONMENT_UNKNOWN','binding',0,sub))
            report=json.loads(d.format_error(parsed))
            self.assertEqual(report['code'],'PAUSE_ENVIRONMENT_UNKNOWN');self.assertEqual(report['environmentSubreason'],sub)
            self.assertEqual(report['completed'],0)
        for bad in (object(),'PRIVATE',123,'DESKTOP_IO_QUERY\nprivate'):
            error=d.EnvironmentPause(bad)
            self.assertEqual(d.environment_report(error)['environmentSubreason'],'UNKNOWN')
        for wire in (b'CAPTURE_FAILED:PAUSE_ENVIRONMENT_UNKNOWN:binding:0:PRIVATE\n',b'CAPTURE_FAILED:SCAN_DEADLINE:binding:0:API_RESOLUTION\n',b'CAPTURE_FAILED:PAUSE_ENVIRONMENT_UNKNOWN:binding:0:API_RESOLUTION\nprivate'):
            self.assertEqual(d.parse_worker_diagnostic(wire).reason,'UNKNOWN_ERROR')

    def test_reports_never_publish_raw_class_exception_or_unexpected_fields(self):
        class PRIVATE_CLASS(Exception):
            def __str__(self):raise AssertionError('Do not stringify')
        for error in (PRIVATE_CLASS('private'),OSError('private path'),ValueError('PRIVATE')):
            report=d.environment_report(error);d.validate_environment_report(report)
            self.assertNotIn('private',json.dumps(report).lower())
        for value in (dict(d.environment_report(),handle=123),dict(d.environment_report(),code='PRIVATE'),dict(d.environment_report(),environmentSubreason='PRIVATE')):
            with self.assertRaises(ValueError):d.validate_environment_report(value)
        error=d.EnvironmentPause('API_RESOLUTION');error.environment_subreason='private'
        self.assertNotIn('private',d.format_error(error))

    def test_environment_only_worker_checks_once_and_never_calls_binding_or_capture(self):
        for failure in (None,d.EnvironmentPause('DESKTOP_IO_QUERY')):
            output,err=io.BytesIO(),io.StringIO()
            with patch.object(worker.sys,'version_info',(3,14,10)),patch('object_repository.environment.EnvironmentGuard') as guard,patch('object_repository.windows.capture') as capture,patch.object(worker.sys,'stdout',SimpleNamespace(buffer=output)),contextlib.redirect_stderr(err):
                guard.return_value.check.side_effect=failure
                result=worker.main(['--approved-readonly','--environment-check'])
            self.assertEqual(result,0 if failure is None else 2)
            guard.return_value.check.assert_called_once_with(force=True);capture.assert_not_called()
            if failure:self.assertIn(':DESKTOP_IO_QUERY',err.getvalue())
            else:self.assertEqual(json.loads(output.getvalue())['code'],'READY')

    def test_one_shot_supervisor_reuses_timeout_and_cleanup_without_app_args(self):
        for failure in (None,subprocess.TimeoutExpired('private',12),KeyboardInterrupt()):
            process=Mock();process.communicate.return_value=(dump_ready(),b'');process.poll.return_value=process.returncode=0
            process.communicate.side_effect=failure;popen=Mock(return_value=process)
            with patch.object(supervisor.sys,'version_info',(3,14,10)),patch.object(supervisor,'stop_owned') as stop:
                if failure:
                    with self.assertRaises(type(failure)):supervisor.run_capture(None,'main',environment_only=True,popen=popen)
                    stop.assert_called_once_with(process)
                else:self.assertEqual(supervisor.run_capture(None,'main',environment_only=True,popen=popen)['code'],'READY')
            self.assertEqual(process.communicate.call_args.kwargs['timeout'],12)
            args=popen.call_args.args[0];self.assertIn('--environment-check',args);self.assertNotIn('--expected-exe',args)
            process.wait.assert_called_once()

    def test_probe_cli_single_call_structured_report_and_no_retry(self):
        for failure in (None,d.CaptureFailure('PAUSE_ENVIRONMENT_UNKNOWN','binding',0,'WTS_SHAPE'),KeyboardInterrupt()):
            with tempfile.TemporaryDirectory() as tmp:
                out=Path(tmp)/'report.json'
                with patch.object(environment_check.sys,'version_info',(3,14,10)),patch('object_repository.supervisor.run_capture',return_value=d.environment_report(),side_effect=failure) as run,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                    code=environment_check.main(['--approved-native-check','--out',str(out)])
                    run.assert_called_once_with(None,'main',environment_only=True)
                report=json.loads(out.read_text());d.validate_environment_report(report)
                self.assertEqual(code,0 if failure is None else 130 if isinstance(failure,KeyboardInterrupt) else 2)

    def test_no_approval_no_probe_or_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'report.json'
            with patch('object_repository.supervisor.run_capture') as run,patch.object(environment_check.sys,'version_info',(3,14,10)),contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):environment_check.main(['--out',str(out)])
                out.write_text('preserve')
                with self.assertRaises(SystemExit):environment_check.main(['--approved-native-check','--out',str(out)])
                run.assert_not_called();self.assertEqual(out.read_text(),'preserve')


def dump_ready():
    from object_repository.data import dump
    return dump(d.environment_report())
