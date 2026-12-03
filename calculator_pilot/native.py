"""Lazy Win32 and read-only UIA COM adapter. No enumeration or input APIs.

COM method slots follow Microsoft's UIAutomationClient.h. Native objects are
constructed only by the explicitly launched pilot, never by unit tests.
"""
import ctypes as C
from ctypes import wintypes as W
import os
import sys
import time
import uuid

from .core import Rect, Snapshot

P = C.c_void_p
LONG = C.c_int32
DWORD = C.c_uint32


class RECT(C.Structure):
    _fields_ = [(name, LONG) for name in ("left", "top", "right", "bottom")]


class MONITORINFO(C.Structure):
    _fields_ = [("size", DWORD), ("monitor", RECT), ("work", RECT), ("flags", DWORD)]


class _Record(C.Structure):
    _fields_ = [("record", P), ("info", P)]


class _Value(C.Union):
    _fields_ = [("bstr", P), ("number", C.c_int64), ("record", _Record)]


class VARIANT(C.Structure):
    _anonymous_ = ("value",)
    _fields_ = [("vt", C.c_uint16), ("r1", C.c_uint16), ("r2", C.c_uint16),
                ("r3", C.c_uint16), ("value", _Value)]


def signature(dll, name, result, *args):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, list(args)
    return function


def checked(ok):
    if not ok:
        raise OSError("Win32 operation failed; overlay remains hidden")
    return ok


def hr(result):
    if result < 0:
        raise OSError("UI Automation operation failed")


class Win32:
    def __init__(self):
        if sys.platform != "win32" or C.sizeof(P) != 8:
            raise OSError("Pilot requires Windows and 64-bit Python")
        self.u = C.WinDLL("user32", use_last_error=True)
        self.k = C.WinDLL("kernel32", use_last_error=True)
        for name, result, args in [
            ("IsWindow", W.BOOL, (P,)), ("IsWindowVisible", W.BOOL, (P,)),
            ("IsIconic", W.BOOL, (P,)), ("GetForegroundWindow", P, ()),
            ("GetAncestor", P, (P, W.UINT)), ("GetWindowRect", W.BOOL, (P, C.POINTER(RECT))),
            ("GetWindowTextW", C.c_int, (P, W.LPWSTR, C.c_int)),
            ("GetWindowThreadProcessId", DWORD, (P, C.POINTER(DWORD))),
            ("GetDpiForWindow", W.UINT, (P,)),
            ("MonitorFromWindow", P, (P, DWORD)),
            ("GetMonitorInfoW", W.BOOL, (P, C.POINTER(MONITORINFO))),
            ("SetProcessDpiAwarenessContext", W.BOOL, (P,)),
            ("GetWindowLongPtrW", C.c_ssize_t, (P, C.c_int)),
            ("SetWindowLongPtrW", C.c_ssize_t, (P, C.c_int, C.c_ssize_t)),
            ("SetLayeredWindowAttributes", W.BOOL, (P, DWORD, W.BYTE, DWORD)),
            ("GetLayeredWindowAttributes", W.BOOL, (P, C.POINTER(DWORD), C.POINTER(W.BYTE), C.POINTER(DWORD))),
            ("SetWindowPos", W.BOOL, (P, P, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)),
            ("ShowWindow", W.BOOL, (P, C.c_int)),
        ]:
            signature(self.u, name, result, *args)
        signature(self.k, "OpenProcess", P, DWORD, W.BOOL, DWORD)
        signature(self.k, "QueryFullProcessImageNameW", W.BOOL, P, DWORD, W.LPWSTR, C.POINTER(DWORD))
        signature(self.k, "GetProcessTimes", W.BOOL, P, *([C.POINTER(C.c_uint64)] * 4))
        signature(self.k, "CloseHandle", W.BOOL, P)

    def enable_dpi(self):
        checked(self.u.SetProcessDpiAwarenessContext(P(-4)))  # PER_MONITOR_AWARE_V2

    def foreground(self):
        return self.u.GetForegroundWindow()

    def rect(self, hwnd):
        value = RECT()
        checked(self.u.GetWindowRect(hwnd, C.byref(value)))
        return Rect(value.left, value.top, value.right, value.bottom)

    def process(self, pid):
        handle = checked(self.k.OpenProcess(0x1000, False, pid))
        try:
            size, path = DWORD(32768), C.create_unicode_buffer(32768)
            checked(self.k.QueryFullProcessImageNameW(handle, 0, path, C.byref(size)))
            times = [C.c_uint64() for _ in range(4)]
            checked(self.k.GetProcessTimes(handle, *(C.byref(t) for t in times)))
            return os.path.normcase(path.value), times[0].value
        finally:
            self.k.CloseHandle(handle)

    @staticmethod
    def calculator_path(path):
        # Do not accept an arbitrary executable merely named Calculator.exe.
        path = path.replace("/", "\\").casefold()
        windows = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")).casefold()
        classic = {windows + r"\system32\calc.exe", windows + r"\syswow64\calc.exe"}
        apps = os.path.normcase(os.environ.get("ProgramFiles", r"C:\Program Files")).casefold() + r"\windowsapps\microsoft.windowscalculator_"
        return path in classic or (path.startswith(apps) and path.rsplit("\\", 1)[-1] in ("calculatorapp.exe", "calculator.exe"))

    def root_info(self, selection):
        hwnd = selection.hwnd
        if not (self.u.IsWindow(hwnd) and self.u.IsWindowVisible(hwnd)) or self.u.IsIconic(hwnd):
            raise ValueError("Selected window is missing or hidden")
        if self.u.GetAncestor(hwnd, 2) != hwnd:
            raise ValueError("Select one top-level HWND")
        title = C.create_unicode_buffer(256)
        self.u.GetWindowTextW(hwnd, title, 256)
        if title.value != selection.title:
            raise ValueError("Selected window title changed")
        pid = DWORD()
        checked(self.u.GetWindowThreadProcessId(hwnd, C.byref(pid)))
        path, created = self.process(pid.value)
        framehost = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")) + r"\system32\applicationframehost.exe"
        if not self.calculator_path(path) and path.casefold() != framehost.casefold():
            raise ValueError("Only Windows Calculator is allowed")
        rect = self.rect(hwnd)
        monitor = MONITORINFO()
        monitor.size = C.sizeof(monitor)
        checked(self.u.GetMonitorInfoW(checked(self.u.MonitorFromWindow(hwnd, 2)), C.byref(monitor)))
        m = monitor.monitor
        if not Rect(m.left, m.top, m.right, m.bottom).contains(rect):
            raise ValueError("Window must fit entirely inside one monitor")
        dpi = self.u.GetDpiForWindow(hwnd)
        if not dpi:
            raise ValueError("Unknown DPI")
        return (pid.value, created), rect, dpi


def _guid(text):
    return (C.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def com(pointer, slot, *types):
    if not pointer:
        raise OSError("Missing COM interface")
    address = C.cast(pointer, C.POINTER(C.POINTER(P))).contents[slot]
    return C.WINFUNCTYPE(LONG, P, *types)(address)


def release(pointer):
    if pointer:
        com(pointer, 2)(pointer)


class UIA:
    def __init__(self):
        self.ole = C.WinDLL("ole32")
        self.aut = C.WinDLL("oleaut32")
        signature(self.ole, "CoInitializeEx", LONG, P, DWORD)
        signature(self.ole, "CoUninitialize", None)
        signature(self.ole, "CoCreateInstance", LONG, P, P, DWORD, P, C.POINTER(P))
        signature(self.aut, "SysAllocString", P, W.LPCWSTR)
        signature(self.aut, "VariantClear", LONG, C.POINTER(VARIANT))
        hr(self.ole.CoInitializeEx(None, 0))  # This adapter belongs to one MTA worker.
        self.pointer = P()
        try:
            hr(self.ole.CoCreateInstance(_guid("ff48dba4-60ef-4201-aa87-54103eef594e"), None, 1,
                                        _guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"), C.byref(self.pointer)))
        except Exception:
            self.ole.CoUninitialize()
            raise

    def button(self, hwnd, automation_id):
        root, condition, elements, element = P(), P(), P(), P()
        value = VARIANT()
        try:
            hr(com(self.pointer, 6, P, C.POINTER(P))(self.pointer, hwnd, C.byref(root)))
            value.vt, value.bstr = 8, self.aut.SysAllocString(automation_id)
            checked(value.bstr)
            hr(com(self.pointer, 23, C.c_int, VARIANT, C.POINTER(P))(
                self.pointer, 30011, value, C.byref(condition)))
            hr(com(root, 6, C.c_int, P, C.POINTER(P))(root, 4, condition, C.byref(elements)))
            length = C.c_int()
            hr(com(elements, 3, C.POINTER(C.c_int))(elements, C.byref(length)))
            if length.value != 1:
                raise ValueError("Calculator control must have exactly one UIA match")
            hr(com(elements, 4, C.c_int, C.POINTER(P))(elements, 0, C.byref(element)))
            control_type, pid, offscreen = C.c_int(), C.c_int(), W.BOOL()
            for slot, out in ((21, control_type), (20, pid), (38, offscreen)):
                hr(com(element, slot, C.POINTER(type(out)))(element, C.byref(out)))
            if control_type.value != 50000 or offscreen.value:
                raise ValueError("Control is not a visible Calculator button")
            rect = RECT()
            hr(com(element, 43, C.POINTER(RECT))(element, C.byref(rect)))
            return pid.value, Rect(rect.left, rect.top, rect.right, rect.bottom)
        finally:
            self.aut.VariantClear(C.byref(value))
            for pointer in (element, elements, condition, root):
                release(pointer)

    def close(self):
        if self.pointer:
            release(self.pointer)
            self.pointer = P()
            self.ole.CoUninitialize()


class Reader:
    def __init__(self, selection, win32):
        self.selection, self.win32, self.uia = selection, win32, UIA()

    def snapshot(self):
        started = time.monotonic()
        identity, window, dpi = self.win32.root_info(self.selection)
        pid, control = self.uia.button(self.selection.hwnd, self.selection.control_id)
        path, _created = self.win32.process(pid)
        if not self.win32.calculator_path(path):
            raise ValueError("UIA control does not belong to verified Calculator")
        after = self.win32.root_info(self.selection)
        if after != (identity, window, dpi):
            raise ValueError("Window moved while reading; retry with overlay hidden")
        return Snapshot(self.selection.hwnd, identity, window, control, True,
                        self.win32.foreground(), dpi, started)

    def close(self):
        self.uia.close()
