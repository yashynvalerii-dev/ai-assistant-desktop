"""Explicitly launched MTA worker, private bounded stdio. Never an MCP server."""
import argparse
import logging
from pathlib import Path
import queue
import re
import sys
import threading

from .engine import Engine, Executor, Journal
from .protocol import MAX_BYTES, decode, encode, request


def safe_error_code(error):
    code = str(error)
    return code if re.fullmatch(r'[A-Z_]{1,64}', code) else type(error).__name__.upper()


class RenderFailureHandler(logging.Handler):
    """Standard logging observation, no interception of GUI internals."""
    def __init__(self, stop_event):
        super().__init__()
        self.stop_event = stop_event

    def emit(self, record):
        if record.exc_info or record.levelno >= logging.ERROR or record.getMessage() == 'Pillow unavailable; skipping screenshot flash':
            self.stop_event.set()  # Never block the rendering thread's cleanup.


def serve(engine, source, destination):
    commands = queue.Queue(maxsize=4)
    failed = threading.Event()

    def read():
        previous = 0
        try:
            while not engine.executor.stop_event.is_set():
                data = source.readline(MAX_BYTES + 1)
                if not data:
                    engine.executor.cancel()
                    return
                value = request(decode(data), previous)
                previous = value['id']
                if value['op'] == 'stop':
                    engine.executor.cancel()  # Immediate during show/COM wait.
                commands.put_nowait(value)
        except BaseException:
            failed.set()
            engine.executor.cancel()

    reader = threading.Thread(target=read, name='tutor-stdio', daemon=True)
    reader.start()
    try:
        while True:
            try:
                command = commands.get(timeout=0.1)
            except queue.Empty:
                if engine.executor.stop_event.is_set() or failed.is_set():
                    break
                continue
            ok = True
            try:
                view = engine.handle(command['op'], command['confirmed'])
            except BaseException as error:
                # No exception strings, HWND/PID/paths or application text in IPC.
                ok = False
                code = safe_error_code(error)
                engine.journal.add('fault', engine.session, code)
                view = engine.session.view()
                view['message'] = (view['message'] if code == 'RESTORE_STATE_MISMATCH' and view['phase'] == 'restore' else
                                   f'Остановлено ({code}): проверьте окно и исходное состояние. Автоповтора нет.'
                                   if view['phase'] == 'stopped' else
                                   f'Действие недоступно ({code}). Подтвердите подготовку.')
            destination.write(encode(dict(v=1, id=command['id'], ok=ok, view=view)))
            destination.flush()
            if engine.executor.stop_event.is_set():
                break
    finally:
        cleanup_ack = engine.executor.cancel()
    return 2 if failed.is_set() or cleanup_ack is not True else 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--approved-gui', action='store_true')
    parser.add_argument('--approved-result-probe', action='store_true')
    parser.add_argument('--real-source',type=Path)
    parser.add_argument('--runtime-session',type=Path)
    parser.add_argument('--approved-demo-input', action='store_true')
    parser.add_argument('--calculator-package-root', type=Path)
    parser.add_argument('--journal', type=Path)
    parser.add_argument('--start-step', type=int, choices=range(1,6), default=1)
    parser.add_argument('--backend', choices=('windows-mcp', 'pywinauto'), default='windows-mcp')
    args = parser.parse_args(argv)
    if args.backend == 'pywinauto':
        return main_pywinauto(args)
    if sys.version_info[:3] != (3, 14, 10):
        raise ValueError('PYTHON_31410_REQUIRED')
    if args.approved_result_probe:
        if args.approved_gui or args.approved_demo_input or args.real_source is None or args.runtime_session is None:
            raise ValueError('RESULT_READ_NOT_AUTHORIZED')
        from .real_passport import load_reviewed,probe_display,PROBE_ERRORS
        from object_repository.data import read_json,dump
        try:
            evidence=load_reviewed(args.real_source,reviewed=True)
            result=probe_display(evidence,read_json(args.runtime_session),approved_read=True)
            sys.stdout.buffer.write(dump(result))
            return 0
        except Exception as error:
            code=str(error) if str(error) in PROBE_ERRORS else 'RESULT_READ_FAILED'
            sys.stderr.write(code+'\n')
            return 2
    if not args.approved_gui or args.calculator_package_root is None or args.journal is None:
        parser.error('Separate GUI permission, package and journal required')
    from library_highlight.adapter import load_flash_backend, load_uia_backend_for_worker
    from .windows import WindowsTarget
    stop = threading.Event()
    uia = load_uia_backend_for_worker()
    backend = load_flash_backend()
    forbidden = ('windows_mcp.__main__', 'windows_mcp.analytics', 'posthog', 'fastmcp', 'dxcam',
                 'calculator_pilot.native', 'calculator_pilot.overlay')
    if any(n.startswith(forbidden) for n in sys.modules):
        raise ValueError('FORBIDDEN_IMPORT')
    target = WindowsTarget(uia, args.calculator_package_root, stop, args.approved_demo_input)
    executor = Executor(target, backend, stop, allow_input=args.approved_demo_input)
    # Raw stdin avoids a daemon readline holding BufferedReader's shutdown lock.
    logger = logging.getLogger('windows_mcp.desktop.flash_overlay')
    handler = RenderFailureHandler(stop)
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        return serve(Engine(executor, Journal(args.journal), args.start_step-1), sys.stdin.buffer.raw, sys.stdout.buffer)
    finally:
        logger.removeHandler(handler)


def main_pywinauto(args):
    """T-009b: pywinauto UIA adapter on Python 3.12; same Engine/Journal/Stop."""
    if sys.version_info[:2] != (3, 12):
        raise ValueError('PYTHON_312_REQUIRED')
    if not args.approved_gui or args.journal is None or args.approved_result_probe:
        raise ValueError('Separate GUI permission and journal required')
    from .uia_pywinauto import FrameOverlay, PywinautoTarget
    stop = threading.Event()
    target = PywinautoTarget(stop, args.approved_demo_input, args.calculator_package_root)
    executor = Executor(target, FrameOverlay(), stop, allow_input=args.approved_demo_input)
    return serve(Engine(executor, Journal(args.journal), args.start_step-1), sys.stdin.buffer.raw, sys.stdout.buffer)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        print('WORKER_START_FAILED', file=sys.stderr)
        raise SystemExit(2)
