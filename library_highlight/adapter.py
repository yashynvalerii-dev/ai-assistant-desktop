"""Policy around pinned upstream functions, with no GUI entry point.

Only immutable contracts are reused from the old pilot. Its Controller,
native UIA vtable and Tk renderer are never imported or called here.
"""
import importlib
import importlib.metadata
import math
import os
import sys
import time

from calculator_pilot.core import Rect, Selection, Snapshot


def _prepare_library_environment():
    if importlib.metadata.version("windows-mcp") != "0.9.1":
        raise RuntimeError("Required windows-mcp==0.9.1")
    os.environ["ANONYMIZED_TELEMETRY"] = "false"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["OTEL_SDK_DISABLED"] = "true"


def load_flash_backend():
    """Explicit library import; never start the MCP server or show anything."""
    _prepare_library_environment()
    return importlib.import_module("windows_mcp.desktop.flash_overlay")


def load_uia_backend_for_worker():
    """Call only in a fresh dedicated process before other COM imports.

    No process is started by this function. Do not call it in a Tk/UI host.
    It initializes COM/UIA but requests no desktop or application elements.
    """
    if "comtypes" in sys.modules or "windows_mcp.uia" in sys.modules:
        raise RuntimeError("UIA needs a fresh dedicated MTA process")
    _prepare_library_environment()
    sys.coinit_flags = 0  # COINIT_MULTITHREADED before comtypes import.
    return importlib.import_module("windows_mcp.uia")


class PulseSession:
    """Host must call update on every heartbeat and on each step change.

    A successful submission is not proof of visible native rendering: upstream
    show returns before its daemon thread has created the windows.
    """
    def __init__(self, selection, backend, clock=time.monotonic):
        if not isinstance(selection, Selection):
            raise TypeError("Explicit Selection required")
        self.selection, self.backend, self.clock = selection, backend, clock
        self.stopped = False
        self.fault = False
        self.binding = None
        self._pulse = None

    def _cancel(self):
        self._pulse = None
        try:
            if self.backend.cancel_active_flash(timeout=0.25) is not True:
                raise RuntimeError("Native cancellation not acknowledged")
            return True
        except Exception:
            self.fault = self.stopped = True
            return False

    def _fresh(self, captured):
        now = self.clock()
        return math.isfinite(now) and math.isfinite(captured) and 0 <= now - captured <= 0.25

    def update(self, snapshot, foreground, step=0):
        """foreground is an injected query, checked before and after submission."""
        if self.stopped:
            return False
        try:
            if type(step) is not int or step < 0:
                raise ValueError("Invalid step")
            if not isinstance(snapshot, Snapshot):
                self._cancel()
                return False
            if (snapshot.verified is not True or snapshot.hwnd != self.selection.hwnd
                    or snapshot.foreground != self.selection.hwnd
                    or foreground() != self.selection.hwnd
                    or not self._fresh(snapshot.captured)
                    or not isinstance(snapshot.window, Rect)
                    or not isinstance(snapshot.control, Rect)
                    or not snapshot.window.contains(snapshot.control)
                    or type(snapshot.dpi) is not int or not 48 <= snapshot.dpi <= 768
                    or type(snapshot.identity) is not tuple or len(snapshot.identity) != 2
                    or any(type(n) is not int or n <= 0 for n in snapshot.identity)):
                self._cancel()
                return False
            binding = snapshot.identity, snapshot.dpi
            if self.binding is not None and binding != self.binding:
                self.fault = self.stopped = True
                self._cancel()
                return False
            self.binding = binding
            pulse = step, snapshot.window, snapshot.control
            if self._pulse == pulse:
                return False  # Do not restart the same short pulse every tick.
            if (not self._cancel() or foreground() != self.selection.hwnd
                    or not self._fresh(snapshot.captured)):
                return False
            # Upstream expects an object with attributes, NOT a tuple/None.
            self.backend.show_capture_flash(snapshot.control)
            self._pulse = pulse
            if foreground() != self.selection.hwnd or not self._fresh(snapshot.captured):
                self._cancel()
                return False
            return True
        except Exception:
            self.fault = self.stopped = True
            self._cancel()
            return False

    def stop(self):
        # Always retry cancellation, even after an earlier timeout.
        self.stopped = True
        return self._cancel()


class ScopedButtons:
    """UIA traversal only under explicit HWND, with bounds, no fallback.

    Returns geometry and owner PID for the host to verify against its selected
    process identity. It never certifies ownership by itself or sends input.
    All native calls require a future separately approved runtime integration.
    """
    def __init__(self, uia, clock=time.monotonic, max_nodes=256, max_depth=12):
        self.uia, self.clock = uia, clock
        self.max_nodes, self.max_depth = max_nodes, max_depth

    def read(self, selection):
        if not isinstance(selection, Selection):
            raise TypeError("Explicit Selection required")
        deadline = self.clock() + 0.2
        root = self.uia.ControlFromHandle(selection.hwnd)
        if root is None or root.NativeWindowHandle != selection.hwnd:
            raise ValueError("UIA root mismatch")
        pending, matches, count = [(root, 0)], [], 0
        while pending:
            if self.clock() > deadline:
                raise TimeoutError("Scoped traversal expired")
            node, depth = pending.pop()
            count += 1
            if count > self.max_nodes:
                raise ValueError("Scoped traversal exceeds node limit")
            if node.ControlType == 50000 and node.AutomationId == selection.control_id:
                if node.IsOffscreen:
                    raise ValueError("Button offscreen")
                r = node.BoundingRectangle
                matches.append((Rect(r.left, r.top, r.right, r.bottom), node.ProcessId))
                if len(matches) > 1:
                    raise ValueError("Ambiguous button")
            children = node.GetChildren()
            if children and depth >= self.max_depth:
                raise ValueError("Scoped traversal exceeds depth limit")
            if len(children) + len(pending) + count > self.max_nodes:
                raise ValueError("Scoped traversal exceeds node limit")
            pending.extend((child, depth + 1) for child in children)
        if self.clock() > deadline:
            raise TimeoutError("Scoped traversal expired")
        if len(matches) != 1:
            raise ValueError("Button unavailable")
        rect, pid = matches[0]
        if type(pid) is not int or pid <= 0:
            raise ValueError("Invalid control owner")
        return rect, pid
