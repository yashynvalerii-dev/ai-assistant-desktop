"""Fixed, reviewed one-action lesson; no executable lesson files."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Step:
    label: str
    control_id: str
    explanation: str
    restore: str
    before: tuple[str, str] | None
    after: tuple[str, str]


STEPS = (
    Step('C — подготовка', 'clearButton', 'C начинает новое вычисление. Учитель один раз нажмёт C.',
         'Выберите обычный режим. Будем начинать новое вычисление.', None, ('0', '')),
    Step('9 — первое число', 'num9Button', 'Вводим первое слагаемое: один раз нажимаем 9.',
         'Нажмите вручную: C.', ('0', ''), ('9', '')),
    Step('+ — сложение', 'plusButton', 'Выбираем сложение: один раз нажимаем +.',
         'Нажмите вручную: C → 9.', ('9', ''), ('9', '9+')),
    Step('5 — второе число', 'num5Button', 'Вводим второе слагаемое: один раз нажимаем 5.',
         'Нажмите вручную: C → 9 → +.', ('9', '9+'), ('5', '9+')),
    Step('= — результат', 'equalButton', 'Один раз нажимаем =. Ожидаем 14.',
         'Нажмите вручную: C → 9 → + → 5.', ('5', '9+'), ('14', '9+5=')),
)


def normalize_state(display, expression):
    """Strict EN/RU accessibility labels, unknown locale/state fails closed.

    Calculator sources use AutomationProperties.Name, not ValuePattern for the
    results/expression. Never Invoke the result element: that selects its text.
    """
    def clean(value):
        if type(value) is not str or len(value) > 160:
            raise ValueError('STATE_UNAVAILABLE')
        return ''.join(c for c in value.casefold() if c not in '\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2068\u2069').strip()
    display, expression = clean(display), clean(expression)
    for prefix in ('display is ', 'отображать как '):
        if display.startswith(prefix):
            display = display[len(prefix):]
            break
    for prefix in ('expression is ', 'выражение — '):
        if expression.startswith(prefix):
            expression = expression[len(prefix):]
            break
    if expression in ('empty', 'пусто'):
        expression = ''
    for word, symbol in (('plus', '+'), ('плюс', '+'), ('equals', '='), ('равно', '=')):
        expression = expression.replace(word, symbol)
    expression = ''.join(expression.split())
    if not re.fullmatch(r'0|9|5|14', display) or expression not in ('', '9+', '9+5='):
        raise ValueError('STATE_UNAVAILABLE')
    return display, expression


class LessonSession:
    def __init__(self):
        self.index = 0
        self.phase = 'unbound'
        self.mode = 'demo'
        self.checked = None
        self.message = 'Откройте штатный Калькулятор в обычном режиме и подключите его.'

    @property
    def step(self):
        return STEPS[self.index]

    def view(self):
        return dict(index=self.index, total=len(STEPS), phase=self.phase, mode=self.mode,
                    title=self.step.label, explanation=self.step.explanation,
                    restore=self.step.restore, checked=self.checked, message=self.message)

    def bound(self):
        if self.phase != 'unbound':
            raise ValueError('INVALID_TRANSITION')
        self.phase = 'restore'
        self.message = 'Подготовьте состояние вручную и подтвердите готовность.'

    def ready(self, confirmed):
        if self.phase != 'restore' or confirmed is not True:
            raise ValueError('RESTORATION_CONFIRMATION_REQUIRED')
        self.phase = 'ready' if self.mode == 'demo' else 'practice'
        self.message = ('Нажмите «Показать» и перейдите в Калькулятор.' if self.mode == 'demo' else
                        'Выполните действие сами. Учитель ничего не нажимает. Затем вернитесь к панели.')

    def begin_demo(self):
        if self.phase != 'ready' or self.mode != 'demo':
            raise ValueError('DEMO_NOT_ALLOWED_IN_THIS_PHASE')
        self.phase = 'showing'
        self.message = 'Перейдите в Калькулятор. Один контур, затем одно нажатие.'

    def demonstrated(self):
        if self.phase != 'showing':
            raise ValueError('INVALID_TRANSITION')
        self.phase = 'demonstrated'
        self.message = 'Показ завершён. Для практики восстановите исходное состояние вручную.'

    def restore(self, mode):
        if self.phase in ('unbound', 'showing', 'stopped', 'complete') or mode not in ('demo', 'practice'):
            raise ValueError('INVALID_TRANSITION')
        if mode == 'practice' and self.phase not in ('demonstrated', 'practice'):
            raise ValueError('DEMONSTRATION_REQUIRED')
        self.mode, self.phase, self.checked = mode, 'restore', None
        self.message = 'Восстановите состояние по инструкции. Автоматического восстановления нет.'

    def next(self, confirmed):
        if self.phase != 'practice' or confirmed is not True or self.checked is False:
            raise ValueError('PRACTICE_CONFIRMATION_REQUIRED')
        if self.index == len(STEPS) - 1:
            self.phase = 'complete'
            self.message = 'Урок завершён: 9 + 5 = 14. Новых действий не будет.'
        else:
            self.index += 1
            self.phase, self.mode, self.checked = 'restore', 'demo', None
            self.message = 'Следующий шаг выбран вручную. Подготовьте его исходное состояние.'

    def stop(self):
        self.phase = 'stopped'
        self.message = 'Остановлено. Для нового сеанса закройте и запустите панель заново.'
