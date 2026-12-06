"""Teacher controls only; real UI constructed only by explicit run()."""
import tkinter as tk
from tkinter import ttk

from .lesson import LessonSession, STEPS


def visible_actions(phase, checked=None, check_attempted=False):
    if phase == 'practice':
        if checked is True or checked is None and check_attempted:
            return ('next', 'repeat')
        if checked is False:
            return ('practice', 'repeat')
        return ('check', 'repeat')
    return {'unbound':('bind',), 'restore':('ready',), 'ready':('show',),
            'demonstrated':('practice','repeat'), 'complete':('close',), 'stopped':('close',)}.get(phase, ())


def progress_text(view, completed, skipped):
    verified = sum(value is True for value in completed.values())
    lines = [f'Прогресс этого прохода: {len(completed)}/5; проверено: {verified}/5']
    for index, step in enumerate(STEPS):
        if index in completed:
            status = '✓ Результат проверен' if completed[index] else 'Пройдено без подтверждённого результата'
        elif index == view['index']:
            status = '→ Сейчас' if view['phase'] not in ('complete','stopped') else view['message'].split('.')[0]
        elif index in skipped:
            status = 'Вне этого прохода'
        else:
            status = 'Впереди'
        lines.append(f'{index+1}. {step.label} — {status}')
    return '\n'.join(lines)


class TeacherPanel:
    def __init__(self, root, client):
        self.root, self.client = root, client
        self.view = LessonSession(client.start_step-1).view()
        self.closing = self.stopped = False
        self.timer = None
        self.pending_op = None
        self.demo_pending = False
        self.check_attempted = False
        self.completed = {}
        self.skipped = set(range(client.start_step-1))
        root.title('AI Tutor — урок на Калькуляторе')
        # Keep the teacher visible without reactivating it on focus changes.
        # Standard window decorations retain the ordinary Minimize button.
        root.attributes('-topmost', True)
        root.minsize(700, 660)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Escape>', lambda _: self.stop())
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='9 + 5: учитель показывает, вы повторяете',
                  font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='Откройте один штатный Калькулятор в обычном режиме. '
                  'Учитель не восстанавливает состояние за вас.', wraplength=650).pack(anchor='w', pady=8)
        self.progress = ttk.Label(frame, wraplength=650)
        self.progress.pack(anchor='w', pady=6)
        self.title = ttk.Label(frame, font=('Segoe UI', 12, 'bold'))
        self.title.pack(anchor='w', pady=8)
        self.phase_label = ttk.Label(frame, font=('Segoe UI', 11, 'bold'), wraplength=650)
        self.phase_label.pack(anchor='w', pady=4)
        self.explanation = ttk.Label(frame, wraplength=650)
        self.explanation.pack(anchor='w', pady=8)
        self.restore = ttk.Label(frame, wraplength=650)
        self.restore.pack(anchor='w', pady=8)
        self.message = ttk.Label(frame, wraplength=650)
        self.message.pack(anchor='w', pady=12)
        controls = ttk.Frame(frame)
        self.controls = controls
        controls.pack(fill='x')
        self.buttons = {}
        for i, (op, text) in enumerate((('bind', 'Подключить Калькулятор'), ('ready', 'Готов'),
                                       ('show', 'Показать'), ('practice', 'Практика'),
                                       ('check', 'Проверить'), ('repeat', 'Повторить показ'),
                                       ('next', 'Далее'))):
            b = ttk.Button(controls, text=text, command=lambda key=op: self.command(key))
            b.grid(row=i // 3, column=i % 3, sticky='ew', padx=3, pady=4)
            self.buttons[op] = b
        self.buttons['close'] = ttk.Button(controls, text='Закрыть', command=self.close)
        for col in range(3):
            controls.columnconfigure(col, weight=1)
        tk.Button(frame, text='СТОП', command=self.stop, background='#a51d2d', foreground='white',
                  font=('Segoe UI', 12, 'bold')).pack(anchor='e', pady=14)
        ttk.Label(frame, text='«Готов — показать» активирует выбранный Калькулятор, если Windows разрешит. '
                  'Контур длится около 3.5 с, затем учитель нажимает одну кнопку. '
                  'Держите Калькулятор активным до сигнала завершения. '
                  'Практика — без автоматического ввода. Escape действует только в панели.',
                  wraplength=650).pack(anchor='w')
        self.refresh()
        self.client.start()
        self.timer = root.after(50, self.poll)

    def refresh(self):
        v, phase = self.view, self.view['phase']
        busy = self.client.pending is not None
        self.progress.configure(text=progress_text(v, self.completed, self.skipped))
        self.title.configure(text=f"{v['index'] + 1}/{v['total']} — {v['title']}")
        labels = {'unbound':'Подключение', 'restore':'Подготовка: восстановите состояние по инструкции',
                  'ready':'Готово к показу', 'showing':'Показ', 'demonstrated':'Понятно, как выполнить этот шаг?',
                  'practice':'Самостоятельная практика — восстановите состояние, выполните действие и проверьте результат',
                  'complete':'Урок завершён', 'stopped':'Остановлено'}
        self.phase_label.configure(text='Выполняется показ — дождитесь сигнала' if busy and self.pending_op == 'show' else labels[phase])
        self.explanation.configure(text=v['explanation'])
        self.restore.configure(text='Восстановление: ' + v['restore'])
        self.message.configure(text=v['message'])
        self.buttons['practice'].configure(text='Повторить самостоятельно' if phase == 'practice' else 'Да — попробую сам')
        self.buttons['ready'].configure(text='Готов — показать' if v['mode'] == 'demo' else 'Готов — практиковаться')
        self.buttons['repeat'].configure(text='Нет — покажи ещё раз' if phase == 'demonstrated' else 'Показать ещё раз')
        self.buttons['check'].configure(text='Проверить результат')
        self.buttons['next'].configure(text='Далее' if v['checked'] is True else 'Далее без подтверждённого результата')
        idle = not self.stopped and not self.closing and self.client.pending is None
        enabled = {'bind': phase == 'unbound', 'ready': phase == 'restore',
                   'show': phase == 'ready' and self.client.allow_input,
                   'practice': phase in ('demonstrated', 'practice'), 'check': phase == 'practice',
                   'repeat': phase in ('demonstrated', 'practice'),
                   'next': phase == 'practice' and self.check_attempted and v['checked'] is not False,
                   'close': phase in ('complete','stopped') and not self.closing}
        visible = visible_actions(phase, v['checked'], self.check_attempted) if not busy else ()
        if self.stopped:
            visible = ('close',)
        for op, button in self.buttons.items():
            if op in visible:
                button.grid(row=0,column=visible.index(op),sticky='ew',padx=3,pady=4)
            else:
                button.grid_remove()
            button.configure(state='normal' if (idle or op == 'close') and enabled[op] else 'disabled')
        for column in range(3):
            self.controls.columnconfigure(column,weight=1 if column < len(visible) else 0)

    def command(self, op):
        if self.stopped or self.closing or self.client.pending is not None:
            return
        if op == 'ready' and self.view['phase'] != 'restore':
            return
        if op == 'repeat' and self.view['phase'] not in ('demonstrated', 'practice'):
            return
        if op == 'practice' and self.view['phase'] not in ('demonstrated', 'practice'):
            return
        if op == 'next' and (self.view['phase'] != 'practice' or not self.check_attempted
                             or self.view['checked'] is False):
            return
        # Ready confirms restoration; Next confirms navigation, never mastery.
        confirmed = op in ('ready', 'next')
        try:
            self.client.send(op, confirmed)
            self.pending_op = op
            if op == 'repeat':
                # This explicit click requests one guarded replay, never a loop.
                self.demo_pending = self.client.allow_input
            elif op == 'ready':
                # The combined button requests exactly one demo after Ready ack.
                # Practice readiness must never schedule automated input.
                self.demo_pending = self.view['mode'] == 'demo' and self.client.allow_input
            elif op == 'practice':
                self.demo_pending = False
            if op != 'check':
                self.check_attempted = False
            if op == 'show':
                self.view['message'] = 'Активируем выбранный Калькулятор. Один контур, затем одно нажатие.'
        except Exception:
            self.stop()
        self.refresh()

    def poll(self):
        self.timer = None
        try:
            for message in self.client.poll():
                if self.stopped:
                    break
                previous_op = self.pending_op
                if message['ok'] and self.pending_op == 'next':
                    self.completed[self.view['index']] = self.view['checked'] is True
                if self.pending_op == 'check':
                    self.check_attempted = True
                self.pending_op = None
                self.view = message['view']
                if message['ok'] and self.view['phase'] == 'demonstrated':
                    self.root.bell()
                if self.view['phase'] == 'stopped':
                    reason = self.view['message']
                    self.stop()
                    self.view['message'] = reason
                if self.client.error:
                    self.demo_pending = False
                elif (message['ok'] and previous_op == 'practice'
                      and self.view['phase'] == 'restore' and self.view['mode'] == 'practice'):
                    # The explicit Yes/retry click enters manual practice directly.
                    # Ready here checks the target; it never schedules a demo.
                    self.command('ready')
                if self.demo_pending:
                    if message['ok'] and previous_op == 'repeat' and self.view['phase'] == 'restore':
                        self.command('ready')
                    elif message['ok'] and previous_op == 'ready' and self.view['phase'] == 'ready':
                        self.demo_pending = False
                        self.command('show')
                    else:
                        self.demo_pending = False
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
        self.demo_pending = False
        if not self.stopped:
            self.stopped = True
            self.client.stop()
            self.view['phase'] = 'stopped'
            self.view['message'] = ('Запрошена остановка. Подсветка отменяется. '
                                    'Уже отправленное нажатие может завершиться.')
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
