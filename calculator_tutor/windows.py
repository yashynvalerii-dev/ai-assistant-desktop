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
