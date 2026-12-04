"""Explicit read-only binding to one native top-level window; loaded by worker only."""
import locale
from pathlib import Path
import time

from .data import fail, label


class Binding:
    def __init__(self, expected_exe, hwnd=None):
        import psutil
        import win32api
        import win32gui
        import win32process
        self.psutil, self.api, self.gui, self.process = psutil, win32api, win32gui, win32process
        from .environment import EnvironmentGuard
        self.environment = EnvironmentGuard()
        expected = Path(expected_exe).resolve(strict=True)
        if not expected.is_file() or expected.suffix.lower() != '.exe':
            fail('EXECUTABLE_REQUIRED')
        self.expected = expected
        self.hwnd = hwnd if hwnd is not None else self.gui.GetForegroundWindow()
        self.initial = self.state()

    def check_environment(self):
        if getattr(self, 'environment', None) is not None:
            self.environment.check()

    def state(self):
        self.check_environment()
        g, h = self.gui, self.hwnd
        if not h or not g.IsWindow(h) or g.GetAncestor(h, 2) != h or not g.IsWindowVisible(h) or g.IsIconic(h):
            fail('SELECTED_WINDOW_UNAVAILABLE')
        if g.GetForegroundWindow() != h:
            fail('SELECTED_WINDOW_NOT_FOREGROUND')
        pid = self.process.GetWindowThreadProcessId(h)[1]
        p = self.psutil.Process(pid)
        if Path(p.exe()).resolve() != self.expected:
            fail('EXECUTABLE_MISMATCH')
        return pid, p.create_time(), tuple(g.GetWindowRect(h))

    def guard(self):
        if self.state() != self.initial:
            fail('WINDOW_IDENTITY_OR_GEOMETRY_CHANGED')

    def metadata(self, root):
        self.guard()
        try:
            value = self.api.GetFileVersionInfo(str(self.expected), '\\')
            ms, ls = value['FileVersionMS'], value['FileVersionLS']
            version, source = f'{ms >> 16}.{ms & 65535}.{ls >> 16}.{ls & 65535}', 'file_version'
        except Exception:
            version, source = 'unknown', 'unknown'
        try:
            culture = root.Culture
            language = locale.windows_locale.get(culture, '').replace('_', '-')
            if not language:
                raise ValueError()
            locale_source = 'UIA.Culture'
        except Exception:
            language, locale_source = 'und', 'unknown'
        return {'id': label(self.expected.stem), 'version': version, 'locale': language,
                'versionSource': source, 'localeSource': locale_source}


class Provider:
    def __init__(self, uia, binding):
        self.uia, self.binding = uia, binding

    def check_owner(self, control):
        if control.ProcessId != self.binding.initial[0]:
            fail('FOREIGN_UIA_PROCESS')
        h = control.NativeWindowHandle
        if h and self.binding.gui.GetAncestor(h, 2) != self.binding.hwnd:
            fail('OUTSIDE_SELECTED_WINDOW')

    def password(self, control):
        return control.IsPassword

    def structure(self, control):
        return {'type': control.ControlTypeName.removesuffix('Control'),
                'automationId': control.AutomationId, 'className': control.ClassName,
                'isEnabled': control.IsEnabled, 'isOffscreen': control.IsOffscreen}

    def available(self, control, name):
        property_id = getattr(self.uia.PropertyId, f'Is{name}PatternAvailableProperty')
        return control.GetPropertyValue(property_id)

    def first(self, control):
        return control.GetFirstChildControl()

    def next(self, control):
        return control.GetNextSiblingControl()


def capture(expected_exe, hwnd=None, context='main', progress=lambda stage, completed: None):
    from . import VERSION
    from library_highlight.adapter import load_uia_backend_for_worker
    from .scan import collect
    progress('binding', 0)
    binding = Binding(expected_exe, hwnd)
    progress('uia', 0)
    uia = load_uia_backend_for_worker()  # Existing pinned MTA loader, no MCP server.
    progress('root', 0)
    root = uia.ControlFromHandle(binding.hwnd)
    if root is None or root.NativeWindowHandle != binding.hwnd:
        fail('UIA_ROOT_MISMATCH')
    provider = Provider(uia, binding)
    provider.check_owner(root)
    progress('metadata', 0)
    application = binding.metadata(root)
    samples, coverage = [], []
    for index in range(2):
        if index:
            time.sleep(.25)
        progress(f'sample_{index + 1}', len(samples))
        data, info = collect(root, provider, binding.guard)
        samples.append(data)
        coverage.append(info)
    progress('final_guard', len(samples))
    binding.guard()
    return {'schemaVersion': 'capture-1', 'application': application, 'context': label(context),
            'samples': samples, 'coverage': coverage,
            'tools': {'scannerVersion': VERSION, 'backend': 'windows-mcp-uia', 'backendVersion': '0.9.1'}}
