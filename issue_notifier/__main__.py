import argparse
from pathlib import Path
import sys

from .client import Checker, NotifierError
from .http import HttpTransport
from .state import load_state, save_state, state_lease


def main(argv=None):
    parser = argparse.ArgumentParser(description="Одноразовый read-only уведомитель Issues")
    parser.add_argument("--check-now", action="store_true", help="реальный HTTPS GET; требует отдельного разрешения")
    args = parser.parse_args(argv)
    if not args.check_now:
        print("Сеть не использовалась. Реальная проверка требует разрешения и --check-now.")
        return 2
    path = Path.cwd() / ".notifier-state" / "state.json"
    try:
        with state_lease(path):
            state = load_state(path)
            issues, updated = Checker(HttpTransport()).check(state)
            # Display before checkpoint: a crash can duplicate output, not silently lose it.
            if not state["initialized"]:
                print(f"Базовая отметка создана: {len(updated['seen'])} Issues. История не считается новыми задачами.")
            elif not issues:
                print("Новых Issues не найдено.")
            for issue in issues:
                print(f"#{issue.number} [{issue.state}] {issue.title}\n{issue.url}")
            save_state(path, updated)
        return 0
    except KeyboardInterrupt:
        print("Остановлено пользователем. Автоповтора и фоновой работы нет.", file=sys.stderr)
        return 130
    except NotifierError as error:
        print(str(error), file=sys.stderr)
        return 3
    except OSError:
        print("Локальные файлы/терминал недоступны; проверьте состояние вручную.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
