"""Manual lesson state, independent of Tk and the desktop."""

from .scenario import Lesson, Step


class Session:
    def __init__(self, lesson: Lesson):
        self.lesson = lesson
        self.index = 0
        self.stopped = False
        self.total_clicks = 0
        self.attempt_clicks = 0

    @property
    def step(self) -> Step:
        return self.lesson.steps[self.index]

    def _move(self, offset: int) -> bool:
        target = self.index + offset
        if self.stopped or not 0 <= target < len(self.lesson.steps):
            return False
        self.index = target
        if self.step.mode in ("show", "repeat"):
            self.attempt_clicks = 0
        return True

    def next(self) -> bool:
        return self._move(1)

    def back(self) -> bool:
        return self._move(-1)

    def click(self) -> bool:
        if self.stopped or self.step.mode != "repeat":
            return False
        self.total_clicks += 1
        self.attempt_clicks += 1
        return True

    def result(self) -> bool | None:
        if self.stopped or self.step.mode != "check":
            return None
        return self.attempt_clicks == self.step.expected_clicks

    def stop(self):
        # Terminal until the owner manually starts a new application session.
        self.stopped = True
