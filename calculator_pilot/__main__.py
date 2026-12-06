import argparse
import sys

from .core import Selection


def main(argv=None):
    parser = argparse.ArgumentParser(description="Calculator pilot; запуск требует разрешения владельца")
    parser.add_argument("--hwnd", required=True, type=lambda s: int(s, 0))
    parser.add_argument("--title", required=True)
    parser.add_argument("--control-id", required=True)
    args = parser.parse_args(argv)
    try:
        selection = Selection(args.hwnd, args.title, args.control_id)
        from .overlay import run
        return run(selection)
    except (ValueError, OSError) as error:
        print(f"Прототип остановлен: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
