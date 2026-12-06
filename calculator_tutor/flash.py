"""Only public Windows-MCP show/cancel. No upstream internals or patching."""
import math
import threading


class FlashLease:
    def __init__(self, backend, duration=3.5, timer_factory=threading.Timer):
        if type(duration) not in (int, float) or not math.isfinite(duration) or not 0 < duration <= 3.5:
            raise ValueError('FLASH_DURATION_OUT_OF_RANGE')
        self.backend, self.duration, self.timer_factory = backend, duration, timer_factory
        self.lock = threading.RLock()
        self.timer = None
        self.started = self.closed = False
        self.ack = None
        self.done = threading.Event()

    def start(self, rect):
        from calculator_pilot.core import Rect
        if not isinstance(rect, Rect):
            raise ValueError('EXPLICIT_RECT_REQUIRED')
        with self.lock:
            if self.started or self.closed:
                raise RuntimeError('FLASH_ALREADY_USED')
            self.started = True
            try:
                self.backend.show_capture_flash(rect)
                self.timer = self.timer_factory(self.duration, self.cancel)
                self.timer.daemon = True
                self.timer.start()
            except BaseException:
                self.cancel()
                raise

    def cancel(self):
        with self.lock:
            if self.closed:
                return self.ack
            self.closed = True
            if self.timer is not None:
                self.timer.cancel()
            try:
                self.ack = self.backend.cancel_active_flash(timeout=0.25) is True
            except Exception:
                self.ack = False
            self.done.set()
            return self.ack
