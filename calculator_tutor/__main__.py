"""No GUI/processes until explicit permission flags and argument validation."""
import argparse
from pathlib import Path
import sys
import uuid


def main(argv=None):
    parser = argparse.ArgumentParser(description='Calculator tutor; GUI/input need separate owner approval')
    parser.add_argument('--approved-gui', action='store_true')
    parser.add_argument('--approved-demo-input', action='store_true')
    parser.add_argument('--worker-python', type=Path)
    parser.add_argument('--calculator-package-root', type=Path)
    parser.add_argument('--start-step', type=int, choices=range(1,6), default=1)
    parser.add_argument('--backend', choices=('windows-mcp', 'pywinauto'), default='windows-mcp')
    args = parser.parse_args(argv)
    if args.backend == 'pywinauto':
        # T-009b: one Python 3.12 venv for panel and worker; package found from the running Calculator.
        if not args.approved_gui:
            parser.error('Нужно разрешение GUI (--approved-gui).')
        if sys.version_info[:2] != (3, 12):
            parser.error('Нужен Python 3.12 (.venv проекта).')
        args.worker_python = args.worker_python or Path(sys.executable)
    elif not args.approved_gui or args.worker_python is None or args.calculator_package_root is None:
        parser.error('Нужны разрешение GUI, путь worker Python и выбранный пакет Calculator.')
    if args.backend == 'windows-mcp' and (sys.version_info[:2] != (3, 12) or not args.worker_python.is_file()):
        parser.error('Панель требует существующую Python 3.12 и worker Python 3.14.10.')
    from .client import WorkerClient
    from .panel import run
    journal = Path(__file__).resolve().parents[1] / '.local' / (uuid.uuid4().hex + '.jsonl')
    package = args.calculator_package_root.resolve() if args.calculator_package_root else None
    return run(WorkerClient(args.worker_python.resolve(), package, journal, allow_input=args.approved_demo_input,
                            start_step=args.start_step, backend=args.backend))


if __name__ == '__main__':
    raise SystemExit(main())
