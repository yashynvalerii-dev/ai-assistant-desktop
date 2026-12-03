"""Explicit GUI entry. Never imported by tests to open a real window."""
import ctypes as C
import queue
import threading
import tkinter as tk
from tkinter import ttk

from .core import Controller
from .native import DWORD, P, Reader, Win32, checked

STYLES = 0x80000 | 0x20 | 0x8000000 | 0x80
KEY = 0x030201  # COLORREF for #010203


class Layer:
    def __init__(self, root, native, selection):
        self.native, self.selection, self.closed = native, selection, False
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        try:
            self.window.overrideredirect(True)
            self.canvas = tk.Canvas(self.window, bg="#010203", highlightthickness=0, borderwidth=0)
            self.canvas.pack(fill="both", expand=True)
            self.window.update_idletasks()
            self.hwnd = checked(native.u.GetAncestor(self.window.winfo_id(), 2))
            C.set_last_error(0)
            old = native.u.GetWindowLongPtrW(self.hwnd, -20)
            if old == 0 and C.get_last_error():
                raise OSError("Cannot read overlay styles")
            C.set_last_error(0)
            previous = native.u.SetWindowLongPtrW(self.hwnd, -20, old | STYLES)
            if previous == 0 and C.get_last_error():
                raise OSError("Cannot configure click-through")
            checked(native.u.SetLayeredWindowAttributes(self.hwnd, KEY, 255, 1))
            self.verify()
        except Exception:
            self.window.destroy()
            self.closed = True
            raise

    def verify(self):
        styles = self.native.u.GetWindowLongPtrW(self.hwnd, -20)
        color, alpha, flags = DWORD(), C.c_ubyte(), DWORD()
        checked(self.native.u.GetLayeredWindowAttributes(self.hwnd, C.byref(color), C.byref(alpha), C.byref(flags)))
        if styles & STYLES != STYLES or color.value != KEY or not flags.value & 1:
            raise OSError("Transparency/click-through not confirmed")

    def hide(self):
        if not self.closed:
            self.native.u.ShowWindow(self.hwnd, 0)
            self.canvas.delete("all")
            if self.native.u.IsWindowVisible(self.hwnd):
                self.close()
                raise OSError("Cannot hide overlay")

    def show(self, window, control):
        if self.closed:
            raise OSError("Overlay closed")
        self.verify()
        checked(self.native.u.SetWindowPos(self.hwnd, P(-1), window.left, window.top,
                                          window.width, window.height, 0x10))
        self.canvas.configure(width=window.width, height=window.height)
        self.window.update_idletasks()
        if self.native.rect(self.hwnd) != window:
            raise ValueError("Overlay geometry does not match selected window")
        x1, y1, x2, y2 = control
        if x2 - x1 <= 8 or y2 - y1 <= 8:
            raise ValueError("Control too small to highlight safely")
        self.canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 3, outline="#ff2277", width=3)
        self.canvas.create_text((x1 + x2) / 2, max(14, y1 - 14),
                                text="Учебная кнопка Calculator", fill="#ff2277",
                                width=max(1, window.width - 16), font=("Segoe UI", 11, "bold"))
        if self.native.foreground() != self.selection.hwnd:
            raise ValueError("Selected window is no longer active")
        checked(self.native.u.SetWindowPos(self.hwnd, P(-1), window.left, window.top,
                                          window.width, window.height, 0x10 | 0x40))
        if self.native.foreground() != self.selection.hwnd:
            self.hide()
            raise ValueError("Focus changed while showing overlay")

    def close(self):
        if not self.closed:
            self.closed = True
            self.window.destroy()


def run(selection):
    native = Win32()
    native.enable_dpi()  # Before Tk; fail rather than silently accepting wrong DPI.
    root = tk.Tk()
    root.withdraw()
    stop_event, results = threading.Event(), queue.Queue(maxsize=1)
    layer = None
    timer = None
    stopped = False

    def publish(value):
        try:
            results.get_nowait()
        except queue.Empty:
            pass
        results.put_nowait(value)

    def observe():
        reader = None
        try:
            reader = Reader(selection, native)
            while not stop_event.is_set():
                publish(reader.snapshot())
                stop_event.wait(0.08)
        except Exception:
            publish(None)  # No private titles, values or process paths in errors.
        finally:
            if reader is not None:
                reader.close()

    try:
        layer = Layer(root, native, selection)
        controller = Controller(selection, layer)
        root.title("Calculator pilot — Стоп")
        status = ttk.Label(root, text="Вручную активируйте выбранный Calculator.", padding=16)
        status.pack()

        def stop():
            nonlocal stopped, timer
            if stopped:
                return
            stopped = True
            stop_event.set()
            if timer is not None:
                root.after_cancel(timer)
                timer = None
            try:
                controller.stop()
            finally:
                root.destroy()

        def tick():
            nonlocal timer
            if stopped:
                return
            try:
                snapshot = results.get_nowait()
            except queue.Empty:
                snapshot = None
            shown = controller.update(snapshot, native.foreground())
            status.configure(text=("Подсветка активна. Нажимает только пользователь." if shown else
                                   "Пауза: окно/кнопка/геометрия не подтверждены или нет фокуса."))
            timer = root.after(100, tick)

        ttk.Button(root, text="Стоп и закрыть", command=stop).pack(pady=(0, 16))
        root.protocol("WM_DELETE_WINDOW", stop)
        root.bind("<Escape>", lambda _event: stop())
        # A provider may block COM. It cannot block Tk's Stop; this daemon has no
        # child process and cannot keep the interpreter alive after root closes.
        threading.Thread(target=observe, daemon=True, name="calculator-uia-reader").start()
        root.deiconify()
        timer = root.after(100, tick)
        root.mainloop()
    finally:
        stop_event.set()
        if layer is not None:
            layer.close()
        try:
            root.destroy()
        except tk.TclError:
            pass
    return 0
