"""One read-only capture, fresh MTA process, no server or action dispatcher."""
import argparse
import sys

from .data import MAX_TOTAL, dump, label
from .diagnostics import worker_diagnostic


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approved-readonly', action='store_true')
    parser.add_argument('--confirm-empty-document', action='store_true')
    parser.add_argument('--expected-exe')
    parser.add_argument('--environment-check', action='store_true')
    parser.add_argument('--environment-prepare-only', action='store_true')
    parser.add_argument('--hwnd', type=int)
    parser.add_argument('--context', default='main')
    args = parser.parse_args(argv)
    if not args.approved_readonly or sys.version_info[:3] != (3, 14, 10) or (not args.environment_check and (not args.confirm_empty_document or not args.expected_exe)):
        parser.error('Explicit read-only/empty-document approval and existing Python 3.14.10 required')
    if args.environment_prepare_only and not args.environment_check:
        parser.error('Preparation-only requires environment-only mode')
    state = ['validation', 0]
    def progress(stage, completed):
        state[:] = [stage, completed]
    try:
        label(args.context)
        if args.hwnd is not None and not 0 < args.hwnd < 2**64:
            raise ValueError('INVALID_HWND')
        if args.environment_check:
            if args.hwnd is not None:
                raise ValueError('INVALID_ENVIRONMENT_REQUEST')
            from .environment import EnvironmentGuard
            from .diagnostics import environment_report
            progress('binding', 0)
            if args.environment_prepare_only:
                from .environment import NativeEnvironment
                native = NativeEnvironment()  # Resolve only; never call these functions.
            else:
                EnvironmentGuard().check(force=True)
            result = environment_report()
            if args.environment_prepare_only:
                result.update(checkScope='API_PREPARATION', interruptTimeSource=native.interrupt_time_source)
        else:
            from .export import validate_capture
            from .windows import capture
            result = validate_capture(capture(args.expected_exe, args.hwnd, args.context, progress))
        raw = dump(result)
        if len(raw) > MAX_TOTAL:
            raise ValueError('CAPTURE_BYTE_LIMIT')
        sys.stdout.buffer.write(raw)
        return 0
    except Exception as error:
        # Never expose native provider errors, titles, handles or private paths.
        sys.stderr.write(worker_diagnostic(error, *state))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
