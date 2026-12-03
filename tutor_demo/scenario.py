"""Bounded, declarative lesson format; no GUI or command execution."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata

MAX_BYTES = 16_384
MODES = ("show", "repeat", "check")


class ValidationError(ValueError):
    """The complete lesson must be rejected before starting a session."""


@dataclass(frozen=True)
class Hint:
    shape: str
    target: str
    label: str
    color: str
    padding: int


@dataclass(frozen=True)
class Step:
    mode: str
    text: str
    hint: Hint | None = None
    expected_clicks: int | None = None


@dataclass(frozen=True)
class Lesson:
    title: str
    steps: tuple[Step, ...]


def _object(value, required, optional=()):
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise ValidationError("Ожидается JSON-объект со строковыми ключами.")
    keys = set(value)
    if not set(required) <= keys or keys - set(required) - set(optional):
        raise ValidationError("Пропущены обязательные или добавлены неизвестные поля.")
    return value


def _text(value, maximum, multiline=False):
    if type(value) is not str or not 1 <= len(value) <= maximum or not value.strip():
        raise ValidationError(f"Текст должен содержать от 1 до {maximum} символов.")
    if any(unicodedata.category(c).startswith("C")
           and not (multiline and c == "\n") for c in value):
        raise ValidationError("Недопустимый управляющий символ в тексте.")
    return value


def _integer(value, minimum, maximum):
    # bool is an int subclass; it must not be accepted as a number here.
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValidationError(f"Ожидается целое число от {minimum} до {maximum}.")
    return value


def validate_lesson(raw):
    raw = _object(raw, ("version", "title", "steps"))
    _integer(raw["version"], 1, 1)
    title = _text(raw["title"], 80)
    steps = raw["steps"]
    if type(steps) is not list or len(steps) != len(MODES):
        raise ValidationError("Нужны ровно три шага: show, repeat, check.")
    result = []
    for mode, value in zip(MODES, steps):
        fields = ("mode", "text", "expected_clicks" if mode == "check" else "hint")
        step = _object(value, fields)
        if type(step["mode"]) is not str or step["mode"] != mode:
            raise ValidationError("Порядок шагов должен быть show, repeat, check.")
        text = _text(step["text"], 400, multiline=True)
        if mode == "check":
            result.append(Step(mode, text, expected_clicks=_integer(step["expected_clicks"], 1, 5)))
            continue
        hint = _object(step["hint"], ("shape", "target", "label", "color", "padding"))
        if type(hint["shape"]) is not str or hint["shape"] not in ("ring", "box"):
            raise ValidationError("Допустимы только ring и box.")
        if type(hint["target"]) is not str or hint["target"] != "practice_button":
            raise ValidationError("Подсветка разрешена только для practice_button.")
        color = hint["color"]
        if type(color) is not str or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValidationError("Цвет должен иметь формат #RRGGBB.")
        parsed_hint = Hint(hint["shape"], hint["target"], _text(hint["label"], 60),
                           color, _integer(hint["padding"], 4, 24))
        result.append(Step(mode, text, parsed_hint))
    return Lesson(title, tuple(result))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError("Повторяющийся JSON-ключ.")
        result[key] = value
    return result


def _constant(_value):
    raise ValidationError("NaN и Infinity не разрешены.")


def parse_lesson(data: bytes):
    if type(data) is not bytes or len(data) > MAX_BYTES:
        raise ValidationError("Сценарий должен быть UTF-8 JSON размером не более 16 КиБ.")
    try:
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
        return validate_lesson(raw)
    except ValidationError:
        raise
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ValidationError("Некорректный UTF-8 JSON.") from error


def load_lesson(path: Path):
    try:
        with path.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
    except OSError as error:
        raise ValidationError("Не удалось прочитать локальный файл сценария.") from error
    return parse_lesson(data)
