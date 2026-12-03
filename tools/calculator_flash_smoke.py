"""One explicitly approved Calculator-only flash, never a general GUI runner.

No input injection, screenshots, MCP server, Desktop UIA or old native renderer.
Parent has a hard process deadline; Escape is only polled while Calculator is
foreground. Raw HWND/PID/paths stay in the private run directory, never stdout.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time


def error_code(error):
    value = str(error)
    return value if re.fullmatch(r"[A-Z_]{1,64}", value) else type(error).__name__.upper()


def expected_cancellation(code, reason=None):
    expected = {'MANUAL_ESCAPE_STOP', 'EXTERNAL_STOP', 'FOREGROUND_CHANGED',
                'WINDOW_GEOMETRY_OR_IDENTITY_CHANGED', 'WINDOW_BINDING_INVALID'}
    return code in expected or code == 'STOP_REQUESTED' and reason in expected


def find_calculator(gui):
    matches = {}
    for title in ("Калькулятор", "Calculator", "Calculatrice"):
        for cls in ("ApplicationFrameWindow", "CalcFrame", "Windows.UI.Core.CoreWindow"):
            after = 0
            for _ in range(3):
                hwnd = gui.FindWindowEx(0, after, cls, title)
                if not hwnd:
                    break
                matches[hwnd] = title
                after = hwnd
    if len(matches) != 1:
        raise ValueError("CALCULATOR_MISSING_OR_AMBIGUOUS")
    return next(iter(matches.items()))


def find_digit(uia, hwnd, clock=time.monotonic):
    root = uia.ControlFromHandle(hwnd)
    if root is None or root.NativeWindowHandle != hwnd:
        raise ValueError("UIA_ROOT_MISMATCH")
    pending, count, deadline = [(root, 0)], 0, clock() + 0.5
    while pending:
        if clock() > deadline:
            raise TimeoutError("DIGIT_DISCOVERY_TIMEOUT")
        item, depth = pending.pop()
        count += 1
        if count > 256:
            raise ValueError("DIGIT_DISCOVERY_NODE_LIMIT")
        if (item.ControlType == 50000 and re.fullmatch(r"num[0-9]Button", item.AutomationId)
                and not item.IsOffscreen):
            return item.AutomationId
        children = item.GetChildren()
        if (children and depth >= 12) or len(children) + len(pending) + count > 256:
            raise ValueError("DIGIT_DISCOVERY_TREE_LIMIT")
        pending.extend((child, depth + 1) for child in children)
    raise ValueError("DIGIT_UNAVAILABLE")


def worker(package, run_dir):
    # All optional imports are inside the approved worker, never on module import.
    import ctypes as C
    import logging
    import psutil
    import win32api as api
    import win32gui as gui
    import win32process as process

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from calculator_pilot.core import Rect, Selection, Snapshot
    from library_highlight.adapter import (PulseSession, ScopedButtons,
                                           load_flash_backend, load_uia_backend_for_worker)

    os.environ["WINDOWS_MCP_UIA_CONNECTION_TIMEOUT_MS"] = "200"
    os.environ["WINDOWS_MCP_UIA_TRANSACTION_TIMEOUT_MS"] = "200"
    os.environ.pop("WINDOWS_MCP_DISABLE_FLASH", None)
    uia = load_uia_backend_for_worker()
    flash = load_flash_backend()
    forbidden = [m for m in sys.modules if m.startswith((
        "windows_mcp.__main__", "windows_mcp.analytics", "posthog", "fastmcp", "dxcam",
        "calculator_pilot.native", "calculator_pilot.overlay",
    ))]
    if forbidden:
        raise RuntimeError("FORBIDDEN_IMPORT")
    hwnd, title = find_calculator(gui)
    control_id = find_digit(uia, hwnd)
    selection = Selection(hwnd, title, control_id)
    reader = ScopedButtons(uia)
    package_root = Path(package["InstallLocation"]).resolve()
    frame_host = (Path(os.environ["WINDIR"]) / "System32" / "ApplicationFrameHost.exe").resolve()

    dpi_fn = C.windll.user32.GetDpiForWindow
    dpi_fn.argtypes, dpi_fn.restype = [C.c_void_p], C.c_uint

    def owner(pid, calculator_only=False):
        p = psutil.Process(pid)
        path = Path(p.exe()).resolve()
        calculator = (path.name.lower() in {"calculatorapp.exe", "calculator.exe"}
                      and path.is_relative_to(package_root))
        if not calculator and (calculator_only or path != frame_host):
            raise ValueError("PROCESS_OWNER_MISMATCH")
        return pid, round(p.create_time() * 10_000_000)

    def window_info():
        if (not gui.IsWindow(hwnd) or gui.GetAncestor(hwnd, 2) != hwnd
                or not gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd)
                or gui.GetWindowText(hwnd) != title):
            raise ValueError("WINDOW_BINDING_INVALID")
        identity = owner(process.GetWindowThreadProcessId(hwnd)[1])
        window = Rect(*gui.GetWindowRect(hwnd))
        monitor = api.GetMonitorInfo(api.MonitorFromRect(window.values, 0))["Monitor"]
        if not Rect(*monitor).contains(window):
            raise ValueError("MULTIMONITOR_WINDOW_REJECTED")
        dpi = int(dpi_fn(hwnd))
        if not 48 <= dpi <= 768:
            raise ValueError("WINDOW_DPI_INVALID")
        return identity, window, dpi

    binding, expected_window, expected_dpi = window_info()
    control, button_pid = reader.read(selection)
    button_identity = owner(button_pid, calculator_only=True)
    if not expected_window.contains(control):
        raise ValueError("CONTROL_OUTSIDE_WINDOW")
    if gui.GetForegroundWindow() != hwnd:
        raise ValueError("CALCULATOR_NOT_FOREGROUND")

    stop = threading.Event()
    state_lock = threading.RLock()
    state = {"captured": time.monotonic(), "reason": None}
    result = {"python": sys.version.split()[0], "windows_mcp": "0.9.1",
              "control_id": control_id, "dpi": expected_dpi,
              "owner_verified": True, "contained": True, "submissions": 0,
              "created": [], "positive_opacity_frames": 0, "upload_calls": 0,
              "errors": [], "cancel_ack": False}
    private = {"calculator_hwnd": hwnd, "worker_pid": os.getpid(), "created_hwnds": []}

    def save():
        # A separate public summary has no handles, identities, paths or RECTs.
        (run_dir / "result.json").write_text(json.dumps(result), encoding="utf-8")
        (run_dir / "private.json").write_text(json.dumps(private), encoding="utf-8")

    def halt(reason, error=False):
        with state_lock:
            if state["reason"] is None:
                state["reason"] = reason
            if error and reason not in result["errors"]:
                result["errors"].append(reason)
            stop.set()
        flash.cancel_active_flash(timeout=0.1)

    def guard():
        if stop.is_set():
            raise RuntimeError("STOP_REQUESTED")
        if gui.GetForegroundWindow() != hwnd:
            raise RuntimeError("FOREGROUND_CHANGED")
        if window_info() != (binding, expected_window, expected_dpi):
            raise RuntimeError("WINDOW_GEOMETRY_OR_IDENTITY_CHANGED")
        if time.monotonic() - state["captured"] > 0.25:
            raise RuntimeError("SNAPSHOT_EXPIRED")
        if api.GetAsyncKeyState(0x1B) & 0x8000:
            raise RuntimeError("MANUAL_ESCAPE_STOP")
        if (run_dir / "stop.request").exists():
            raise RuntimeError("EXTERNAL_STOP")

    class CaptureErrors(logging.Handler):
        def emit(self, record):
            if record.exc_info:
                code = error_code(record.exc_info[1])
                if expected_cancellation(code, state['reason']):
                    halt(state['reason'] or code)
                else:
                    halt("UPSTREAM_RENDER_ERROR", error=True)

    handler = CaptureErrors()
    flash.logger.setLevel(logging.DEBUG)
    flash.logger.addHandler(handler)
    original_create = flash._create_layered_window
    original_upload = flash._push_bitmap
    original_opacity = flash._set_window_opacity
    classes = []
    class_info = C.WinDLL("user32", use_last_error=True).GetClassInfoExW
    class_info.argtypes = [C.c_void_p, C.c_wchar_p, C.POINTER(flash._WNDCLASSEX)]
    class_info.restype = C.c_int

    def observe_create(class_name, x, y, width, height):
        handle, instance = original_create(class_name, x, y, width, height)
        private["created_hwnds"].append(handle)
        classes.append((class_name, instance))
        # Record failure here, raise in upload only after upstream owns the HWND
        # in its cleanup list. Do not orphan a handle by raising before return.
        try:
            flags = gui.GetWindowLong(handle, -20)
            required = 0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000
            actual = Rect(*gui.GetWindowRect(handle))
            if flags & required != required or actual != Rect(x, y, x + width, y + height):
                raise ValueError("LAYER_STYLES_OR_RECT_INVALID")
            if not control.contains(actual):
                raise ValueError("LAYER_OUTSIDE_CONTROL")
            result["created"].append({"styles_verified": True, "contained": True})
        except Exception:
            result["errors"].append("NATIVE_LAYER_VALIDATION_FAILED")
        save()
        return handle, instance

    def observe_upload(*args, **kwargs):
        if result["errors"]:
            raise RuntimeError("NATIVE_LAYER_VALIDATION_FAILED")
        guard()
        original_upload(*args, **kwargs)
        result["upload_calls"] += 1

    def observe_opacity(handle, opacity):
        if opacity > 0:
            guard()
        original_opacity(handle, opacity)
        if opacity > 0:
            if not gui.IsWindowVisible(handle):
                raise RuntimeError("FLASH_WINDOW_NOT_VISIBLE")
            result["positive_opacity_frames"] += 1

    flash._create_layered_window = observe_create
    flash._push_bitmap = observe_upload
    flash._set_window_opacity = observe_opacity

    class Backend:
        def cancel_active_flash(self, timeout):
            return flash.cancel_active_flash(timeout)

        def show_capture_flash(self, rect):
            with state_lock:
                guard()
                if result["submissions"] != 0 or rect != control:
                    raise RuntimeError("ONLY_ONE_EXPLICIT_CONTROL_FLASH_ALLOWED")
                result["submissions"] += 1
                flash.show_capture_flash(rect)

    session = PulseSession(selection, Backend())
    resources = lambda: [process.GetGuiResources(api.GetCurrentProcess(), f) for f in (0, 1)]
    before = resources()
    monitor_done = threading.Event()

    def monitor():
        try:
            for _ in range(150):  # <=4.5s, never unbounded polling.
                if monitor_done.wait(0.03) or stop.is_set():
                    return
                guard()
            halt("HARD_FLASH_DEADLINE", error=True)
        except Exception as e:
            code = error_code(e)
            halt(code, error=not expected_cancellation(code, state['reason']))

    monitor_thread = threading.Thread(target=monitor, name="calculator-flash-guard", daemon=True)
    flash_threads = []
    try:
        # Repeat scope/ownership validation immediately before the single show.
        fresh_control, fresh_pid = reader.read(selection)
        if fresh_control != control or owner(fresh_pid, True) != button_identity:
            raise RuntimeError("BUTTON_IDENTITY_OR_GEOMETRY_CHANGED")
        state["captured"] = time.monotonic()
        snapshot = Snapshot(hwnd, binding, expected_window, control, True,
                            gui.GetForegroundWindow(), expected_dpi, state["captured"])
        monitor_thread.start()
        if not session.update(snapshot, gui.GetForegroundWindow):
            raise RuntimeError("SINGLE_SUBMISSION_REJECTED")
        with flash._lock:
            overlays = list(flash._all_overlays)
        flash_threads = [o.thread for o in overlays if o.thread is not None]
        for _ in range(90):  # <=4.5s; fresh UIA observations during the one pulse.
            if stop.is_set():
                break
            with flash._lock:
                active = bool(flash._all_overlays)
            if not active:
                state["reason"] = "NATURAL_COMPLETION"
                break
            fresh_control, fresh_pid = reader.read(selection)
            if fresh_control != control or owner(fresh_pid, True) != button_identity:
                raise RuntimeError("BUTTON_IDENTITY_OR_GEOMETRY_CHANGED")
            state["captured"] = time.monotonic()
            guard()
            time.sleep(0.05)
        else:
            raise TimeoutError("FLASH_COMPLETION_TIMEOUT")
    except BaseException as e:
        code = error_code(e)
        halt(code, error=not expected_cancellation(code, state['reason']))
    finally:
        monitor_done.set()
        result["cancel_ack"] = session.stop()
        monitor_thread.join(timeout=0.5) if monitor_thread.ident is not None else None
        for t in flash_threads:
            t.join(timeout=0.5)
        result["stop_reason"] = state["reason"]
        result["remaining_own_windows"] = sum(bool(gui.IsWindow(h)) for h in private["created_hwnds"])
        result["remaining_flash_threads"] = sum(t.is_alive() for t in flash_threads)
        result["guard_stopped"] = not monitor_thread.is_alive()
        result["gui_resources_before_after"] = [before, resources()]
        result["active_overlays_remaining"] = len(flash._all_overlays)
        class_errors = 0
        for class_name, instance in classes:
            wc = flash._WNDCLASSEX()
            wc.cbSize = C.sizeof(wc)
            C.set_last_error(0)
            found = class_info(instance, class_name, C.byref(wc))
            if found or C.get_last_error() != 1411:  # ERROR_CLASS_DOES_NOT_EXIST
                class_errors += 1
        result["native_classes_cleanup_errors"] = class_errors
        result["calculator_left_open"] = bool(gui.IsWindow(hwnd))
        if (not result["cancel_ack"] or result["remaining_own_windows"]
                or result["remaining_flash_threads"] or not result["guard_stopped"]
                or result["active_overlays_remaining"] or class_errors or before != resources()):
            result["errors"].append("CLEANUP_NOT_CONFIRMED")
        if (result["submissions"] == 1 and not result["positive_opacity_frames"]
                and state['reason'] == 'NATURAL_COMPLETION'):
            result["errors"].append("NO_POSITIVE_OPACITY_FRAME")
        save()
        flash.logger.removeHandler(handler)
    return 2 if result["errors"] else 0


def supervise(package_path, run_dir):
    package = json.loads(package_path.read_text(encoding="utf-8-sig"))
    if package.get("Name") != "Microsoft.WindowsCalculator" or not package.get("InstallLocation"):
        raise ValueError("Official Calculator package manifest required")
    run_dir.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, "-B", str(Path(__file__).resolve()),
               "--approved-single-flash", "--worker", "--package-file", str(package_path),
               "--run-dir", str(run_dir)]
    with (run_dir / "worker.log").open("w", encoding="utf-8") as log:
        child = subprocess.Popen(command, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        forced = False
        try:
            child.wait(timeout=15)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            (run_dir / "stop.request").touch()
            try:
                child.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                forced = True
                child.terminate()  # Only this directly owned diagnostic worker.
                child.wait(timeout=2)
    result_file = run_dir / "result.json"
    result = json.loads(result_file.read_text()) if result_file.exists() else {
        "errors": ["WORKER_FAILED_BEFORE_FLASH"], "submissions": 0}
    result["worker_exit"] = child.returncode
    result["worker_forced_stop"] = forced
    result["worker_finished"] = child.poll() is not None
    private_file = run_dir / "private.json"
    if private_file.exists():
        import win32gui
        private = json.loads(private_file.read_text())
        result["native_windows_after_worker_exit"] = sum(
            bool(win32gui.IsWindow(h)) for h in private["created_hwnds"])
        result["calculator_left_open"] = bool(win32gui.IsWindow(private["calculator_hwnd"]))
    (run_dir / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result), flush=True)
    return 0 if child.returncode == 0 and not result["errors"] else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description="Explicitly authorized one-flash diagnostic only")
    parser.add_argument("--approved-single-flash", action="store_true", required=True)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--package-file", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if sys.version_info[:3] != (3, 14, 10):
        raise RuntimeError("Python 3.14.10 required")
    for key, value in {"ANONYMIZED_TELEMETRY": "false", "DO_NOT_TRACK": "1",
                       "OTEL_SDK_DISABLED": "true"}.items():
        os.environ[key] = value
    if args.worker:
        try:
            return worker(json.loads(args.package_file.read_text(encoding="utf-8-sig")), args.run_dir)
        except BaseException as e:
            if not (args.run_dir / "result.json").exists():
                (args.run_dir / "result.json").write_text(json.dumps({
                    "errors": [error_code(e)], "submissions": 0, "phase": "preflight"}), encoding="utf-8")
            raise
    return supervise(args.package_file.resolve(), args.run_dir.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
