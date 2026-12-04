"""Explicit one-shot environment-only probe. No native calls on import/help.

Uses the existing own-worker timeout/cleanup, not a new dispatcher or monitor.
"""
import argparse
import json
from pathlib import Path
import sys

from .data import dump
from .diagnostics import environment_report,validate_environment_report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approved-native-check',action='store_true')
    parser.add_argument('--prepare-only',action='store_true',help='Resolve DLLs/exports/signatures only; no native state reads')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    if not args.approved_native_check or sys.version_info[:3]!=(3,14,10):
        parser.error('Separate owner approval and existing Python3.14.10 required')
    if args.out.exists(): parser.error('Output must not exist')
    exit_code=0
    try:
        from .supervisor import run_capture
        options = {'environment_only': True}
        if args.prepare_only: options['environment_prepare_only'] = True
        result=run_capture(None,'main',**options)
        exit_code = 0 if result['code'] == 'READY' else 130 if result['code'] == 'STOPPED' else 2
    except KeyboardInterrupt:
        result={'schemaVersion':'environment-check-1','code':'STOPPED','environmentSubreason':None}
        exit_code=130
    except Exception as error:
        result=environment_report(error)
        exit_code=2
    if args.prepare_only:
        result = dict(result,checkScope='API_PREPARATION')
    validate_environment_report(result)
    try:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with args.out.open('xb') as stream:stream.write(dump(result))
    except Exception:
        print('REPORT_WRITE_FAILED',file=sys.stderr)
        return 2
    print(json.dumps(result,sort_keys=True))
    return exit_code


if __name__=='__main__':
    raise SystemExit(main())
