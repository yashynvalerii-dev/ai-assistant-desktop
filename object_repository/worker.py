"""One read-only capture, fresh MTA process, no server or action dispatcher."""
import argparse
import sys

from .data import MAX_TOTAL, dump, label
from calculator_tutor.worker import safe_error_code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approved-readonly', action='store_true')
    parser.add_argument('--confirm-empty-document', action='store_true')
    parser.add_argument('--expected-exe')
    parser.add_argument('--metadata-only', action='store_true')
    parser.add_argument('--approved-native-metadata', action='store_true')
    parser.add_argument('--hwnd', type=int)
    parser.add_argument('--context', default='main')
    args = parser.parse_args(argv)
    if args.metadata_only:
        if (not args.approved_native_metadata or sys.version_info[:3] != (3,14,10)
                or args.expected_exe is not None or args.hwnd is not None or args.approved_readonly):
            parser.error('Separate metadata approval and existing Python 3.14.10 required')
        from calculator_tutor.windows import (CalculatorMetadataNative,calculator_metadata,
                                               validate_calculator_metadata,METADATA_CODES)
        try:
            value=validate_calculator_metadata(calculator_metadata(CalculatorMetadataNative()))
            raw=dump(value)
            if len(raw)>8192: raise ValueError('METADATA_LIMIT')
            sys.stdout.buffer.write(raw)
            return 0
        except Exception as error:
            code=str(error) if str(error) in METADATA_CODES else 'METADATA_FAILED'
            sys.stderr.write(code+'\n')
            return 2
    if not args.approved_readonly or not args.confirm_empty_document or sys.version_info[:3] != (3, 14, 10):
        parser.error('Explicit read-only/empty-document approval and existing Python 3.14.10 required')
    if args.expected_exe is None:
        parser.error('Expected executable required for capture')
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
