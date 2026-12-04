"""CLI: capture -> local review -> export -> verify. No lesson or native code on import/help."""
import argparse
from pathlib import Path
import sys
import time

from .data import dump, label, load_sources, read_json
from . import VERSION
from .export import export_capture, nodes, preview, validate_capture, verify_export


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    cap = sub.add_parser('capture', help='Two read-only bounded snapshots; separate owner permission required')
    cap.add_argument('--approved-readonly', action='store_true')
    cap.add_argument('--confirm-empty-document', action='store_true')
    cap.add_argument('--expected-exe', type=Path, required=True)
    selection = cap.add_mutually_exclusive_group(required=True)
    selection.add_argument('--hwnd', type=int)
    selection.add_argument('--foreground', action='store_true')
    cap.add_argument('--delay', type=int, choices=range(0, 11), default=5)
    cap.add_argument('--context', default='main')
    cap.add_argument('--out', type=Path, required=True)
    prep = sub.add_parser('prepare', help='Offline structural snapshots directory/ZIP, never GUI')
    prep.add_argument('--source', type=Path, required=True)
    prep.add_argument('--application', required=True)
    prep.add_argument('--version', default='unknown')
    prep.add_argument('--locale', default='und')
    prep.add_argument('--context', default='main')
    prep.add_argument('--out', type=Path, required=True)
    prev = sub.add_parser('preview', help='Local private identifier review; do not upload its output')
    prev.add_argument('capture', type=Path)
    exp = sub.add_parser('export', help='Create author package after explicit identifier review')
    exp.add_argument('capture', type=Path)
    exp.add_argument('--reviewed-identifiers', action='store_true')
    exp.add_argument('--out', type=Path, required=True)
    verify = sub.add_parser('verify', help='Offline integrity check, no execution/import of lessons')
    verify.add_argument('directory', type=Path)
    args = parser.parse_args(argv)
    if args.operation == 'capture':
        if not args.approved_readonly or not args.confirm_empty_document:
            parser.error('РќСѓР¶РЅРѕ РѕС‚РґРµР»СЊРЅРѕРµ СЂР°Р·СЂРµС€РµРЅРёРµ РІР»Р°РґРµР»СЊС†Р° РЅР° read-only РІС‹Р±СЂР°РЅРЅРѕРіРѕ РїСѓСЃС‚РѕРіРѕ СѓС‡РµР±РЅРѕРіРѕ РѕРєРЅР°')
        if args.hwnd is not None and not 0 < args.hwnd < 2**64:
            parser.error('Invalid explicit HWND')
        if args.out.exists():
            parser.error('Output must be a new directory')
    try:
        if args.operation in ('capture', 'prepare'):
            label(args.context)
            if args.operation == 'capture':
                # Imported only after flags/selection validate. No activation/listing.
                from .supervisor import run_capture
                if sys.version_info[:3] != (3, 14, 10):
                    parser.error('Р—Р°РїСѓСЃРєР°Р№С‚Рµ capture СЃСѓС‰РµСЃС‚РІСѓСЋС‰РµР№ Python 3.14.10 venv')
                print(f'Р§РµСЂРµР· {args.delay} СЃ Р±СѓРґРµС‚ РїСЂРѕС‡РёС‚Р°РЅРѕ РІС‹Р±СЂР°РЅРЅРѕРµ РѕРєРЅРѕ; Р°РєС‚РёРІРёСЂСѓР№С‚Рµ РїСѓСЃС‚РѕРµ СѓС‡РµР±РЅРѕРµ РѕРєРЅРѕ. Ctrl+C вЂ” РѕС‚РјРµРЅР°.', flush=True)
                from .environment import EnvironmentGuard
                environment = EnvironmentGuard()
                environment.check(force=True)
                time.sleep(args.delay)
                environment.check(force=True)
                result = run_capture(args.expected_exe, args.context, args.hwnd, environment=environment)
            else:
                sources = load_sources(args.source)
                result = {'schemaVersion': 'capture-1', 'application': {
                    'id': label(args.application), 'version': args.version, 'locale': args.locale,
                    'versionSource': 'user_supplied' if args.version != 'unknown' else 'unknown',
                    'localeSource': 'user_supplied' if args.locale != 'und' else 'unknown'},
                    'context': args.context, 'samples': list(sources.values()),
                    'tools': {'scannerVersion': VERSION, 'backend': 'offline-projection', 'backendVersion': 'unknown'},
                    'coverage': [{'truncated': any(n.get('childrenHidden', False) for n in nodes(data)),
                                  'excludedPasswordBranches': 0} for data in sources.values()]}
            validate_capture(result)
            review = preview(result)
            args.out.mkdir(parents=True, exist_ok=False)
            (args.out / 'capture.json').write_bytes(dump(result))
            (args.out / 'REVIEW.txt').write_text(review, encoding='utf-8')
            print('LOCAL_CAPTURE_READY: review REVIEW.txt locally; raw capture is not an author export.')
        elif args.operation == 'preview':
            print(preview(read_json(args.capture)), end='')
        elif args.operation == 'export':
            manifest = export_capture(read_json(args.capture), args.out, args.reviewed_identifiers)
            print('EXPORT_READY: ' + manifest['passportSha256'])
        else:
            verify_export(args.directory)
            print('INTEGRITY_OK (not an authenticity, capability or lesson validation)')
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
