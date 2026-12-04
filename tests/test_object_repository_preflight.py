"""Synthetic only. No NativeEnvironment constructor, DLL, UIA or GUI calls."""
import ast
import contextlib
import copy
import ctypes
from ctypes import wintypes
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock,patch

from object_repository.environment import EnvironmentGuard,NativeEnvironment
from object_repository.foreground import classify,validate_result
from object_repository import supervisor,context_cli
from object_repository.diagnostics import format_error,worker_diagnostic
from test_object_repository_views import session
from object_repository.data import dump


def sample(t=10_000_000, bias=0, **changes):
    return dict(active=True,inputDesktop=True,unbiasedBefore=t,biased=t+bias,unbiasedAfter=t+10,**changes)


class EnvironmentTests(unittest.TestCase):
    def test_ready_current_session_and_cached_reads_only(self):
        backend=Mock();backend.sample.side_effect=[sample(),sample(t=20_000_000)]
        guard=EnvironmentGuard(backend,clock=lambda:1.)
        guard.check();guard.check()
        backend.sample.assert_called_once()
        guard.check(force=True)
        self.assertEqual(backend.sample.call_count,2)

    def test_inactive_and_locked_secure_desktop_are_sticky_pauses(self):
        for field,code in (('active','PAUSE_SESSION_NOT_ACTIVE'),('inputDesktop','PAUSE_LOCKED_OR_SECURE_DESKTOP')):
            value=sample();value[field]=False
            backend=Mock();backend.sample.side_effect=[value,sample()]
            guard=EnvironmentGuard(backend)
            for i in range(2):
                with self.assertRaisesRegex(ValueError,code):guard.check(force=True)
            backend.sample.assert_called_once()
            self.assertIn(code,worker_diagnostic(ValueError(code),'binding',0))

    def test_resume_uses_sleep_bias_not_wall_clock_or_schedule_delay(self):
        for bias,expected in ((0,None),(30_000_000,'PAUSE_RESUME_DETECTED')):
            backend=Mock();backend.sample.side_effect=[sample(),sample(t=200_000_000,bias=bias)]
            guard=EnvironmentGuard(backend)
            guard.check(force=True)
            if expected:
                with self.assertRaisesRegex(ValueError,expected):guard.check(force=True)
            else:guard.check(force=True)

    def test_bad_samples_clock_reset_and_provider_errors_fail_closed(self):
        variants=[{},dict(sample(),inputDesktop=None),dict(sample(),active=1),
                  dict(sample(),biased=True),dict(sample(),unbiasedAfter=0),
                  dict(sample(),unbiasedAfter=99_000_000)]
        for value in variants:
            guard=EnvironmentGuard(Mock(sample=Mock(return_value=value)))
            with self.assertRaisesRegex(ValueError,'PAUSE_ENVIRONMENT_UNKNOWN'):guard.check()
        backend=Mock();backend.sample.side_effect=[sample(t=200_000_000),sample()]
        guard=EnvironmentGuard(backend);guard.check(force=True)
        with self.assertRaisesRegex(ValueError,'PAUSE_CLOCK_DISCONTINUITY'):guard.check(force=True)
        backend=Mock();backend.sample.side_effect=OSError('private')
        with self.assertRaisesRegex(ValueError,'PAUSE_ENVIRONMENT_UNKNOWN'):EnvironmentGuard(backend).check()

    def test_resume_after_worker_discarded_cleanup_and_no_app_error(self):
        process=Mock();process.communicate.return_value=(b'ignored',b'');process.returncode=process.poll.return_value=0
        environment=Mock();environment.check.side_effect=[None,ValueError('PAUSE_RESUME_DETECTED'),ValueError('PAUSE_RESUME_DETECTED')]
        with patch.object(supervisor.sys,'version_info',(3,14,10)),patch.object(supervisor,'stop_owned') as stop:
            with self.assertRaisesRegex(ValueError,'PAUSE_RESUME_DETECTED'):
                supervisor.run_capture(Path('synthetic.exe'),'main',popen=Mock(return_value=process),environment=environment)
        stop.assert_called_once_with(process);process.wait.assert_called_once()

    def test_sleep_during_worker_timeout_classified_as_pause_but_stop_unchanged(self):
        for error in (subprocess.TimeoutExpired('private',12),KeyboardInterrupt()):
            process=Mock();process.communicate.side_effect=error;process.poll.return_value=0
            environment=Mock();environment.check.side_effect=[None,ValueError('PAUSE_RESUME_DETECTED')]
            with patch.object(supervisor.sys,'version_info',(3,14,10)),patch.object(supervisor,'stop_owned'):
                if isinstance(error,KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):supervisor.run_capture(Path('synthetic.exe'),'main',popen=Mock(return_value=process),environment=environment)
                    self.assertEqual(environment.check.call_count,1)
                else:
                    with self.assertRaisesRegex(ValueError,'PAUSE_RESUME_DETECTED'):supervisor.run_capture(Path('synthetic.exe'),'main',popen=Mock(return_value=process),environment=environment)

    def test_native_sampling_mock_only_queries_scalar_current_session_and_uoi_io(self):
        native=NativeEnvironment.__new__(NativeEnvironment);native.c,native.w=ctypes,wintypes
        state=ctypes.c_int(0)
        def query(server,sid,info,ptr,size):
            self.assertIsNone(server);self.assertEqual((sid,info),(0xFFFFFFFF,8))
            ptr._obj.value=ctypes.addressof(state);size._obj.value=ctypes.sizeof(state);return True
        native.query=Mock(side_effect=query);native.free=Mock()
        native.thread=Mock(return_value=7);native.desktop=Mock(return_value=12)
        def info(handle,kind,value,size,needed):
            self.assertEqual((handle,kind),(12,6));value._obj.value=1;needed._obj.value=size;return True
        native.info=Mock(side_effect=info)
        native.unbiased=Mock(side_effect=lambda p:setattr(p._obj,'value',100) or True)
        native.biased=Mock(side_effect=lambda p:setattr(p._obj,'value',100))
        value=native.sample();self.assertTrue(value['active'] and value['inputDesktop']);native.free.assert_called_once()
        native.info.return_value=False;native.info.side_effect=None
        with self.assertRaisesRegex(ValueError,'PAUSE_ENVIRONMENT_UNKNOWN'):native.sample()
        self.assertEqual(native.free.call_count,2)


class ForegroundTests(unittest.TestCase):
    def setup_probe(self,fg=1):
        gui=Mock();gui.GetForegroundWindow.return_value=fg;gui.IsWindow.return_value=True
        gui.GetAncestor.side_effect=lambda h,k:h;gui.IsWindowVisible.return_value=True;gui.IsIconic.return_value=False
        gui.GetWindow.side_effect=lambda h,k:1
        process=Mock();process.GetWindowThreadProcessId.return_value=(4,7)
        return gui,process,session(),Mock(),Mock()

    def test_main_and_owned_popup_are_safe_enums_not_capture_permissions(self):
        for fg,kind in ((1,'MAIN'),(2,'OWNED_POPUP')):
            args=self.setup_probe(fg);value=classify(*args)
            self.assertEqual(value['foregroundKind'],kind);self.assertFalse(value['captureAuthorized'])
            args[0].GetClassName.assert_not_called();args[0].GetWindowText.assert_not_called()
            if fg==2:self.assertTrue(all(call.args[1]==4 for call in args[0].GetWindow.call_args_list))

    def test_foreign_window_queries_only_pid_and_never_its_class_or_process(self):
        args=self.setup_probe(20);args[1].GetWindowThreadProcessId.return_value=(1,99)
        value=classify(*args);self.assertEqual(value['foregroundKind'],'FOREIGN')
        for name in ('GetClassName','GetWindow','GetWindowText','EnumWindows'):
            getattr(args[0],name).assert_not_called()
        self.assertEqual(args[1].method_calls[0][0],'GetWindowThreadProcessId')

    def test_unknown_zero_or_unproven_cyclic_foreign_or_deep_owner_chain(self):
        for case in ('zero','unowned','cycle','foreign_owner','deep','hidden','child'):
            args=self.setup_probe(2);gui,process=args[:2]
            if case=='zero':gui.GetForegroundWindow.return_value=0
            if case=='unowned':gui.GetWindow.side_effect=lambda h,k:0
            if case=='cycle':gui.GetWindow.side_effect=lambda h,k:2
            if case=='foreign_owner':
                gui.GetWindow.side_effect=lambda h,k:3
                process.GetWindowThreadProcessId.side_effect=lambda h:(4,99 if h==3 else 7)
            if case=='deep':gui.GetWindow.side_effect=lambda h,k:h+1
            if case=='hidden':gui.IsWindowVisible.return_value=False
            if case=='child':gui.GetAncestor.side_effect=lambda h,k:1
            value=classify(*args)
            self.assertEqual(value['foregroundKind'],'UNKNOWN',case)
            self.assertLessEqual(gui.GetWindow.call_count,16)

    def test_changed_focus_or_owner_chain_not_accepted(self):
        for case in ('focus','owner'):
            args=self.setup_probe(2);gui=args[0]
            if case=='focus':gui.GetForegroundWindow.side_effect=[2,1,1]
            else:gui.GetWindow.side_effect=[1,0]
            self.assertEqual(classify(*args)['foregroundKind'],'CHANGED')

    def test_stale_identity_pause_and_deadline_propagate(self):
        for code in ('MAIN_SESSION_IDENTITY_CHANGED','APPLICATION_VERSION_CHANGED','PAUSE_LOCKED_OR_SECURE_DESKTOP'):
            args=self.setup_probe();args[3].side_effect=ValueError(code)
            with self.assertRaisesRegex(ValueError,code):classify(*args)
        args=self.setup_probe(2)
        self.assertEqual(classify(*args,clock=Mock(side_effect=[0,3,3,3]))['foregroundKind'],'CHANGED')

    def test_supervisor_foreground_mode_uses_existing_worker_cleanup_no_uia_result(self):
        request=dict(session=Path('session'),policy=Path('policy'),policySha256='a'*64,ownedPopup=False,reopened=False,foregroundDiagnostic=True)
        result=dict(schemaVersion='foreground-diagnostic-1',foregroundKind='OWNED_POPUP',captureAuthorized=False)
        process=Mock();process.communicate.return_value=(dump(result),b'');process.returncode=process.poll.return_value=0
        popen=Mock(return_value=process)
        with patch.object(supervisor.sys,'version_info',(3,14,10)):
            self.assertEqual(supervisor.run_capture(Path('synthetic.exe'),'main',popen=popen,context_request=request),result)
        self.assertIn('--foreground-check',popen.call_args.args[0]);process.wait.assert_called_once()
        request['ownedPopup']=True
        with patch.object(supervisor.sys,'version_info',(3,14,10)),self.assertRaises(ValueError):
            supervisor.run_capture(Path('synthetic.exe'),'main',popen=popen,context_request=request)
        for bad in (dict(result,captureAuthorized=True),dict(result,title='private'),dict(result,foregroundKind='PRIVATE')):
            with self.assertRaises(ValueError):validate_result(bad)

    def test_cli_pause_before_delay_has_no_worker_or_output_or_consumed_visit(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'never.json'
            with patch('object_repository.environment.EnvironmentGuard') as guard,patch('object_repository.supervisor.run_capture') as run,patch.object(context_cli,'read_json',return_value=session()),patch('object_repository.contexts.validate_session',side_effect=lambda x:x),patch.object(context_cli,'validate_policy',return_value={'contexts':{'main':{'kind':'main'}}}),contextlib.redirect_stderr(io.StringIO()),patch.object(context_cli.sys,'version_info',(3,14,10)):
                guard.return_value.check.side_effect=ValueError('PAUSE_SESSION_NOT_ACTIVE')
                self.assertEqual(context_cli.main(['foreground-check','--session','fake','--policy','fake','--out',str(out),'--approved-readonly','--confirm-empty-document']),2)
                run.assert_not_called();self.assertFalse(out.exists())

    def test_native_only_worker_operation_never_calls_capture_visit(self):
        import json
        from types import SimpleNamespace
        from object_repository import context_worker
        from test_object_repository_views import plan
        from object_repository.semantics import policy_hash
        p=plan(False);out=io.BytesIO()
        report=dict(schemaVersion='foreground-diagnostic-1',foregroundKind='MAIN',captureAuthorized=False)
        with patch.object(context_worker.sys,'version_info',(3,14,10)),patch.object(context_worker,'read_json',side_effect=[p,session()]),patch('object_repository.foreground.inspect_foreground',return_value=report) as inspect,patch('object_repository.contexts.capture_visit') as capture,patch.object(context_worker.sys,'stdout',SimpleNamespace(buffer=out)):
            self.assertEqual(context_worker.main(['--approved-readonly','--approved-static-names','--confirm-empty-document','--foreground-check','--expected-exe','synthetic.exe','--context','main','--session','fake','--policy','fake','--policy-sha256',policy_hash(p)]),0)
        capture.assert_not_called();inspect.assert_called_once()
        self.assertEqual(json.loads(out.getvalue()),report)

    def test_real_candidate_remains_blocked_by_current_schema(self):
        import json
        from object_repository.structural_locator import validate_locator
        root=Path(__file__).resolve().parents[1]
        draft=json.loads((root/'examples/paint_view_structural_candidate.BLOCKED.json').read_text())
        self.assertFalse(draft['executable']);self.assertFalse(draft['reopenedEvidence'])
        with self.assertRaisesRegex(ValueError,'INVALID_STRUCTURAL_FEATURES'):validate_locator(draft['candidate'])

    def test_no_title_content_hooks_actions_or_session_enumeration(self):
        root=Path(__file__).resolve().parents[1]/'object_repository'
        forbidden={'GetWindowText','EnumWindows','EnumThreadWindows','WTSEnumerateSessions','GetAllPropertyValues','SwitchDesktop','SetForegroundWindow','SendInput','SetWindowsHookEx','GetClipboardData'}
        for name in ('environment.py','foreground.py'):
            tree=ast.parse((root/name).read_text())
            self.assertFalse({n.attr for n in ast.walk(tree) if isinstance(n,ast.Attribute)}&forbidden)
