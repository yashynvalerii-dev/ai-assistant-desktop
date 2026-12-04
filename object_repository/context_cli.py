"""T-008A.2 CLI; live operations need separate approval, all defaults deny names."""
import argparse
from pathlib import Path
import sys
import time

from .data import dump, read_json
from .semantics import policy_hash, validate_policy, validate_visit


def template():
    contexts = {}
    plan = [('main', 'main', None, 'Notepad')]
    plan += [('menu-' + key, 'menu', 'main', '#32768') for key in ('file', 'edit', 'format', 'view', 'help')]
    plan += [('dialog-' + key, 'dialog', parent, '#32770') for key, parent in
             (('find', 'menu-edit'), ('replace', 'menu-edit'), ('goto', 'menu-edit'),
              ('font', 'menu-format'), ('about', 'menu-help'))]
    for key, kind, parent, root in plan:
        contexts[key] = {'kind': kind, 'parent': parent, 'trigger': None if parent is None else key,
                         'returnTo': 'main' if kind == 'dialog' else parent, 'relationConfirmed': False, 'staticContextConfirmed': False,
                         'rootClass': root, 'nameRules': []}
    return {'schemaVersion': 'label-policy-1', 'contexts': contexts}


def review_visit(value):
    validate_visit(value)
    lines = ['PRIVATE LOCAL REVIEW. Do not upload this file or visit captures.',
             'Only exact allowlisted names retained; unknown/private strings omitted.',
             'Review labels, accelerators, shortcuts, identifiers and context relations.']
    stack = list(value['snapshot']['windows'][0]['elements'])
    while stack:
        node = stack.pop()
        lines.append(dump({k: node[k] for k in ('type', 'automationId', 'className', 'label')}).decode('ascii').strip())
        stack.extend(node['children'])
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='op', required=True)
    init = sub.add_parser('policy-init', help='Draft plan only: confirm/edit manually before live')
    init.add_argument('--out', type=Path, required=True)
    check = sub.add_parser('policy-check')
    check.add_argument('policy', type=Path)
    bind = sub.add_parser('bind', help='Pin one manually activated main window; no UIA scan')
    bind.add_argument('--expected-exe', type=Path, required=True)
    bind.add_argument('--out', type=Path, required=True)
    bind.add_argument('--preliminary-budget', type=int, choices=range(17), default=0)
    bind.add_argument('--expected-version')
    cap = sub.add_parser('capture', help='One visit; repeat after manual context reopen')
    cap.add_argument('--session', type=Path, required=True)
    cap.add_argument('--policy', type=Path, required=True)
    cap.add_argument('--context', required=True)
    cap.add_argument('--confirm-context', action='store_true')
    cap.add_argument('--approved-static-names', action='store_true')
    cap.add_argument('--confirm-reopened', action='store_true')
    cap.add_argument('--preliminary', action='store_true', help='Separate structural-only budget; never export as final evidence')
    select = cap.add_mutually_exclusive_group(required=True)
    select.add_argument('--foreground', action='store_true')
    select.add_argument('--owned-popup', action='store_true')
    select.add_argument('--hwnd', type=int)
    cap.add_argument('--out', type=Path, required=True)
    foreground = sub.add_parser('foreground-check', help='Native-only bounded diagnostic, no UIA or capture authorization')
    foreground.add_argument('--session', type=Path, required=True)
    foreground.add_argument('--policy', type=Path, required=True)
    foreground.add_argument('--context', default='main')
    foreground.add_argument('--out', type=Path, required=True)
    listing = sub.add_parser('owned-list', help='Private native handles of proven owned windows, no UIA/Name')
    listing.add_argument('--session', type=Path, required=True)
    listing.add_argument('--policy', type=Path, required=True)
    listing.add_argument('--context', required=True)
    for live in (bind, cap, listing, foreground):
        live.add_argument('--approved-readonly', action='store_true')
        live.add_argument('--confirm-empty-document', action='store_true')
        live.add_argument('--delay', type=int, choices=range(11), default=10)
    preview = sub.add_parser('preview')
    preview.add_argument('visit', type=Path)
    merge = sub.add_parser('merge')
    merge.add_argument('--visits', type=Path, nargs='+', required=True)
    merge.add_argument('--policy', type=Path, required=True)
    merge.add_argument('--baseline-export', type=Path)
    merge.add_argument('--unsupported', type=Path)
    merge.add_argument('--reviewed-labels-and-identifiers', action='store_true')
    merge.add_argument('--out', type=Path, required=True)
    verify = sub.add_parser('verify')
    verify.add_argument('directory', type=Path)
    args = parser.parse_args(argv)
    if args.op in ('bind', 'capture', 'owned-list', 'foreground-check'):
        if not args.approved_readonly or not args.confirm_empty_document or sys.version_info[:3] != (3, 14, 10):
            parser.error('Separate owner approval and existing Python 3.14.10 required')
        if args.op == 'capture' and not (args.approved_static_names and args.confirm_context):
            parser.error('Explicit static-name and current context confirmation required')
        if args.op != 'owned-list' and args.out.exists():
            parser.error('Output must not exist')
    try:
        if args.op == 'policy-init':
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open('xb') as stream:
                stream.write(dump(template()))
            print('DRAFT_ONLY: no labels approved, candidate root classes not live-verified')
        elif args.op == 'policy-check':
            validate_policy(read_json(args.policy))
            print('POLICY_VALID (not live approval)')
        elif args.op in ('bind', 'capture', 'owned-list', 'foreground-check'):
            if args.op in ('capture', 'owned-list', 'foreground-check'):
                policy = validate_policy(read_json(args.policy))
                if args.context not in policy['contexts']:
                    raise ValueError('CONTEXT_NOT_IN_POLICY')
                if args.op == 'capture' and args.preliminary and any(c['nameRules'] for c in policy['contexts'].values()):
                    raise ValueError('PRELIMINARY_MUST_DENY_NAMES')
                from .contexts import validate_session
                session = validate_session(read_json(args.session))
            from .environment import EnvironmentGuard
            environment = EnvironmentGuard()
            environment.check(force=True)
            print(f'Wait {args.delay}s: manually activate the declared empty context; Ctrl+C stops.', flush=True)
            time.sleep(args.delay)
            environment.check(force=True)
            if args.op == 'bind':
                from .contexts import create_session
                session = create_session(args.expected_exe, args.preliminary_budget, args.expected_version)
                args.out.parent.mkdir(parents=True, exist_ok=True)
                with args.out.open('xb') as stream:
                    stream.write(dump(session))
                print('PRIVATE_SESSION_PINNED')
            elif args.op == 'foreground-check':
                from .supervisor import run_capture
                value = run_capture(session['expectedExe'], args.context,
                    context_request={'session': args.session.resolve(), 'policy': args.policy.resolve(),
                                     'policySha256': policy_hash(policy), 'ownedPopup': False,
                                     'reopened': False, 'foregroundDiagnostic': True}, environment=environment)
                args.out.parent.mkdir(parents=True, exist_ok=True)
                with args.out.open('xb') as stream:
                    stream.write(dump(value))
                print('FOREGROUND_' + value['foregroundKind'] + '; diagnostic only, captureAuthorized=false')
            elif args.op == 'owned-list':
                from .contexts import ContextBinding
                print('PRIVATE OWNED HWNDs (do not upload): ' + str(ContextBinding.list_owned(session, policy['contexts'][args.context])))
            else:
                from .supervisor import run_capture
                from .contexts import reserve_visit
                with reserve_visit(args.session, context=args.context, preliminary=args.preliminary,
                                   reopened=args.confirm_reopened, policy_sha256=policy_hash(policy)) as session:
                    value = run_capture(session['expectedExe'], args.context, args.hwnd,
                        context_request={'session': args.session.resolve(), 'policy': args.policy.resolve(),
                                         'policySha256': policy_hash(policy),
                                         'ownedPopup': args.owned_popup, 'reopened': args.confirm_reopened, 'preliminary': args.preliminary}, environment=environment)
                review = review_visit(value)
                args.out.mkdir(parents=True, exist_ok=False)
                (args.out / 'capture.json').write_bytes(dump(value))
                (args.out / 'REVIEW.txt').write_text(review, encoding='utf-8')
                print('ONE_VISIT_SAVED; second visit requires manual reopen and a new output directory')
        elif args.op == 'preview':
            print(review_visit(read_json(args.visit)), end='')
        elif args.op == 'merge':
            from .context_export import export_contexts, load_visits
            manifest = export_contexts(load_visits(args.visits), read_json(args.policy), args.out,
                args.baseline_export, args.reviewed_labels_and_identifiers,
                read_json(args.unsupported) if args.unsupported else None)
            print('EXPORT_READY: ' + manifest['passportSha256'])
        else:
            from .context_export import verify_context_export
            verify_context_export(args.directory)
            print('INTEGRITY_OK (no actions tested)')
        return 0
    except KeyboardInterrupt:
        print('STOPPED', file=sys.stderr)
        return 130
    except Exception as error:
        from .diagnostics import format_error
        print(format_error(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
