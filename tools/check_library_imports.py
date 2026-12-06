"""Import probe only. Never invoke UIA discovery or renderer.show_capture_flash.

Run with the project venv Python, -I -B, and argument flash or uia. Guards
detect Python-level side effects; they are instrumentation, not an OS sandbox.
"""
import ctypes
import importlib
import importlib.metadata
import inspect
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading


def main():
    target = sys.argv[1]
    if target not in {"flash", "uia"}:
        raise ValueError("Expected flash or uia")
    if importlib.metadata.version("windows-mcp") != "0.9.1":
        raise RuntimeError("Unexpected windows-mcp version")
    os.environ["ANONYMIZED_TELEMETRY"] = "false"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["OTEL_SDK_DISABLED"] = "true"
    # Prevent any accidental renderer call from opening a window, independently
    # of the native call guards. This is process-local, not a global setting.
    os.environ["WINDOWS_MCP_DISABLE_FLASH"] = "1"
    # Read counts for this probe process only; never enumerate desktop windows.
    get_process = ctypes.windll.kernel32.GetCurrentProcess
    get_process.restype = ctypes.c_void_p
    gui_resources = ctypes.windll.user32.GetGuiResources
    gui_resources.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    gui_resources.restype = ctypes.c_uint
    handle = get_process()
    before_gui = [gui_resources(handle, flag) for flag in (0, 1)]
    blocked = []
    process_effects = []
    shared_effects = []

    def deny(name):
        def fail(*args, **kwargs):
            blocked.append(name)
            raise RuntimeError("Import attempted forbidden effect: " + name)
        return fail

    def audit(event, args):
        if event.startswith("socket.") or event in {
            "subprocess.Popen", "os.system", "os.startfile", "os.spawn",
            "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey",
        }:
            deny(event)()

    sys.addaudithook(audit)
    threading.Thread.start = deny("thread.start")
    subprocess.Popen = deny("subprocess.Popen")
    socket.socket = deny("socket.socket")
    # ctypes function declarations remain real. Intercept calls at lookup so
    # imports cannot create a HWND, inspect Desktop, install hooks, or send input.
    class Function:
        def __init__(self, func, name, dll):
            object.__setattr__(self, "func", func)
            object.__setattr__(self, "name", name)
            object.__setattr__(self, "dll", dll)

        def __getattr__(self, name):
            return getattr(self.func, name)

        def __setattr__(self, name, value):
            setattr(self.func, name, value)

        def __call__(self, *args, **kwargs):
            name, dll = self.name, self.dll
            if dll in {"user32", "gdi32", "dwmapi"}:
                if (dll == "user32" and name == "RegisterClipboardFormatW"
                        and len(args) == 1 and args[0] in {"HTML Format", "DataObject", "Ole Private Data"}):
                    # enums.py/core.py register these standard names on import.
                    # This does NOT open/read/write the clipboard or set a
                    # registry preference, but is a shared session-side effect.
                    shared_effects.append("register_clipboard_format_name:" + args[0])
                elif name not in {"SetProcessDPIAware", "SetProcessDpiAwarenessContext"}:
                    return deny(dll + "." + name)()
                else:
                    process_effects.append(dll + "." + name)
            if dll == "shcore" and name == "SetProcessDpiAwareness":
                process_effects.append(dll + "." + name)
            if name == "CoCreateInstance" and dll == "ole32":
                # events.py eagerly initializes this exact Microsoft UIA client.
                # No GetRootElement/ElementFromHandle or event subscription here.
                clsid = str(getattr(args[0], "_obj", "")).upper()
                if clsid == "{E22AD333-B25F-460C-83D0-0581107395C9}":
                    process_effects.append("ole32.CoCreateInstance:CUIAutomation8")
                    return self.func(*args, **kwargs)
            if name.startswith(("CreateProcess", "ShellExecute", "WinExec", "CoCreateInstance")):
                return deny(dll + "." + name)()
            return self.func(*args, **kwargs)

    class Library:
        def __init__(self, lib, name):
            self.lib, self.name, self.cache = lib, name, {}

        def __getattr__(self, name):
            if name.startswith("_"):
                return getattr(self.lib, name)
            if name not in self.cache:
                self.cache[name] = Function(getattr(self.lib, name), name, self.name)
            return self.cache[name]

        def __getitem__(self, name):
            return Function(self.lib[name], str(name), self.name)

    for kind in ("WinDLL", "OleDLL", "CDLL"):
        original = getattr(ctypes, kind)

        def factory(name, *args, _original=original, **kwargs):
            lib = _original(name, *args, **kwargs)
            base = os.path.basename(str(name)).lower().removesuffix(".dll")
            return Library(lib, base)

        setattr(ctypes, kind, factory)
    ctypes.windll = ctypes.LibraryLoader(ctypes.WinDLL)
    ctypes.oledll = ctypes.LibraryLoader(ctypes.OleDLL)
    ctypes.cdll = ctypes.LibraryLoader(ctypes.CDLL)

    before_threads = set(threading.enumerate())
    previous_tempdir = tempfile.tempdir
    with tempfile.TemporaryDirectory(prefix="ai-assistant-import-", dir=os.getcwd()) as cache:
        tempfile.tempdir = cache  # Includes upstream's per-venv COM cache lock.
        if target == "uia":
            # Dedicated COM worker uses MTA. Default STA creates an additional
            # OLE USER object even before application elements are requested.
            sys.coinit_flags = 0
            import comtypes.client
            comtypes.client.gen_dir = cache
        module = importlib.import_module(
            "windows_mcp.desktop.flash_overlay" if target == "flash" else "windows_mcp.uia"
        )
        if target == "flash":
            assert callable(module.show_capture_flash)
            assert "capture_rect" in inspect.signature(module.show_capture_flash).parameters
            assert "timeout" in inspect.signature(module.cancel_active_flash).parameters
            assert module.cancel_active_flash(timeout=0.01) is True
            assert not module._all_overlays and module._active_overlay is None
            for rect in ((-50, 20, -20, 45), (0, 0, 1, 1), (10, 10, 200, 200)):
                strips = module._edge_strip_rects(rect, 56)
                assert strips
                for x, y, width, height in strips:
                    assert rect[0] <= x < x + width <= rect[2]
                    assert rect[1] <= y < y + height <= rect[3]
            from PIL import Image
            from windows_mcp.desktop.overlay_bitmap import premultiplied_bgra
            assert premultiplied_bgra(Image.new("RGBA", (1, 1), (100, 50, 20, 0)), 1.) == bytes(4)
            assert premultiplied_bgra(Image.new("RGBA", (1, 1), (100, 50, 20, 255)), 1.) == bytes([20, 50, 100, 255])
        else:
            assert callable(module.ControlFromHandle)
            # events.py already instantiated its singleton on import; no Control
            # is constructed and no application/desktop element is requested.
        forbidden = [name for name in sys.modules if name.startswith((
            "windows_mcp.__main__", "windows_mcp.analytics", "posthog",
            "fastmcp", "dxcam", "windows_mcp.desktop.control",
        ))]
        assert not forbidden, forbidden
        assert set(threading.enumerate()) == before_threads
        assert not blocked, blocked
        after_gui = [gui_resources(handle, flag) for flag in (0, 1)]
        assert after_gui == before_gui, (before_gui, after_gui)
    tempfile.tempdir = previous_tempdir
    print(json.dumps({"target": target, "version": "0.9.1", "import": "OK",
                      "blocked_attempts": blocked, "process_local_effects": process_effects,
                      "shared_session_effects": shared_effects,
                      "own_gdi_user_objects_before_after": [before_gui, after_gui],
                      "new_python_threads": 0, "server_telemetry_capture_modules": forbidden}))


if __name__ == "__main__":
    main()
