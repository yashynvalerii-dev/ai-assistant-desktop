"""Explicit entry point. Validation happens before importing the GUI."""

import argparse
from pathlib import Path
import sys

from .scenario import ValidationError, load_lesson


def main(argv=None):
    parser = argparse.ArgumentParser(description="Локальный учебный стенд T-002")
    parser.add_argument("--lesson", type=Path,
                        default=Path(__file__).resolve().parent.parent / "examples" / "training_lesson.json")
    parser.add_argument("--validate-only", action="store_true", help="проверить JSON без импорта GUI")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 12):
        print("Требуется Python 3.12 или новее.", file=sys.stderr)
        return 2
    try:
        lesson = load_lesson(args.lesson)
    except ValidationError as error:
        print(f"Сценарий отклонён: {error}", file=sys.stderr)
        return 2
    if args.validate_only:
        print("Сценарий корректен: 3 шага. GUI не запускался.")
        return 0
    from .ui import run
    return run(lesson)


if __name__ == "__main__":
    raise SystemExit(main())
