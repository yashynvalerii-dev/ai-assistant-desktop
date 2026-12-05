"""Ready-made pywin32/psutil/scoped Windows-MCP UIA; no mouse/keyboard APIs.

Construct only in the explicitly authorized MTA worker. Nothing native is
imported or executed merely by importing this module.
"""
from dataclasses import dataclass
from pathlib import Path
import os
import time

from calculator_pilot.core import Rect
from .engine import Observation
from .lesson import STEPS, normalize_state

STANDARD_HEADERS = frozenset({'Standard', 'Обычный', 'Стандартный', 'Режим калькулятора Обычный'})


@dataclass(frozen=True)
class Ticket:
    control: object
    pattern: object
    captured: float


class WindowsTarget:
    def __init__(self, uia, package_root, stop_event, allow_input=False):
        import ctypes
        import psutil
        import win32api
        import win32gui
        import win32process
        self.api, self.gui, self.process, self.psutil = win32api, win32gui, win32process, psutil
        self.uia, self.stop_event, self.allow_input = uia, stop_event, allow_input
        self.package_root = Path(package_root).resolve()
        if (not self.package_root.name.startswith('Microsoft.WindowsCalculator_')
                or self.package_root.parent.name != 'WindowsApps' or not self.package_root.is_dir()):
            raise ValueError('CALCULATOR_PACKAGE_REQUIRED')
        self.frame_host = (Path(os.environ['WINDIR']) / 'System32/ApplicationFrameHost.exe').resolve()
        self.dpi_fn = ctypes.windll.user32.GetDpiForWindow
        self.dpi_fn.argtypes, self.dpi_fn.restype = [ctypes.c_void_p], ctypes.c_uint
        self.hwnd = None
        self.binding = None
        self.ticket = None

    def owner(self, pid, button=False):
        p = self.psutil.Process(pid)
        path = Path(p.exe()).resolve()
        calculator = path.parent == self.package_root and path.name.lower() in ('calculatorapp.exe', 'calculator.exe')
        if not calculator and (button or path != self.frame_host):
            raise ValueError('WRONG_PROCESS')
        return pid, round(p.create_time() * 10_000_000)

    def native_state(self):
        h, g = self.hwnd, self.gui
        if (h is None or not g.IsWindow(h) or g.GetAncestor(h, 2) != h
                or not g.IsWindowVisible(h) or g.IsIconic(h) or g.GetWindowText(h) != self.title):
            raise ValueError('WINDOW_UNAVAILABLE')
        identity = self.owner(self.process.GetWindowThreadProcessId(h)[1])
        rect = Rect(*g.GetWindowRect(h))
        monitor = self.api.GetMonitorInfo(self.api.MonitorFromRect(rect.values, 0))['Monitor']
        if not Rect(*monitor).contains(rect):
            raise ValueError('MULTIMONITOR_NOT_SUPPORTED')
        dpi = int(self.dpi_fn(h))
        if not 48 <= dpi <= 768:
            raise ValueError('INVALID_DPI')
        return identity, rect, dpi

    def bind(self):
        if self.hwnd is not None:
            raise ValueError('ALREADY_BOUND')
        found = {}
        for title in ('Калькулятор', 'Calculator', 'Calculatrice'):
            for cls in ('ApplicationFrameWindow', 'CalcFrame', 'Windows.UI.Core.CoreWindow'):
                after = 0
                for _ in range(3):
                    h = self.gui.FindWindowEx(0, after, cls, title)
                    if not h:
                        break
                    found[h] = title
                    after = h
        if len(found) != 1:
            raise ValueError('CALCULATOR_NOT_UNIQUE')
        self.hwnd, self.title = next(iter(found.items()))
        self.binding = self.native_state()
        # Verify standard mode by a unique live element, not user assertion.
        self.scan({'Header', 'clearButton', 'num9Button', 'plusButton', 'num5Button', 'equalButton'})

    def foreground(self):
        return self.hwnd is not None and self.gui.GetForegroundWindow() == self.hwnd

    def request_focus(self):
        """One activation request for our verified Calculator, never a fallback input."""
        self.guard(require_focus=False)
        try:
            self.gui.SetForegroundWindow(self.hwnd)
        except Exception:
            return False  # Windows may deny it. All input still requires foreground.
        return self.foreground()

    def guard(self, require_focus=True):
        if self.stop_event.is_set():
            raise ValueError('STOPPED')
        current = self.native_state()
        if self.binding is None or type(current) is not tuple or len(current) != 3:
            raise ValueError('TARGET_CHANGED')
        if current[0] != self.binding[0]:
            raise ValueError('TARGET_IDENTITY_CHANGED')
        if current[2] != self.binding[2]:
            raise ValueError('TARGET_DPI_CHANGED')
        if require_focus and current[1] != self.binding[1]:
            raise ValueError('TARGET_GEOMETRY_CHANGED')
        if require_focus and not self.foreground():
            raise ValueError('FOREGROUND_CHANGED')

    def refresh_geometry(self):
        """Explicit Ready may repin layout, never a new HWND/process/DPI."""
        self.guard(require_focus=False)
        self.binding = self.native_state()
        self.scan({'Header'} | {step.control_id for step in STEPS})

    def scan(self, required):
        self.guard(require_focus=False)
        deadline = time.monotonic() + 0.2
        root = self.uia.ControlFromHandle(self.hwnd)
        if root is None or root.NativeWindowHandle != self.hwnd:
            raise ValueError('UIA_ROOT_MISMATCH')
        result, stack, count = {}, [(root, 0)], 0
        wanted = set(required) | {'Header'}
        while stack:
            if self.stop_event.is_set() or time.monotonic() > deadline:
                raise TimeoutError('SCOPED_UIA_TIMEOUT')
            item, depth = stack.pop()
            count += 1
            if count > 256:
                raise ValueError('SCOPED_UIA_NODE_LIMIT')
            identifier = item.AutomationId
            if identifier in wanted:
                if identifier in result:
                    raise ValueError('AMBIGUOUS_CONTROL')
                result[identifier] = item
            children = item.GetChildren()
            if (children and depth >= 12) or count + len(stack) + len(children) > 256:
                raise ValueError('SCOPED_UIA_TREE_LIMIT')
            stack.extend((child, depth + 1) for child in children)
        if time.monotonic() > deadline or set(result) != wanted:
            raise ValueError('REQUIRED_CONTROL_UNAVAILABLE')
        header = result['Header']
        if header.Name not in STANDARD_HEADERS or header.IsOffscreen:
            raise ValueError('STANDARD_MODE_REQUIRED')
        self.owner(header.ProcessId, button=True)
        for identifier, item in result.items():
            if identifier != 'Header':
                self.owner(item.ProcessId, button=True)
        return result

    @staticmethod
    def state_from(nodes):
        try:
            return normalize_state(nodes['CalculatorResults'].Name, nodes['CalculatorExpression'].Name)
        except ValueError:
            return None

    def observe(self, step):
        if step not in STEPS:
            raise ValueError('UNKNOWN_STEP')
        self.guard()
        nodes = self.scan({step.control_id, 'CalculatorResults', 'CalculatorExpression'})
        button = nodes[step.control_id]
        if button.ControlType != 50000 or not button.IsEnabled or button.IsOffscreen:
            raise ValueError('BUTTON_UNAVAILABLE')
        r = button.BoundingRectangle
        rect = Rect(r.left, r.top, r.right, r.bottom)
        if not self.binding[1].contains(rect):
            raise ValueError('CONTROL_OUTSIDE_WINDOW')
        pattern = button.GetInvokePattern()
        if pattern is None or not callable(getattr(pattern, 'Invoke', None)):
            raise ValueError('INVOKE_UNAVAILABLE')
        state = self.state_from(nodes)
        self.guard()
        self.ticket = Ticket(button, pattern, time.monotonic())
        return Observation(rect, state, self.ticket.captured, self.ticket)

    def invoke(self, ticket):
        if (not self.allow_input or ticket is not self.ticket or self.stop_event.is_set()
                or not 0 <= time.monotonic() - ticket.captured <= 0.25):
            raise ValueError('INPUT_NOT_AUTHORIZED')
        if not ticket.control.IsEnabled or ticket.control.IsOffscreen:
            raise ValueError('BUTTON_UNAVAILABLE')
        self.guard()
        if self.stop_event.is_set():
            raise ValueError('STOPPED')
        self.ticket = None  # Consume exactly once, including COM failure.
        return ticket.pattern.Invoke(waitTime=0)

    def read_state(self):
        self.guard(require_focus=False)
        try:
            nodes = self.scan({'CalculatorResults', 'CalculatorExpression'})
            return self.state_from(nodes)
        except ValueError as e:
            if str(e) == 'REQUIRED_CONTROL_UNAVAILABLE':
                return None
            raise


# Metadata preflight shares this existing native boundary, never constructs WindowsTarget.
METADATA_CODES = frozenset({'METADATA_FAILED','METADATA_STOPPED',
    'METADATA_WINDOW_UNAVAILABLE','METADATA_FOREGROUND_CHANGED','METADATA_OWNER_UNPROVEN',
    'METADATA_LIMIT','METADATA_IDENTITY_CHANGED','METADATA_PACKAGE_UNPROVEN',
    'METADATA_VERSION_UNAVAILABLE','METADATA_AMBIGUOUS','METADATA_API_UNAVAILABLE'})


def calculator_metadata(native, stop=lambda: False, clock=time.monotonic, expected_root=None):
    """One foreground root + bounded child HWND metadata, no UIA or text APIs."""
    deadline = clock() + 2.0
    def check():
        if stop(): raise ValueError('METADATA_STOPPED')
        if clock() >= deadline: raise ValueError('METADATA_LIMIT')
    def sample(root):
        check()
        if native.foreground() != root: raise ValueError('METADATA_FOREGROUND_CHANGED')
        window = native.window(root)
        if (window['valid'] is not True or window['hwnd']!=root or window['root'] != root
                or type(window['owner']) is not int or window['owner'] != 0
                or type(window['pid']) is not int or window['pid']<=0):
            raise ValueError('METADATA_WINDOW_UNAVAILABLE')
        if window['class'] not in {'ApplicationFrameWindow','CalcFrame','Windows.UI.Core.CoreWindow'}:
            raise ValueError('METADATA_OWNER_UNPROVEN')
        owner = native.process(window['pid'])
        hosted = Path(owner['exe']) == Path(native.frame_host)
        children = native.children(root, check) if hosted else []
        if len(children)>32: raise ValueError('METADATA_LIMIT')
        pids = {window['pid']}
        for child in children:
            check()
            if (child['root']!=root or type(child['pid']) is not int or child['pid']<=0):
                raise ValueError('METADATA_OWNER_UNPROVEN')
            pids.add(child['pid'])
        if len(pids) != (2 if hosted else 1): raise ValueError('METADATA_AMBIGUOUS')
        app_pid = next(p for p in pids if p!=window['pid']) if hosted else window['pid']
        app = native.process(app_pid) if hosted else owner
        import math
        for info, pid in ((owner,window['pid']),(app,app_pid)):
            if (info['pid']!=pid or type(info['created']) not in (int,float)
                    or not math.isfinite(info['created']) or info['created']<=0):
                raise ValueError('METADATA_IDENTITY_CHANGED')
        full, family = native.package(app_pid)
        import re
        match = re.fullmatch(r'Microsoft\.WindowsCalculator_([0-9]{1,6}(?:\.[0-9]{1,6}){3})_(?:x64|x86|arm64|arm|neutral)_[A-Za-z0-9.-]*_8wekyb3d8bbwe', full)
        if (family != 'Microsoft.WindowsCalculator_8wekyb3d8bbwe' or not match
                or Path(app['exe']).name.lower() not in {'calculatorapp.exe','calculator.exe'}
                or Path(app['exe']).parent != native.windows_apps / full):
            raise ValueError('METADATA_PACKAGE_UNPROVEN')
        check()
        version = native.file_version(app['exe'])
        if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){3}',version):
            raise ValueError('METADATA_VERSION_UNAVAILABLE')
        return {'window':window,'owner':owner,'app':app,'appPid':app_pid,'full':full,
                'family':family,'packageVersion':match[1],'fileVersion':version,
                'children':sorted((c['hwnd'],c['pid'],c['root']) for c in children),'hosted':hosted}
    check()
    root = native.foreground() if expected_root is None else expected_root
    if type(root) is not int or root<=0: raise ValueError('METADATA_WINDOW_UNAVAILABLE')
    before = sample(root)
    after = sample(root)
    check()
    if before!=after: raise ValueError('METADATA_IDENTITY_CHANGED')
    if native.foreground()!=root: raise ValueError('METADATA_FOREGROUND_CHANGED')
    check()
    return {'schemaVersion':'calculator-metadata-1','code':'METADATA_READY',
        'captureAuthorized':False,'topology':'hosted' if before['hosted'] else 'direct',
        'rootClass':before['window']['class'],'applicationFileVersion':before['fileVersion'],
        'fileVersionSource':'GetFileVersionInfo','packageVersionSource':'GetPackageFullName',
        'packageVersion':before['packageVersion'],'applicationLocale':'und',
        'localeSource':'unknown_without_UIA','private':before}


class CalculatorMetadataNative:
    """Lazy pywin32/psutil metadata facade; instantiated only after explicit approval."""
    def __init__(self):
        import ctypes as C
        import psutil
        import win32api
        import win32gui
        import win32process
        self.psutil,self.api,self.gui,self.process_api=psutil,win32api,win32gui,win32process
        self.frame_host=str((Path(os.environ['WINDIR'])/'System32/ApplicationFrameHost.exe').resolve())
        self.windows_apps=(Path(os.environ['ProgramFiles'])/'WindowsApps').resolve()
        self.C=C
        self.kernel=C.WinDLL('kernel32.dll',use_last_error=True)
        self.queries=[]
        for name in ('GetPackageFullName','GetPackageFamilyName'):
            fn=getattr(self.kernel,name)
            fn.argtypes=[C.c_void_p,C.POINTER(C.c_uint32),C.POINTER(C.c_wchar)]
            fn.restype=C.c_long
            self.queries.append(fn)

    def foreground(self): return self.gui.GetForegroundWindow()

    def window(self, hwnd):
        g=self.gui
        if not g.IsWindow(hwnd) or not g.IsWindowVisible(hwnd) or g.IsIconic(hwnd):
            raise ValueError('METADATA_WINDOW_UNAVAILABLE')
        return {'valid':True,'hwnd':hwnd,'root':g.GetAncestor(hwnd,2),'owner':g.GetWindow(hwnd,4),
                'pid':self.process_api.GetWindowThreadProcessId(hwnd)[1],'class':g.GetClassName(hwnd)}

    def process(self, pid):
        p=self.psutil.Process(pid)
        return {'pid':pid,'created':p.create_time(),'exe':str(Path(p.exe()).resolve())}

    def children(self, root, check):
        # Never pass NULL: EnumChildWindows(NULL) would enumerate the desktop.
        if type(root) is not int or root<=0: raise ValueError('METADATA_WINDOW_UNAVAILABLE')
        result, failure=[],[]
        def callback(h, _):
            try:
                check()
                if len(result)>=32: raise ValueError('METADATA_LIMIT')
                result.append({'hwnd':h,'root':self.gui.GetAncestor(h,2),
                    'pid':self.process_api.GetWindowThreadProcessId(h)[1]})
                return True
            except Exception as error:
                failure.append(str(error) if str(error) in METADATA_CODES else 'METADATA_FAILED')
                return False
        self.gui.EnumChildWindows(root,callback,None)
        if failure: raise ValueError(failure[0])
        return result

    def package(self, pid):
        C=self.C
        handle=self.api.OpenProcess(0x1000,False,pid)  # QUERY_LIMITED_INFORMATION only.
        try:
            values=[]
            for fn in self.queries:
                size=C.c_uint32(0)
                if fn(int(handle),C.byref(size),None)!=122 or not 1<=size.value<=256:
                    raise ValueError('METADATA_PACKAGE_UNPROVEN')
                capacity=size.value
                buffer=C.create_unicode_buffer(capacity)
                if fn(int(handle),C.byref(size),buffer)!=0 or not 1<=size.value<=capacity:
                    raise ValueError('METADATA_PACKAGE_UNPROVEN')
                value=buffer.value
                if len(value)+1!=size.value: raise ValueError('METADATA_PACKAGE_UNPROVEN')
                values.append(value)
            return tuple(values)
        finally:
            handle.Close()

    def file_version(self, exe):
        value=self.api.GetFileVersionInfo(exe,'\\')
        ms,ls=value['FileVersionMS'],value['FileVersionLS']
        if any(type(n) is not int or not 0<=n<=0xffffffff for n in (ms,ls)):
            raise ValueError('METADATA_VERSION_UNAVAILABLE')
        return f'{ms>>16}.{ms&65535}.{ls>>16}.{ls&65535}'


def validate_calculator_metadata(value):
    """Small fixed worker response; no native calls or capture capability granted."""
    import re
    fields={'schemaVersion','code','captureAuthorized','topology','rootClass','applicationFileVersion',
            'packageVersion','applicationLocale','localeSource','private','fileVersionSource','packageVersionSource'}
    if (type(value) is not dict or set(value)!=fields or value['schemaVersion']!='calculator-metadata-1'
            or value['code']!='METADATA_READY' or value['captureAuthorized'] is not False
            or value['topology'] not in ('hosted','direct') or value['applicationLocale']!='und'
            or value['localeSource']!='unknown_without_UIA'
            or value['fileVersionSource']!='GetFileVersionInfo' or value['packageVersionSource']!='GetPackageFullName'
            or value['rootClass'] not in ('ApplicationFrameWindow','CalcFrame','Windows.UI.Core.CoreWindow')
            or any(type(value[f]) is not str or not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){3}',value[f])
                   for f in ('applicationFileVersion','packageVersion'))
            or type(value['private']) is not dict):
        raise ValueError('METADATA_FAILED')
    return value
