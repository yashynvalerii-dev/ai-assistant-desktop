"""One read-only context visit using the baseline worker/supervisor safety path."""
import argparse
import sys

from .diagnostics import worker_diagnostic
from .data import MAX_TOTAL, dump, label, read_json
from .semantics import policy_hash, validate_policy, validate_visit


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('approved-readonly', 'confirm-empty-document', 'approved-static-names', 'owned-popup', 'confirm-reopened', 'preliminary', 'foreground-check'):
        parser.add_argument('--' + flag, action='store_true')
    parser.add_argument('--session', required=True)
    parser.add_argument('--policy', required=True)
    parser.add_argument('--policy-sha256', required=True)
    parser.add_argument('--expected-exe', required=True)
    parser.add_argument('--hwnd', type=int)
    parser.add_argument('--context', required=True)
    args = parser.parse_args(argv)
    if not all((args.approved_readonly, args.confirm_empty_document, args.approved_static_names)) or sys.version_info[:3] != (3, 14, 10):
        parser.error('Separate static-name/read-only approval and existing Python 3.14.10 required')
    state = ['validation', 0]
    def progress(stage, completed):
        state[:] = [stage, completed]
    try:
        from .contexts import capture_visit, validate_session
        label(args.context)
        if args.hwnd is not None and (not 0 < args.hwnd < 2**64 or args.owned_popup):
            raise ValueError('INVALID_CONTEXT_SELECTION')
        policy = validate_policy(read_json(args.policy))
        if policy_hash(policy) != args.policy_sha256:
            raise ValueError('POLICY_CHANGED_BEFORE_CAPTURE')
        session = validate_session(read_json(args.session))
        if session['expectedExe'] != args.expected_exe:
            raise ValueError('SESSION_EXECUTABLE_MISMATCH')
        if args.foreground_check:
            if policy['contexts'][args.context]['kind'] != 'main' or args.owned_popup or args.preliminary or args.confirm_reopened:
                raise ValueError('INVALID_FOREGROUND_REQUEST')
            from .foreground import inspect_foreground
            progress('binding', 0)
            result = inspect_foreground(session, policy['contexts'][args.context])
        else:
            result = validate_visit(capture_visit(session, policy, args.context, args.hwnd,
                                                 args.owned_popup, args.confirm_reopened, progress, preliminary=args.preliminary))
        raw = dump(result)
        if len(raw) > MAX_TOTAL:
            raise ValueError('CAPTURE_BYTE_LIMIT')
        sys.stdout.buffer.write(raw)
        return 0
    except Exception as error:
        sys.stderr.write(worker_diagnostic(error, *state))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
