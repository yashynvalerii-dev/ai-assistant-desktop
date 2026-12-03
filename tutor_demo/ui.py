"""An ordinary Tk window; all drawing is confined to its own Canvas."""

import tkinter as tk
from tkinter import ttk

from .scenario import Lesson
from .session import Session

MODE_LABELS = {"show": "Покажи", "repeat": "Повтори", "check": "Проверь"}


class TrainingWindow:
    def __init__(self, root: tk.Tk, lesson: Lesson):
        self.root = root
        self.session = Session(lesson)
        self.closed = False
        root.title("AI Tutor — безопасный учебный стенд")
        root.minsize(680, 560)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _event: self.stop())

        panel = ttk.Frame(root, padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=lesson.title, wraplength=620, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(panel, text="Только это тестовое окно. Кнопку нажимает пользователь.",
                  wraplength=620).pack(anchor="w", pady=(6, 12))
        self.heading = ttk.Label(panel, font=("Segoe UI", 12, "bold"))
        self.heading.pack(anchor="w")
        self.instruction = ttk.Label(panel, wraplength=620)
        self.instruction.pack(anchor="w", pady=8)

        self.canvas = tk.Canvas(panel, background="#f4f6fb", height=240, highlightthickness=1)
        self.canvas.pack(fill="both", expand=True)
        self.practice = tk.Button(self.canvas, text="Учебная кнопка", command=self.click,
                                  font=("Segoe UI", 12), padx=16, pady=12)
        self.target = self.canvas.create_window(0, 0, window=self.practice)
        self.canvas.bind("<Configure>", self.layout)
        self.practice.bind("<Configure>", lambda _event: self.draw_hint())

        self.counter = ttk.Label(panel)
        self.counter.pack(anchor="w", pady=(10, 4))
        self.feedback = ttk.Label(panel, wraplength=620)
        self.feedback.pack(anchor="w", pady=(0, 10))
        controls = ttk.Frame(panel)
        controls.pack(fill="x")
        self.previous = ttk.Button(controls, text="Назад", command=self.back)
        self.previous.pack(side="left")
        self.forward = ttk.Button(controls, text="Далее", command=self.next)
        self.forward.pack(side="left", padx=8)
        self.stop_button = tk.Button(controls, text="Стоп", command=self.stop,
                                     background="#a51d2d", foreground="white", padx=16)
        self.stop_button.pack(side="right")
        ttk.Label(panel, text="Escape действует только в этом окне. Закрытие окна завершает стенд.",
                  wraplength=620).pack(anchor="w", pady=(10, 0))
        self.refresh()

    def layout(self, event):
        if not self.closed:
            self.canvas.coords(self.target, event.width / 2, event.height / 2)
            self.draw_hint()

    def draw_hint(self):
        if self.closed:
            return
        self.canvas.delete("hint")
        hint = self.session.step.hint
        bounds = self.canvas.bbox(self.target)
        if self.session.stopped or hint is None or bounds is None:
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        x1, y1, x2, y2 = bounds
        pad = hint.padding
        x1, y1 = max(4, x1 - pad), max(24, y1 - pad)
        x2, y2 = min(width - 4, x2 + pad), min(height - 4, y2 + pad)
        if x1 >= x2 or y1 >= y2:
            return
        draw = self.canvas.create_oval if hint.shape == "ring" else self.canvas.create_rectangle
        draw(x1, y1, x2, y2, outline=hint.color, width=3, tags="hint")
        self.canvas.create_text((x1 + x2) / 2, max(12, y1 - 14), text=hint.label,
                                fill=hint.color, width=max(1, width - 16), tags="hint")

    def refresh(self):
        if self.closed:
            return
        state = self.session
        self.counter.configure(text=f"Всего нажатий: {state.total_clicks}. В текущей попытке: {state.attempt_clicks}.")
        self.previous.configure(state="normal" if not state.stopped and state.index > 0 else "disabled")
        self.forward.configure(state="normal" if not state.stopped and state.index < 2 else "disabled")
        self.practice.configure(state="normal" if not state.stopped and state.step.mode == "repeat" else "disabled")
        if state.stopped:
            self.heading.configure(text="Остановлено")
            self.instruction.configure(text="Подсказка очищена. Для нового урока закройте и вручную запустите стенд заново.")
            self.feedback.configure(text="Переходы и учебная кнопка отключены.")
        else:
            self.heading.configure(text=f"{state.index + 1}/3 — {MODE_LABELS[state.step.mode]}")
            self.instruction.configure(text=state.step.text)
            result = state.result()
            message = "Переходите между шагами вручную кнопками «Далее» и «Назад»."
            if result is not None:
                message = ("Готово: число нажатий совпало с заданием." if result else
                           f"Пока не совпало: нужно {state.step.expected_clicks}, получено {state.attempt_clicks}. «Назад» начнёт новую попытку.")
            self.feedback.configure(text=message)
        self.draw_hint()

    def click(self):
        self.session.click()
        self.refresh()

    def next(self):
        self.session.next()
        self.refresh()

    def back(self):
        self.session.back()
        self.refresh()

    def stop(self):
        if not self.closed:
            self.session.stop()
            self.refresh()

    def close(self):
        if self.closed:
            return
        self.stop()
        self.canvas.delete("all")
        self.closed = True
        self.root.destroy()


def run(lesson: Lesson):
    root = tk.Tk()
    try:
        TrainingWindow(root, lesson)
        root.mainloop()
    finally:
        # Also clean up if constructing the view or its mainloop raises.
        try:
            root.destroy()
        except tk.TclError:
            pass
    return 0
