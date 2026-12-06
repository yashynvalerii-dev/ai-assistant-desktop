"""pywinauto (backend uia) adapter behind the existing WindowsTarget interface.

T-009b MVP, Python 3.12. The legacy Windows-MCP worker path stays intact as a
fallback (``--backend windows-mcp``). Scope (owner decision in Issue #13):
only the five lesson buttons and CalculatorResults.Name are read; Invoke only
on allowlisted buttons, never on the display; no Header/Expression/history/
memory reads, no mouse/keyboard injection. Nothing native happens on import.
"""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path
import re
import threading
import time

from calculator_pilot.core import Rect
from .engine import Observation
from .windows import WindowsTarget

LESSON_BUTTONS = frozenset({'clearButton', 'num9Button', 'plusButton', 'num5Button', 'equalButton'})
RESULTS_ID = 'CalculatorResults'
ALLOWED_IDS = LESSON_BUTTONS | {RESULTS_ID}
BUTTON_TYPE = 50000
DISPLAY_PREFIXES = ('display is ', 'отображать как ', 'отображается ', 'на экране ')
_BIDI = '\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2068\u2069'
_SPACES = '\u00a0\u2009\u202f '


def parse_display(name):
    """CalculatorResults.Name -> '0'|'9'|'5'|'14', anything else -> None (fail closed)."""
    if type(name) is not str or len(name) > 160:
        return None
    text = ''.join(c for c in name.casefold() if c not in _BIDI).strip()
    for prefix in DISPLAY_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    else:
        match = re.fullmatch(r'[^\d]*?\s(\S+)', text)
        text = match[1] if match else text
    text = ''.join(c for c in text if c not in _SPACES)
    return text if text in ('0', '9', '5', '14') else None


def display_matches(state, expected):
    """Only the display is read (no CalculatorExpression by scope); compare display part."""
    return (type(state) is tuple and type(expected) is tuple and len(state) == 2 == len(expected)
            and state[0] is not None and state[0] == expected[0])


@dataclass(frozen=True)
class Ticket:
    control: object
    pattern: object
    captured: float


class _Process:
    """ctypes process identity (no psutil in the 3.12 venv)."""
    QUERY_LIMITED = 0x1000

    def __init__(self):
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        self.open, self.close = k.OpenProcess, k.CloseHandle
        self.open.argtypes, self.open.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        self.close.argtypes = [wintypes.HANDLE]
        self.image = k.QueryFullProcessImageNameW
        self.image.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.times = k.GetProcessTimes
        self.times.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4

    def info(self, pid):
        handle = self.open(self.QUERY_LIMITED, False, pid)
        if not handle:
            raise ValueError('WRONG_PROCESS')
        try:
            size = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not self.image(handle, 0, buffer, ctypes.byref(size)):
                raise ValueError('WRONG_PROCESS')
            ft = [wintypes.FILETIME() for _ in range(4)]
            if not self.times(handle, *map(ctypes.byref, ft)):
                raise ValueError('WRONG_PROCESS')
            created = (ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime
            return Path(buffer.value).resolve(), created
        finally:
            self.close(handle)


class PywinautoTarget(WindowsTarget):
    """Same public contract as WindowsTarget; UIA via pywinauto's IUIAutomation."""
    DISPLAY_ONLY_STATE = True

    def __init__(self, stop_event, allow_input=False, package_root=None, uia=None, process=None):
        import win32api
        import win32gui
        import win32process
        if uia is None:
            from pywinauto.uia_defines import IUIA
            uia = IUIA()
        self.api, self.gui, self.process = win32api, win32gui, win32process
        self.uia, self.stop_event, self.allow_input = uia, stop_event, allow_input
        self.proc = process or _Process()
        self.windows_apps = (Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'WindowsApps').resolve()
        self.package_root = Path(package_root).resolve() if package_root is not None else None
        self.frame_host = (Path(os.environ['WINDIR']) / 'System32/ApplicationFrameHost.exe').resolve()
        self.dpi_fn = ctypes.windll.user32.GetDpiForWindow
        self.dpi_fn.argtypes, self.dpi_fn.restype = [ctypes.c_void_p], ctypes.c_uint
        self.hwnd = self.binding = self.ticket = None
        self.conditions = {}

    def is_calculator(self, path):
        root = path.parent
        if self.package_root is not None and root != self.package_root:
            return False
        return (root.parent == self.windows_apps
                and re.fullmatch(r'Microsoft\.WindowsCalculator_[0-9.]+_[A-Za-z0-9]+__8wekyb3d8bbwe', root.name) is not None
                and path.name.lower() in ('calculatorapp.exe', 'calculator.exe'))

    def owner(self, pid, button=False):
        path, created = self.proc.info(pid)
        if not self.is_calculator(path) and (button or path != self.frame_host):
            raise ValueError('WRONG_PROCESS')
        return pid, created

    def _condition(self, ids):
        key = frozenset(ids)
        if key not in self.conditions:
            iuia, prop = self.uia.iuia, self.uia.UIA_dll.UIA_AutomationIdPropertyId
            parts = [iuia.CreatePropertyCondition(prop, i) for i in sorted(key)]
            cond = parts[0]
            for part in parts[1:]:
                cond = iuia.CreateOrCondition(cond, part)
            self.conditions[key] = cond
        return self.conditions[key]

    def scan(self, required):
        """Provider-side AutomationId match; only allowlisted IDs, each exactly once."""
        wanted = set(required) - {'Header', 'CalculatorExpression'}
        if not wanted or not wanted <= ALLOWED_IDS:
            raise ValueError('CONTROL_NOT_ALLOWED')
        self.guard(require_focus=False)
        deadline = time.monotonic() + 1.0
        root = self.uia.iuia.ElementFromHandle(self.hwnd)
        if root is None or root.CurrentNativeWindowHandle != self.hwnd:
            raise ValueError('UIA_ROOT_MISMATCH')
        found = root.FindAll(self.uia.tree_scope['descendants'], self._condition(wanted))
        if self.stop_event.is_set():
            raise ValueError('STOPPED')
        if time.monotonic() > deadline:
            raise TimeoutError('SCOPED_UIA_TIMEOUT')
        result = {}
        for n in range(found.Length if found is not None else 0):
            item = found.GetElement(n)
            identifier = item.CurrentAutomationId
            if identifier in result:
                raise ValueError('AMBIGUOUS_CONTROL')
            result[identifier] = item
        if set(result) != wanted:
            raise ValueError('REQUIRED_CONTROL_UNAVAILABLE')
        for item in result.values():
            self.owner(item.CurrentProcessId, button=True)
        return result

    def state_from(self, nodes):
        display = parse_display(nodes[RESULTS_ID].CurrentName)
        return None if display is None else (display, None)

    @staticmethod
    def state_matches(state, expected):
        return display_matches(state, expected)

    def observe(self, step):
        if step.control_id not in LESSON_BUTTONS:
            raise ValueError('CONTROL_NOT_ALLOWED')
        self.guard()
        nodes = self.scan({step.control_id, RESULTS_ID})
        button = nodes[step.control_id]
        if button.CurrentControlType != BUTTON_TYPE or not button.CurrentIsEnabled or button.CurrentIsOffscreen:
            raise ValueError('BUTTON_UNAVAILABLE')
        r = button.CurrentBoundingRectangle
        rect = Rect(int(r.left), int(r.top), int(r.right), int(r.bottom))
        if not self.binding[1].contains(rect):
            raise ValueError('CONTROL_OUTSIDE_WINDOW')
        pattern = self._invoke_pattern(button)
        state = self.state_from(nodes)
        self.guard()
        self.ticket = Ticket(button, pattern, time.monotonic())
        return Observation(rect, state, self.ticket.captured, self.ticket)

    def _invoke_pattern(self, element):
        from pywinauto.uia_defines import get_elem_interface, NoPatternInterfaceError
        try:
            pattern = get_elem_interface(element, 'Invoke')
        except NoPatternInterfaceError:
            pattern = None
        if pattern is None or not callable(getattr(pattern, 'Invoke', None)):
            raise ValueError('INVOKE_UNAVAILABLE')
        return pattern

    def invoke(self, ticket):
        if (not self.allow_input or ticket is not self.ticket or self.stop_event.is_set()
                or not 0 <= time.monotonic() - ticket.captured <= 0.25):
            raise ValueError('INPUT_NOT_AUTHORIZED')
        if ticket.control.CurrentAutomationId not in LESSON_BUTTONS:
            raise ValueError('CONTROL_NOT_ALLOWED')
        if not ticket.control.CurrentIsEnabled or ticket.control.CurrentIsOffscreen:
            raise ValueError('BUTTON_UNAVAILABLE')
        self.guard()
        if self.stop_event.is_set():
            raise ValueError('STOPPED')
        self.ticket = None  # Consume exactly once, including COM failure.
        ticket.pattern.Invoke()
        return True

    def read_state(self):
        self.guard(require_focus=False)
        try:
            return self.state_from(self.scan({RESULTS_ID}))
        except ValueError as e:
            if str(e) == 'REQUIRED_CONTROL_UNAVAILABLE':
                return None
            raise


class FrameOverlay:
    """Red click-through topmost frame (4 bars); show_capture_flash/cancel_active_flash contract."""
    THICK = 4

    def __init__(self):
        self.thread = None
        self.thread_id = None
        self.lock = threading.Lock()

    def show_capture_flash(self, rect):
        with self.lock:
            if self.thread is not None and self.thread.is_alive():
                raise RuntimeError('FLASH_ACTIVE')
            ready, failure = threading.Event(), []
            self.thread = threading.Thread(target=self._run, args=(rect, ready, failure),
                                           name='lesson-frame', daemon=True)
            self.thread.start()
        if not ready.wait(1.0) or failure:
            self.cancel_active_flash(0.25)
            raise RuntimeError('FLASH_FAILED')

    def cancel_active_flash(self, timeout=0.25):
        thread, tid = self.thread, self.thread_id
        if thread is None:
            return True
        if tid:
            ctypes.windll.user32.PostThreadMessageW(tid, 0x0012, 0, 0)  # WM_QUIT
        thread.join(timeout)
        return not thread.is_alive()

    def _run(self, rect, ready, failure):
        u, g, k = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
        u.CreateWindowExW.restype = wintypes.HWND
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        windows = []
        try:
            self.thread_id = k.GetCurrentThreadId()
            proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            self._proc = proc_type(lambda h, m, w, l: u.DefWindowProcW(h, m, w, l))

            class WNDCLASS(ctypes.Structure):
                _fields_ = [('style', wintypes.UINT), ('lpfnWndProc', proc_type), ('cbClsExtra', ctypes.c_int),
                            ('cbWndExtra', ctypes.c_int), ('hInstance', wintypes.HINSTANCE), ('hIcon', wintypes.HICON),
                            ('hCursor', wintypes.HANDLE), ('hbrBackground', wintypes.HBRUSH),
                            ('lpszMenuName', wintypes.LPCWSTR), ('lpszClassName', wintypes.LPCWSTR)]
            name = 'AITutorLessonFrame%d' % self.thread_id
            wc = WNDCLASS(0, self._proc, 0, 0, k.GetModuleHandleW(None), None, None,
                          g.CreateSolidBrush(0x002020E0), None, name)  # COLORREF 0x00BBGGRR: red
            if not u.RegisterClassW(ctypes.byref(wc)):
                raise OSError('REGISTER_FAILED')
            t, L, T, R, B = self.THICK, rect.left, rect.top, rect.right, rect.bottom
            bars = ((L - t, T - t, R - L + 2 * t, t), (L - t, B, R - L + 2 * t, t),
                    (L - t, T, t, B - T), (R, T, t, B - T))
            ex = 0x8 | 0x80 | 0x80000 | 0x20 | 0x8000000  # TOPMOST|TOOLWINDOW|LAYERED|TRANSPARENT|NOACTIVATE
            for x, y, w, h in bars:
                hwnd = u.CreateWindowExW(ex, name, None, 0x80000000, x, y, w, h, None, None, wc.hInstance, None)
                if not hwnd:
                    raise OSError('CREATE_FAILED')
                windows.append(hwnd)
                u.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
                u.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
            ready.set()
            msg = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
        except BaseException:
            failure.append(True)
            ready.set()
        finally:
            for hwnd in windows:
                u.DestroyWindow(hwnd)
            self.thread_id = None
