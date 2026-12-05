"""Metadata boundary tests: injected fakes only, no Windows API/UIA/GUI."""
import ast
import contextlib
import ctypes
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from calculator_tutor.windows import (calculator_metadata, CalculatorMetadataNative,
                                      validate_calculator_metadata)
from object_repository import supervisor
from object_repository.__main__ import main
from object_repository.worker import main as worker_main


FULL='Microsoft.WindowsCalculator_1.2.3.4_x64__8wekyb3d8bbwe'
FAMILY='Microsoft.WindowsCalculator_8wekyb3d8bbwe'


class NativeFake:
    def __init__(self,hosted=True):
        self.windows_apps=Path('C:/Program Files/WindowsApps')
        self.frame_host='C:/Windows/System32/ApplicationFrameHost.exe'
        self.app=str(self.windows_apps/FULL/'CalculatorApp.exe')
        self.hosted=hosted
        self.fg=10
        self.extra=[]
    def foreground(self):return self.fg
    def window(self,h):return {'valid':True,'hwnd':h,'root':h,'owner':0,'pid':1,'class':'ApplicationFrameWindow'}
    def process(self,pid):return {'pid':pid,'created':100.,'exe':self.frame_host if self.hosted and pid==1 else self.app}
    def children(self,h,check):check();return [{'hwnd':11,'root':h,'pid':2}]+self.extra
    def package(self,pid):return FULL,FAMILY
    def file_version(self,exe):return '5.6.7.8'


class MetadataTests(unittest.TestCase):
    def test_direct_and_hosted_metadata_are_separate_from_capture_authorization(self):
        for hosted in (True,False):
            fake=NativeFake(hosted)
            value=validate_calculator_metadata(calculator_metadata(fake))
            self.assertEqual(value['topology'],'hosted' if hosted else 'direct')
            self.assertEqual(value['applicationFileVersion'],'5.6.7.8')
            self.assertEqual(value['packageVersion'],'1.2.3.4')
            self.assertEqual(value['applicationLocale'],'und')
            self.assertEqual(value['localeSource'],'unknown_without_UIA')
            self.assertIs(value['captureAuthorized'],False)
            self.assertEqual(value['private']['appPid'],2 if hosted else 1)

    def test_unproven_package_path_owner_and_ambiguous_children_stop(self):
        variants=[lambda f:setattr(f,'package',lambda p:(FULL,'wrong')),
            lambda f:setattr(f,'app','C:/untrusted/CalculatorApp.exe'),
            lambda f:setattr(f,'extra',[{'hwnd':12,'root':10,'pid':3}]),
            lambda f:setattr(f,'extra',[{'hwnd':12,'root':99,'pid':2}]),
            lambda f:setattr(f,'extra',[{'hwnd':12,'root':10,'pid':2}]*32),
            lambda f:setattr(f,'file_version',lambda p:'unknown'),
            lambda f:setattr(f,'window',lambda h:{'valid':True,'hwnd':h,'root':h,'owner':12,'pid':1,'class':'ApplicationFrameWindow'})]
        for change in variants:
            fake=NativeFake();change(fake)
            with self.subTest(change=change),self.assertRaises(ValueError):calculator_metadata(fake)

    def test_focus_identity_version_deadline_and_stop_fail_closed(self):
        fake=NativeFake();fake.foreground=Mock(side_effect=[10,10,99])
        with self.assertRaisesRegex(ValueError,'FOREGROUND'):calculator_metadata(fake)
        fake=NativeFake();fake.file_version=Mock(side_effect=['1.0.0.0','2.0.0.0'])
        with self.assertRaisesRegex(ValueError,'IDENTITY_CHANGED'):calculator_metadata(fake)
        fake=NativeFake(False);fake.process=lambda pid:{'pid':pid,'created':float('nan'),'exe':fake.app}
        with self.assertRaisesRegex(ValueError,'IDENTITY_CHANGED'):calculator_metadata(fake)
        with self.assertRaisesRegex(ValueError,'LIMIT'):calculator_metadata(NativeFake(),clock=Mock(side_effect=[0.,3.]))
        with self.assertRaisesRegex(ValueError,'STOPPED'):calculator_metadata(NativeFake(),stop=lambda:True)

    def test_native_version_query_and_package_buffer_handling_with_fake_exports(self):
        native=CalculatorMetadataNative.__new__(CalculatorMetadataNative)
        native.C=ctypes
        handle=Mock();handle.__int__=Mock(return_value=4)
        native.api=Mock();native.api.OpenProcess.return_value=handle
        native.api.GetFileVersionInfo.return_value={'FileVersionMS':(5<<16)|6,'FileVersionLS':(7<<16)|8}
        self.assertEqual(native.file_version('app.exe'),'5.6.7.8')
        native.api.GetFileVersionInfo.assert_called_once_with('app.exe','\\')
        def query(text):
            def fn(h,size,buffer):
                size._obj.value=len(text)+1
                if buffer is None:return 122
                buffer.value=text
                return 0
            return fn
        native.queries=[query(FULL),query(FAMILY)]
        self.assertEqual(native.package(7),(FULL,FAMILY))
        native.api.OpenProcess.assert_called_with(0x1000,False,7)
        handle.Close.assert_called_once()
        for code,length in ((15700,0),(122,300),(0,0)):
            def bad(h,size,buffer):size._obj.value=length;return code
            native.queries=[bad]
            with self.assertRaises(ValueError):native.package(7)
        self.assertEqual(handle.Close.call_count,4)

    def test_child_enumeration_is_never_desktop_and_is_bounded(self):
        native=CalculatorMetadataNative.__new__(CalculatorMetadataNative)
        native.gui=Mock();native.process_api=Mock()
        native.gui.GetAncestor.return_value=10
        native.process_api.GetWindowThreadProcessId.return_value=(1,2)
        def enum(root,callback,param):
            self.assertEqual(root,10)
            for h in range(1,40):
                if not callback(h,param):break
        native.gui.EnumChildWindows.side_effect=enum
        with self.assertRaisesRegex(ValueError,'LIMIT'):native.children(10,lambda:None)
        native.gui.EnumChildWindows.reset_mock()
        with self.assertRaises(ValueError):native.children(0,lambda:None)
        native.gui.EnumChildWindows.assert_not_called()

    def test_api_signatures_with_fake_dll_and_no_real_native_imports(self):
        exports=SimpleNamespace(GetPackageFullName=Mock(),GetPackageFamilyName=Mock())
        modules={name:Mock() for name in ('psutil','win32api','win32gui','win32process')}
        with patch.dict('sys.modules',modules),patch.object(ctypes,'WinDLL',return_value=exports) as dll:
            native=CalculatorMetadataNative()
        dll.assert_called_once_with('kernel32.dll',use_last_error=True)
        for fn in native.queries:
            self.assertEqual(fn.argtypes,[ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint32),ctypes.POINTER(ctypes.c_wchar)])
            self.assertIs(fn.restype,ctypes.c_long)
            fn.assert_not_called()

    def test_metadata_path_has_no_text_or_uia_or_action_calls(self):
        import inspect
        code=inspect.getsource(calculator_metadata)+'\n'+inspect.getsource(CalculatorMetadataNative)
        attrs={n.attr for n in ast.walk(ast.parse(code)) if isinstance(n,ast.Attribute)}
        self.assertTrue(attrs.isdisjoint({'GetWindowText','FindWindowEx','Name','Value','GetText','ControlFromHandle',
            'SetForegroundWindow','Invoke','EnumWindows','EnumThreadWindows','screenshot'}))

    def test_supervisor_uses_existing_owned_worker_without_capture_flags(self):
        value=calculator_metadata(NativeFake())
        proc=Mock();proc.returncode=0;proc.poll.return_value=0
        proc.communicate.return_value=(json.dumps(value).encode(),b'')
        popen=Mock(return_value=proc)
        with patch.object(supervisor.sys,'version_info',(3,14,10)):
            result=supervisor.run_capture(None,'main',metadata_only=True,popen=popen)
        command=popen.call_args.args[0]
        self.assertIn('--metadata-only',command)
        self.assertNotIn('--approved-readonly',command)
        self.assertNotIn('--expected-exe',command)
        self.assertIs(result['captureAuthorized'],False)
        proc.communicate.assert_called_once_with(timeout=12)

    def test_timeout_and_interrupt_clean_only_owned_worker_without_retry(self):
        for error in (subprocess.TimeoutExpired('fake',12),KeyboardInterrupt()):
            proc=Mock();proc.communicate.side_effect=error;proc.poll.return_value=0
            popen=Mock(return_value=proc)
            with patch.object(supervisor.sys,'version_info',(3,14,10)),patch.object(supervisor,'stop_owned') as stop:
                with self.assertRaises(type(error)):supervisor.run_capture(None,'main',metadata_only=True,popen=popen)
            stop.assert_called_once_with(proc)
            popen.assert_called_once()

    def test_cli_no_approval_no_native_and_safe_parent_failure(self):
        with patch('calculator_tutor.windows.CalculatorMetadataNative',side_effect=AssertionError('forbidden')) as native:
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                main(['calculator-metadata','--out','unused'])
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                worker_main(['--metadata-only'])
            native.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'new'
            with patch('object_repository.__main__.sys.version_info',(3,14,10)),patch('object_repository.__main__.time.sleep'), \
                    patch.object(supervisor,'run_capture',side_effect=OSError('private user path')), \
                    contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()) as err:
                result=main(['calculator-metadata','--approved-native-metadata','--confirm-empty-calculator','--out',str(out)])
            self.assertEqual(result,2)
            self.assertNotIn('private user path',err.getvalue())
            self.assertEqual(json.loads((out/'REPORT.json').read_text()),{'code':'METADATA_FAILED','captureAuthorized':False})


if __name__=='__main__':unittest.main()
