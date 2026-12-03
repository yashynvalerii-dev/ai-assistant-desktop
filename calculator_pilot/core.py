from dataclasses import dataclass
import time
import unicodedata

CONTROL_IDS = frozenset([f"num{i}Button" for i in range(10)] + ["equalButton", "plusButton"])


@dataclass(frozen=True)
class Selection:
    hwnd: int
    title: str
    control_id: str

    def __post_init__(self):
        if type(self.hwnd) is not int or not 0 < self.hwnd < 2**64:
            raise ValueError("Нужен положительный HWND, явно выбранный пользователем.")
        if (type(self.title) is not str or not 1 <= len(self.title) <= 120
                or not self.title.strip() or any(unicodedata.category(c).startswith("C") for c in self.title)):
            raise ValueError("Нужен точный подтверждённый заголовок Calculator.")
        if type(self.control_id) is not str or self.control_id not in CONTROL_IDS:
            raise ValueError("Допустим только известный ID кнопки Calculator.")


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    def __post_init__(self):
        if any(type(n) is not int or abs(n) > 1_000_000 for n in self.values):
            raise ValueError("Некорректные физические координаты.")
        if not (0 < self.width <= 16384 and 0 < self.height <= 16384):
            raise ValueError("Пустая или чрезмерная геометрия.")

    @property
    def values(self):
        return self.left, self.top, self.right, self.bottom

    @property
    def width(self):
        return self.right - self.left

    @property
    def height(self):
        return self.bottom - self.top

    def contains(self, other):
        return (self.left <= other.left < other.right <= self.right
                and self.top <= other.top < other.bottom <= self.bottom)


@dataclass(frozen=True)
class Snapshot:
    hwnd: int
    identity: tuple[int, int]  # Root PID and process creation FILETIME, never logged.
    window: Rect
    control: Rect
    verified: bool
    foreground: int
    dpi: int
    captured: float


class Controller:
    def __init__(self, selection, view, clock=time.monotonic):
        self.selection, self.view, self.clock = selection, view, clock
        self.stopped = False
        self.fault = False
        self.binding = None

    def update(self, snapshot, current_foreground):
        try:
            self.view.hide()  # Never retain an old drawing on failure/staleness.
        except Exception:
            self.fault = True
            self.stop()
            return False
        if self.stopped or self.fault or snapshot is None:
            return False
        try:
            if (not snapshot.verified or snapshot.hwnd != self.selection.hwnd
                    or snapshot.foreground != self.selection.hwnd
                    or current_foreground != self.selection.hwnd
                    or not 0 <= self.clock() - snapshot.captured <= 0.25
                    or not snapshot.window.contains(snapshot.control)
                    or not 48 <= snapshot.dpi <= 768):
                return False
            binding = snapshot.identity, snapshot.dpi
            if self.binding is None:
                self.binding = binding
            elif binding != self.binding:
                self.fault = True
                return False
            w, c = snapshot.window, snapshot.control
            self.view.show(w, (c.left - w.left, c.top - w.top,
                               c.right - w.left, c.bottom - w.top))
            return True
        except Exception:
            self.fault = True
            self.view.hide()
            return False

    def stop(self):
        if not self.stopped:
            self.stopped = True
            try:
                self.view.hide()
            finally:
                self.view.close()
