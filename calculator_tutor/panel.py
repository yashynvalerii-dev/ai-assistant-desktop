"""Teacher controls only; real UI constructed only by explicit run()."""
import tkinter as tk
from tkinter import ttk

from .lesson import LessonSession


class TeacherPanel:
    def __init__(self, root, client):
        self.root, self.client = root, client
        self.view = LessonSession().view()
        self.closing = self.stopped = False
        self.timer = None
        root.title('AI Tutor — урок на Калькуляторе')
        root.minsize(700, 560)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Escape>', lambda _: self.stop())
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='9 + 5: учитель показывает, вы повторяете',
                  font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='Откройте один штатный Калькулятор в обычном режиме. '
                  'Учитель не восстанавливает состояние за вас.', wraplength=650).pack(anchor='w', pady=8)
        self.title = ttk.Label(frame, font=('Segoe UI', 12, 'bold'))
        self.title.pack(anchor='w', pady=8)
        self.explanation = ttk.Label(frame, wraplength=650)
        self.explanation.pack(anchor='w', pady=8)
        self.restore = ttk.Label(frame, wraplength=650)
        self.restore.pack(anchor='w', pady=8)
        self.message = ttk.Label(frame, wraplength=650)
        self.message.pack(anchor='w', pady=12)
        self.prepared, self.practiced = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text='Исходное состояние восстановлено, я готов', variable=self.prepared,
                        command=self.refresh).pack(anchor='w')
        ttk.Checkbutton(frame, text='Я самостоятельно выполнил действие', variable=self.practiced,
                        command=self.refresh).pack(anchor='w', pady=(4, 12))
        controls = ttk.Frame(frame)
        controls.pack(fill='x')
        self.buttons = {}
        for i, (op, text) in enumerate((('bind', 'Подключить Калькулятор'), ('ready', 'Готов'),
                                       ('show', 'Показать'), ('practice', 'Практика'),
                                       ('check', 'Проверить'), ('repeat', 'Повторить показ'),
                                       ('next', 'Далее'))):
            b = ttk.Button(controls, text=text, command=lambda key=op: self.command(key))
            b.grid(row=i // 3, column=i % 3, sticky='ew', padx=3, pady=4)
            self.buttons[op] = b
        for col in range(3):
            controls.columnconfigure(col, weight=1)
        tk.Button(frame, text='СТОП', command=self.stop, background='#a51d2d', foreground='white',
                  font=('Segoe UI', 12, 'bold')).pack(anchor='e', pady=14)
        ttk.Label(frame, text='После «Показать» перейдите в Калькулятор в течение 5 секунд. '
                  'Контур длится около 3.5 с, затем учитель нажимает одну кнопку. '
                  'Практика — без автоматического ввода. Escape действует только в панели.',
                  wraplength=650).pack(anchor='w')
        self.refresh()
        self.client.start()
        self.timer = root.after(50, self.poll)

    def refresh(self):
        v, phase = self.view, self.view['phase']
        self.title.configure(text=f"{v['index'] + 1}/{v['total']} — {v['title']}")
        self.explanation.configure(text=v['explanation'])
        self.restore.configure(text='Восстановление: ' + v['restore'])
        self.message.configure(text=v['message'])
        idle = not self.stopped and not self.closing and self.client.pending is None
        enabled = {'bind': phase == 'unbound', 'ready': phase == 'restore' and self.prepared.get(),
                   'show': phase == 'ready' and self.client.allow_input,
                   'practice': phase in ('demonstrated', 'practice'), 'check': phase == 'practice',
                   'repeat': phase in ('ready', 'restore', 'demonstrated', 'practice'),
                   'next': phase == 'practice' and self.practiced.get() and v['checked'] is not False}
        for op, button in self.buttons.items():
            button.configure(state='normal' if idle and enabled[op] else 'disabled')

    def command(self, op):
        if self.stopped or self.closing or self.client.pending is not None:
            return
        confirmed = self.prepared.get() if op == 'ready' else self.practiced.get() if op == 'next' else False
        try:
            self.client.send(op, confirmed)
            if op == 'show':
                self.view['message'] = 'Перейдите в Калькулятор. Один контур, затем одно нажатие.'
            self.prepared.set(False)
            self.practiced.set(False)
        except Exception:
            self.stop()
        self.refresh()

    def poll(self):
        self.timer = None
        try:
            for message in self.client.poll():
                if self.stopped:
                    break
                self.view = message['view']
                if self.view['phase'] == 'stopped':
                    self.stop()
            if self.client.error and not self.stopped:
                self.stop()
                self.view['message'] = 'Связь с исполнителем остановлена. Действия не повторяются.'
            self.refresh()
            if self.closing and self.client.closed:
                self.root.destroy()
                return
            self.timer = self.root.after(50, self.poll)
        except Exception:
            self.stop()
            self.closing = True
            if self.client.closed:
                self.root.destroy()
            else:
                self.timer = self.root.after(50, self.poll)

    def stop(self):
        if not self.stopped:
            self.stopped = True
            self.client.stop()
            self.view['phase'] = 'stopped'
            self.view['message'] = 'Остановлено. Подсветка отменяется, новых нажатий не будет.'
        self.refresh()

    def close(self):
        self.closing = True
        self.stop()


def run(client):
    root = tk.Tk()
    try:
        TeacherPanel(root, client)
        root.mainloop()
    finally:
        client.stop()
        # If Tk construction/mainloop failed, still reap only our own worker.
        if client.process is not None:
            try:
                client.process.wait(timeout=1.5)
            except Exception:
                if client.process.poll() is None:
                    client.process.terminate()
                    client.process.wait(timeout=2)
        try:
            root.destroy()
        except tk.TclError:
            pass
    return 0
