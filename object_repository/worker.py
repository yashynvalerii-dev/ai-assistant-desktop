"""One read-only capture, fresh MTA process, no server or action dispatcher."""
import argparse
import sys

from .data import MAX_TOTAL, dump, label
from calculator_tutor.worker import safe_error_code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approved-readonly', action='store_true')
    parser.add_argument('--confirm-empty-document', action='store_true')
    parser.add_argument('--expected-exe', required=True)
    parser.add_argument('--hwnd', type=int)
    parser.add_argument('--context', default='main')
    args = parser.parse_args(argv)
    if not args.approved_readonly or not args.confirm_empty_document or sys.version_info[:3] != (3, 14, 10):
        parser.error('Explicit read-only/empty-document approval and existing Python 3.14.10 required')
    state = ['validation', 0]
    def progress(stage, completed):
        state[:] = [stage, completed]
    try:
        label(args.context)
        if args.hwnd is not None and not 0 < args.hwnd < 2**64:
            raise ValueError('INVALID_HWND')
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
        sys.stderr.write(f'CAPTURE_FAILED:{safe_error_code(error)}:{state[0]}:{state[1]}\n')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
