"""One reviewed Calculator artifact adapter. Offline loading grants no live rights."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import tempfile
import time

from object_repository.context_export import export_contexts, verify_context_export
from object_repository.contexts import CALCULATOR_POLICY, validate_calculator_proof
from object_repository.data import dump, loads, read_json
from .portable import digest

PASSPORT_SHA = '7cc33412a410151e66705939374052319d569c5cfe6b04efa7c24f6d8e026bdd'
VERSION = '11.2607.0.0'
TARGETS = {
    'clearButton':'sem1-31aaadaf154f1d392e8b6de19f0d74ecea56fc0569077885862d80dadb3da8c9',
    'num9Button':'sem1-57dff4595e8d19cbf5a8a6442c9756a5e3e1d0fdfc45127bc3c43781f3587b79',
    'plusButton':'sem1-17d3cd5588461684b9d10288c156ed721f6819530ae0e8ddf5df224e087601e0',
    'num5Button':'sem1-7c5d9346b4d7df215ea7e66d5d4b91e8d70a068b228e7b4b40744e4657ac8f15',
    'equalButton':'sem1-0a8500e282999ba015fc06901516ae3bc5fee515a4ab493e4d9e073336d38dd4',
    'CalculatorResults':'sem1-afab070e9001bcd6fb217330897b14cf2cfe365b7f3c025a8c26b2d346797034'}
_SEAL=object()
PROBE_ERRORS=frozenset({'RESULT_READ_FAILED','RESULT_READ_NOT_AUTHORIZED','RESULT_ROOT_UNPROVEN',
    'RESULT_TARGET_UNKNOWN_OR_AMBIGUOUS','RESULT_TARGET_UNAVAILABLE','RESULT_LOCATOR_CHANGED',
    'RESULT_READ_STOPPED','RESULT_READ_DEADLINE','RESULT_READ_STALE','WINDOW_SESSION_EXPIRED',
    'MAIN_CONTEXT_NOT_FOREGROUND','HOSTED_METADATA_CHANGED','HOSTED_WINDOW_CHANGED','HOSTED_PROCESS_CHANGED',
    'WINDOW_IDENTITY_OR_GEOMETRY_CHANGED','FOREIGN_UIA_PROCESS','OUTSIDE_SELECTED_WINDOW',
    'HOSTED_UIA_PARENT_LIMIT','HOSTED_UIA_ANCESTRY_UNPROVEN','UNREVIEWED_PASSPORT',
    'CAPTURE_PROVENANCE_MISMATCH','REAL_EVIDENCE_REPLAY_MISMATCH','CONTEXT_HASH_MISMATCH'})


@dataclass(frozen=True)
class ReviewedEvidence:
    passport_bytes: bytes
    policy_bytes: bytes
    visits_bytes: bytes
    provenance_sha256: str
    manifest_sha256: str
    _seal: object = None

    def matches(self, passport, policy, visits):
        return (self._seal is _SEAL and hashlib.sha256(self.passport_bytes).hexdigest()==PASSPORT_SHA
                and dump(passport)==self.passport_bytes and dump(policy)==self.policy_bytes
                and dump(visits)==self.visits_bytes)


def load_reviewed(source, *, reviewed=False):
    """Four author files + two original visits + archival session proof, no native API.

    Historical provenance is not a fresh runtime session or cryptographic signer.
    Exact reviewed hash/targets and fresh runtime guards are separate requirements.
    """
    if reviewed is not True: raise ValueError('LOCAL_PROVENANCE_REVIEW_REQUIRED')
    source=Path(source);author=source/'author'
    manifest=verify_context_export(author)
    raw=(author/'passport.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PASSPORT_SHA: raise ValueError('UNREVIEWED_PASSPORT')
    passport=loads(raw)
    if (passport['application']!={'id':'CalculatorApp','version':VERSION,'versionSource':'file_version',
                                  'locale':'und','localeSource':'unknown'} or 'dataOrigin' in passport):
        raise ValueError('REAL_PROFILE_CHANGED')
    # Read all four artifacts; verify hashes through the existing exporter.
    (author/'ai_reference.md').read_text(encoding='utf-8')
    (author/'REPORT.txt').read_text(encoding='utf-8')
    visits=[read_json(source/('visit'+str(i))/'capture.json') for i in (1,2)]
    policy={'schemaVersion':'label-policy-1','contexts':{'main':CALCULATOR_POLICY}}
    session=read_json(source/'session.json')
    import math,re
    fields={'schemaVersion','mainHwnd','pid','createdTime','expectedExe','sessionId','startedAt','attempts',
            'calculatorProof','calculatorProofSha256'}
    if (type(session) is not dict or set(session)!=fields or session['schemaVersion']!='window-session-2'
            or any(type(session[k]) is not int or session[k]<=0 for k in ('mainHwnd','pid'))
            or any(type(session[k]) not in (int,float) or not math.isfinite(session[k]) or session[k]<=0 for k in ('createdTime','startedAt'))
            or type(session['sessionId']) is not str or not re.fullmatch('[a-f0-9]{32}',session['sessionId'])):
        raise ValueError('CAPTURE_PROVENANCE_MISMATCH')
    proof=validate_calculator_proof(session['calculatorProof'])
    if (session['attempts']!=2 or type(session['attempts']) is not int
            or session['calculatorProofSha256']!=digest(proof)
            or session['pid']!=proof['private']['owner']['pid']
            or session['createdTime']!=proof['private']['owner']['created']
            or session['mainHwnd']!=proof['private']['window']['hwnd']
            or session['expectedExe']!=proof['private']['app']['exe']
            or any(v['sessionId']!=session['sessionId'] for v in visits)):
        raise ValueError('CAPTURE_PROVENANCE_MISMATCH')
    with tempfile.TemporaryDirectory() as tmp:
        replay=Path(tmp)/'replay'
        export_contexts(visits,policy,replay,reviewed=True)
        for name in ('passport.json','ai_reference.md','REPORT.txt','manifest.json'):
            if (author/name).read_bytes()!=(replay/name).read_bytes():
                raise ValueError('REAL_EVIDENCE_REPLAY_MISMATCH')
    for aid,key in TARGETS.items():
        row=passport['objects'][key]
        if (row['locator']['automationId']!=aid or row['context']!='main'
                or not row['uniqueAcrossVisits'] or not row['repeatStable'] or not row['locatorCandidate']
                or row['uniqueness']!='unique' or sorted(row['counts'].values())!=[1,1]
                or any(s!=[{'enabled':True,'visible':True}] for s in row['states'].values())
                or row['label']['status']!='not_requested' or row['actionTested'] is not False):
            raise ValueError('REAL_TARGET_CHANGED')
    return ReviewedEvidence(raw,dump(policy),dump(visits),digest({'manifest':manifest,
        'session':session,'policy':policy,'visits':visits}),
        hashlib.sha256((author/'manifest.json').read_bytes()).hexdigest(),_SEAL)


def bind_lesson(evidence):
    """Bind existing five-step curriculum to actual sem1 targets, never modify OR."""
    if type(evidence) is not ReviewedEvidence or evidence._seal is not _SEAL:
        raise ValueError('LOCAL_PROVENANCE_REVIEW_REQUIRED')
    template=Path(__file__).resolve().parents[1]/'examples/calculator_9_plus_5.synthetic.json'
    lesson=read_json(template)
    passport,policy,visits=map(loads,(evidence.passport_bytes,evidence.policy_bytes,evidence.visits_bytes))
    lesson.update(application='CalculatorApp',applicationVersion=VERSION,dataOrigin='native-reviewed',
        lessonVersion='2',passportSha256=digest(passport),contextPolicySha256=digest(policy),evidenceSha256=digest(visits))
    from .lesson import STEPS
    for step,old in zip(lesson['steps'],STEPS):step['target']=TARGETS[old.control_id]
    lesson['steps'][-1]['result_check']['target']=TARGETS['CalculatorResults']
    return lesson


def parse_display(raw, locale):
    """Closed parser for a future reviewed locale; no guess based on OS language."""
    if locale not in ('en-US','ru-RU') or type(raw) is not str or len(raw)>160:return None
    prefix={'en-US':'Display is ','ru-RU':'Отображать как '}[locale]
    if raw.startswith(prefix):raw=raw[len(prefix):]
    return raw if raw in ('0','9','5','14') else None


def probe_display(evidence, session, *, approved_read=False, binding_factory=None, backend_loader=None,
                  clock=time.monotonic,stop=lambda:False):
    """One separately approved Name getter; returns raw ONLY in local private IPC.

    Ready-made UIA query reacquires only the display, then verifies its ancestor path.
    This probe cannot verify mastery or enable native lesson actions.
    """
    if approved_read is not True or type(evidence) is not ReviewedEvidence or evidence._seal is not _SEAL:
        raise ValueError('RESULT_READ_NOT_AUTHORIZED')
    from object_repository.contexts import HostedCalculatorBinding
    from object_repository.windows import Provider
    from library_highlight.adapter import load_uia_backend_for_worker
    binding=(binding_factory or HostedCalculatorBinding)(session,CALCULATOR_POLICY)
    uia=(backend_loader or load_uia_backend_for_worker)()
    deadline=clock()+2
    def check():
        if stop():raise ValueError('RESULT_READ_STOPPED')
        if clock()>=deadline:raise ValueError('RESULT_READ_DEADLINE')
        binding.guard()
    check()
    root=uia.ControlFromHandle(binding.hwnd)
    if root is None or root.NativeWindowHandle!=binding.hwnd:raise ValueError('RESULT_ROOT_UNPROVEN')
    provider=Provider(uia,binding)
    provider.check_owner(root)
    expected=loads(evidence.passport_bytes)['objects'][TARGETS['CalculatorResults']]['locator']
    condition=uia.CreateAndCondition(
        uia.CreatePropertyCondition(uia.PropertyId.AutomationIdProperty,'CalculatorResults'),
        uia.CreatePropertyCondition(uia.PropertyId.ControlTypeProperty,50020))
    # Ready-made public scoped query: no neighboring controls or text are returned.
    matches=root.FindAll(uia.TreeScope.TreeScope_Descendants,condition)
    check()
    if len(matches)!=1:raise ValueError('RESULT_TARGET_UNKNOWN_OR_AMBIGUOUS')
    control=matches[0]
    chain=[];current=control
    for _ in range(13):
        check()
        binding.check_uia_owner(current)
        n=provider.structure(current)
        chain.insert(0,{k:n[k] for k in ('type','automationId','className')}|{'approvedName':None})
        if current.NativeWindowHandle==binding.hwnd:break
        current=current.GetParentControl()
        if current is None:raise ValueError('RESULT_TARGET_UNAVAILABLE')
    else:raise ValueError('RESULT_TARGET_UNAVAILABLE')
    target={k:expected[k] for k in ('type','automationId','className','approvedName')}
    if chain!=expected['ancestors']+[target]:raise ValueError('RESULT_LOCATOR_CHANGED')
    binding.check_uia_owner(control)
    if (control.AutomationId!='CalculatorResults' or control.ControlTypeName!='TextControl'
            or control.IsEnabled is not True or control.IsOffscreen is not False):
        raise ValueError('RESULT_TARGET_UNAVAILABLE')
    check()
    captured=clock()
    raw=control.Name  # The ONLY dynamic property read; no Invoke/Value/Text/fallback.
    check()
    if not 0<=clock()-captured<=.25:raise ValueError('RESULT_READ_STALE')
    binding.verify_metadata()
    binding.guard()
    accepted=raw if type(raw) is str and len(raw)<=160 else None
    return {'code':'RESULT_PROPERTY_OBSERVED','verificationStatus':'UNKNOWN',
        'reason':'DISPLAY_SEMANTICS_AND_LOCALE_NOT_REVIEWED','nameReadCount':1,
        'liveExecutionAuthorized':False,'privateName':accepted}


def main(argv=None):
    import argparse
    from .portable import compile_lesson
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--reviewed-capture',action='store_true',required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--approved-one-result-read',action='store_true')
    parser.add_argument('--runtime-session',type=Path)
    args=parser.parse_args(argv)
    evidence=load_reviewed(args.source,reviewed=args.reviewed_capture)
    if args.approved_one_result_read:
        import sys,time
        from object_repository.contexts import validate_session
        from object_repository.supervisor import run_capture
        if sys.version_info[:3]!=(3,14,10) or args.runtime_session is None:
            raise ValueError('RESULT_READ_NOT_AUTHORIZED')
        validate_session(read_json(args.runtime_session))  # fail stale before countdown/UIA
        args.out.mkdir(parents=True,exist_ok=False)
        print('Wait 10s: manually activate Calculator; Ctrl+C stops. One Name read only.',flush=True)
        time.sleep(10)
        try:
            value=run_capture(None,'main',result_request={'source':args.source.resolve(),'session':args.runtime_session.resolve()})
        except BaseException as error:
            code='RESULT_READ_STOPPED' if isinstance(error,KeyboardInterrupt) else str(error) if str(error) in PROBE_ERRORS else 'RESULT_READ_FAILED'
            (args.out/'REPORT.json').write_bytes(dump({'code':code,'verificationStatus':'UNKNOWN','liveExecutionAuthorized':False}))
            raise
        (args.out/'DISPLAY.private.json').write_bytes(dump(value))
        (args.out/'REPORT.json').write_bytes(dump({k:v for k,v in value.items() if k!='privateName'}))
        print('RESULT_PROPERTY_OBSERVED; verificationStatus=UNKNOWN; liveExecutionAuthorized=false')
        return 0
    lesson=bind_lesson(evidence)
    compile_lesson(dump(lesson),*map(loads,(evidence.passport_bytes,evidence.policy_bytes,evidence.visits_bytes)),evidence=evidence)
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/'lesson.json').write_bytes(dump(lesson))
    (args.out/'ATTESTATION.local.json').write_bytes(dump({'passportSha256':PASSPORT_SHA,
        'manifestSha256':evidence.manifest_sha256,'provenanceSha256':evidence.provenance_sha256,
        'liveExecutionAuthorized':False,'displaySemanticsVerified':False,'locale':'und'}))
    print('REAL_LESSON_BOUND_OFFLINE; native actions/result semantics remain blocked')
    return 0


if __name__=='__main__':
    from calculator_tutor.real_passport import main as canonical_main
    try:raise SystemExit(canonical_main())
    except KeyboardInterrupt:
        print('RESULT_READ_STOPPED')
        raise SystemExit(2)
    except Exception:
        print('REAL_PROFILE_VALIDATION_FAILED')
        raise SystemExit(2)
