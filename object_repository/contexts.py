"""Read-only owned-context binding over the existing Binding/Provider and collector."""
import uuid
import hashlib
import math
import re
import time
from contextlib import contextmanager
from pathlib import Path

from .data import dump, fail, label, loads, read_json
from .semantics import SEMANTIC_VERSION, policy_hash, read_label, validate_policy
from .windows import Binding, Provider


def owner_chain(gui, hwnd, main, process=None, pid=None):
    chain, seen = [], set()
    while hwnd != main:
        if not hwnd or hwnd in seen or len(chain) >= 8:
            fail('OWNER_CHAIN_UNPROVEN')
        seen.add(hwnd)
        if process is not None and process.GetWindowThreadProcessId(hwnd)[1] != pid:
            fail('FOREIGN_OWNER_CHAIN')
        chain.append(hwnd)
        hwnd = gui.GetWindow(hwnd, 4)  # GW_OWNER, never a desktop tree walk.
    return tuple(chain)


def validate_session(session):
    fields = {'schemaVersion', 'mainHwnd', 'pid', 'createdTime', 'expectedExe', 'sessionId', 'startedAt', 'attempts'}
    hosted = type(session) is dict and 'calculatorProof' in session
    if hosted: fields |= {'calculatorProof','calculatorProofSha256'}
    if type(session) is not dict or set(session) != fields or session['schemaVersion'] != 'window-session-2':
        fail('INVALID_WINDOW_SESSION')
    if any(type(session[f]) is not int or session[f] <= 0 for f in ('mainHwnd', 'pid')):
        fail('INVALID_WINDOW_SESSION')
    if type(session['createdTime']) not in (int, float) or not math.isfinite(session['createdTime']) or session['createdTime'] <= 0:
        fail('INVALID_WINDOW_SESSION')
    if type(session['expectedExe']) is not str or len(session['expectedExe']) > 500:
        fail('INVALID_WINDOW_SESSION')
    if type(session['sessionId']) is not str or not re.fullmatch(r'[0-9a-f]{32}', session['sessionId']):
        fail('INVALID_WINDOW_SESSION')
    if type(session['startedAt']) not in (int, float) or not math.isfinite(session['startedAt']) or not 0 <= time.time() - session['startedAt'] <= 3600:
        fail('WINDOW_SESSION_EXPIRED')
    if type(session['attempts']) is not int or not 0 <= session['attempts'] <= 32:
        fail('WINDOW_SESSION_ATTEMPT_LIMIT')
    if hosted:
        proof = validate_calculator_proof(session['calculatorProof'])
        if (hashlib.sha256(dump(proof)).hexdigest()!=session['calculatorProofSha256']
                or session['mainHwnd']!=proof['private']['window']['hwnd']
                or session['pid']!=proof['private']['owner']['pid']
                or session['createdTime']!=proof['private']['owner']['created']
                or session['expectedExe']!=proof['private']['app']['exe'] or session['attempts']>2):
            fail('CALCULATOR_PROOF_MISMATCH')
    return session


def create_session(expected_exe):
    binding = Binding(expected_exe)
    return {'schemaVersion': 'window-session-2', 'mainHwnd': binding.hwnd,
            'pid': binding.initial[0], 'createdTime': binding.initial[1],
            'expectedExe': str(binding.expected), 'sessionId': uuid.uuid4().hex, 'startedAt': time.time(), 'attempts': 0}


@contextmanager
def reserve_visit(path):
    """One exclusive, counted capture attempt. Only the new private session is changed."""
    path = Path(path)
    if path.is_symlink():
        fail('SESSION_SYMLINK_REJECTED')
    lock, temporary = Path(str(path) + '.lock'), Path(str(path) + '.next')
    with lock.open('x'):
        pass
    try:
        session = validate_session(read_json(path))
        if session['attempts'] >= (2 if 'calculatorProof' in session else 32):
            fail('WINDOW_SESSION_ATTEMPT_LIMIT')
        session['attempts'] += 1
        with temporary.open('xb') as stream:
            stream.write(dump(session))
        temporary.replace(path)
        yield session
    finally:
        lock.unlink()


class ContextBinding(Binding):
    def __init__(self, session, spec, hwnd=None, owned_popup=False):
        self.session, self.spec = validate_session(session), spec
        if 'calculatorProof' in session: fail('HOSTED_BINDING_REQUIRED')
        if owned_popup:
            candidates = self.list_owned(session, spec)
            if len(candidates) != 1:
                fail('OWNED_CONTEXT_NOT_UNIQUE_OR_UNSUPPORTED')
            hwnd = candidates[0]
        super().__init__(session['expectedExe'], hwnd)

    @classmethod
    def list_owned(cls, session, spec):
        if 'calculatorProof' in session: fail('HOSTED_MAIN_ONLY')
        import psutil
        import win32gui
        import win32process
        bound = cls.__new__(cls)
        bound.session, bound.spec = validate_session(session), spec
        bound.psutil, bound.gui, bound.process = psutil, win32gui, win32process
        bound.expected = Path(session['expectedExe']).resolve(strict=True)
        bound.check_main()
        candidates = []
        inspected, deadline = 0, time.monotonic() + 2
        threads = psutil.Process(session['pid']).threads()
        if len(threads) > 64:
            fail('THREAD_ENUMERATION_LIMIT')
        def candidate(h, _):
            nonlocal inspected
            inspected += 1
            if inspected > 256 or time.monotonic() > deadline:
                fail('OWNED_ENUMERATION_LIMIT')
            if len(candidates) >= 16:
                fail('OWNED_WINDOW_LIMIT')
            if h == session['mainHwnd'] or not win32gui.IsWindowVisible(h):
                return
            if win32gui.GetClassName(h) != spec['rootClass'] or win32process.GetWindowThreadProcessId(h)[1] != session['pid']:
                return
            try:
                owner_chain(win32gui, h, session['mainHwnd'], win32process, session['pid'])
            except ValueError:
                return
            candidates.append(h)
        for thread in threads:
            if time.monotonic() > deadline:
                fail('OWNED_ENUMERATION_LIMIT')
            win32gui.EnumThreadWindows(thread.id, candidate, None)
        bound.check_main()
        return sorted(set(candidates))

    def check_main(self):
        s, g = self.session, self.gui
        main = s['mainHwnd']
        if not g.IsWindow(main) or g.GetAncestor(main, 2) != main or not g.IsWindowVisible(main) or g.IsIconic(main):
            fail('MAIN_SESSION_UNAVAILABLE')
        pid = self.process.GetWindowThreadProcessId(main)[1]
        process = self.psutil.Process(pid)
        if pid != s['pid'] or process.create_time() != s['createdTime'] or Path(process.exe()).resolve() != self.expected:
            fail('MAIN_SESSION_IDENTITY_CHANGED')

    def state(self):
        self.check_main()
        g, h, s = self.gui, self.hwnd, self.session
        if not h or not g.IsWindow(h) or g.GetAncestor(h, 2) != h or not g.IsWindowVisible(h) or g.IsIconic(h):
            fail('CONTEXT_WINDOW_UNAVAILABLE')
        if g.GetClassName(h) != self.spec['rootClass']:
            fail('CONTEXT_ROOT_CLASS_MISMATCH')
        pid = self.process.GetWindowThreadProcessId(h)[1]
        process = self.psutil.Process(pid)
        if pid != s['pid'] or process.create_time() != s['createdTime'] or Path(process.exe()).resolve() != self.expected:
            fail('FOREIGN_CONTEXT_PROCESS')
        foreground = g.GetForegroundWindow()
        if self.spec['kind'] == 'main':
            if h != s['mainHwnd'] or foreground != h:
                fail('MAIN_CONTEXT_NOT_FOREGROUND')
            chain = ()
        else:
            if h == s['mainHwnd']:
                fail('CHILD_CONTEXT_REQUIRED')
            chain = owner_chain(g, h, s['mainHwnd'], self.process, s['pid'])
            allowed = (h, s['mainHwnd']) if self.spec['kind'] == 'menu' else (h,)
            if foreground not in allowed:
                fail('CONTEXT_NOT_FOREGROUND')
        # Freeze the owner chain AND foreground throughout this individual visit.
        return pid, process.create_time(), tuple(g.GetWindowRect(h)), foreground, chain


class SemanticProvider(Provider):
    def static_name(self, control):
        return control.Name  # Called only by validated static policy, never for text/window types.

    def command_keys(self, control):
        return control.AcceleratorKey, control.AccessKey


def capture_visit(session, policy, context_id, hwnd=None, owned_popup=False, reopened=False,
                  progress=lambda stage, completed: None):
    from library_highlight.adapter import load_uia_backend_for_worker
    from .scan import collect
    validate_policy(policy)
    spec = policy['contexts'].get(label(context_id))
    if spec is None:
        fail('CONTEXT_NOT_IN_POLICY')
    progress('binding', 0)
    if 'calculatorProof' in session:
        if set(policy['contexts'])!={'main'} or context_id!='main': fail('HOSTED_MAIN_ONLY')
        binding = HostedCalculatorBinding(session, spec, hwnd, owned_popup)
    else:
        binding = ContextBinding(session, spec, hwnd, owned_popup)
    progress('uia', 0)
    uia = load_uia_backend_for_worker()
    root = uia.ControlFromHandle(binding.hwnd)
    if root is None or root.NativeWindowHandle != binding.hwnd:
        fail('UIA_ROOT_MISMATCH')
    provider = SemanticProvider(uia, binding)
    provider.check_owner(root)
    application = binding.metadata(root)
    progress('sample_1', 0)
    data, coverage = collect(root, provider, binding.guard,
                             annotate=lambda control, node, ancestors: read_label(provider, control, node, ancestors, spec))
    if isinstance(binding, HostedCalculatorBinding): binding.verify_metadata()
    binding.guard()
    return {'schemaVersion': 'context-visit-1', 'contextId': context_id,
            'context': {'policyContexts': policy['contexts']}, 'application': application,
            'snapshot': data, 'coverage': coverage, 'visitId': uuid.uuid4().hex, 'sessionId': session['sessionId'],
            'reopenedConfirmed': reopened, 'policySha256': policy_hash(policy), 'scannerVersion': SEMANTIC_VERSION}


CALCULATOR_POLICY = {'kind':'main','parent':None,'trigger':None,'returnTo':None,
    'relationConfirmed':True,'staticContextConfirmed':False,'rootClass':'ApplicationFrameWindow','nameRules':[]}


def validate_calculator_proof(proof):
    """Strict reviewed local artifact shape; a hash is not Windows authentication."""
    from calculator_tutor.windows import validate_calculator_metadata
    validate_calculator_metadata(proof)
    if (proof['topology']!='hosted' or proof['rootClass']!='ApplicationFrameWindow'
            or proof['applicationFileVersion']!='11.2607.0.0' or proof['packageVersion']!='11.2607.0.0'):
        fail('CALCULATOR_PROOF_VERSION_OR_TOPOLOGY')
    p=proof['private']
    if set(p)!={'window','owner','app','appPid','full','family','packageVersion','fileVersion','children','hosted'}:
        fail('CALCULATOR_PROOF_INVALID')
    w=p['window']
    if (type(w) is not dict or set(w)!={'valid','hwnd','root','owner','pid','class'}
            or w['valid'] is not True or w['class']!='ApplicationFrameWindow'
            or type(w['hwnd']) is not int or w['hwnd']<=0 or type(w['pid']) is not int or w['pid']<=0
            or type(w['root']) is not int or w['root']!=w['hwnd'] or type(w['owner']) is not int or w['owner']!=0):
        fail('CALCULATOR_PROOF_INVALID')
    for key in ('owner','app'):
        info=p[key]
        if (type(info) is not dict or set(info)!={'pid','created','exe'} or type(info['pid']) is not int or info['pid']<=0
                or type(info['created']) not in (int,float) or not math.isfinite(info['created']) or info['created']<=0
                or type(info['exe']) is not str or len(info['exe'])>500 or not Path(info['exe']).is_absolute()):
            fail('CALCULATOR_PROOF_INVALID')
    if (p['hosted'] is not True or p['owner']['pid']!=w['pid'] or p['app']['pid']==w['pid']
            or type(p['appPid']) is not int or p['appPid']!=p['app']['pid']
            or p['fileVersion']!='11.2607.0.0' or p['packageVersion']!='11.2607.0.0'
            or p['family']!='Microsoft.WindowsCalculator_8wekyb3d8bbwe'
            or type(p['full']) is not str or not re.fullmatch(r'Microsoft\.WindowsCalculator_11\.2607\.0\.0_(?:x64|x86|arm64|arm|neutral)_[A-Za-z0-9.-]*_8wekyb3d8bbwe',p['full'])
            or Path(p['app']['exe']).name.lower() not in ('calculatorapp.exe','calculator.exe')
            or Path(p['app']['exe']).parent.name!=p['full']
            or Path(p['owner']['exe']).name.lower()!='applicationframehost.exe'):
        fail('CALCULATOR_PROOF_INVALID')
    children=p['children']
    if type(children) is not list or not 1<=len(children)<=32: fail('CALCULATOR_PROOF_INVALID')
    seen=set()
    for row in children:
        if (type(row) is not list or len(row)!=3 or any(type(v) is not int or v<=0 for v in row)
                or row[0] in seen or row[2]!=w['hwnd'] or row[1] not in (w['pid'],p['appPid'])):
            fail('CALCULATOR_PROOF_INVALID')
        seen.add(row[0])
    if not any(row[1]==p['appPid'] for row in children): fail('CALCULATOR_PROOF_INVALID')
    return proof


def calculator_session(metadata_path, reviewed_sha256):
    """Offline pinning; fresh Windows attestation still required by each live visit."""
    path=Path(metadata_path)
    if path.is_symlink(): fail('CALCULATOR_PROOF_INVALID')
    modified=path.stat().st_mtime
    with path.open('rb') as stream: raw=stream.read(8193)
    if len(raw)>8192 or hashlib.sha256(raw).hexdigest()!=reviewed_sha256: fail('CALCULATOR_PROOF_HASH_MISMATCH')
    if path.stat().st_mtime!=modified: fail('CALCULATOR_PROOF_MISMATCH')
    proof=validate_calculator_proof(loads(raw))
    p=proof['private']
    return validate_session({'schemaVersion':'window-session-2','mainHwnd':p['window']['hwnd'],
        'pid':p['owner']['pid'],'createdTime':p['owner']['created'],'expectedExe':p['app']['exe'],
        'sessionId':uuid.uuid4().hex,'startedAt':modified,'attempts':0,
        'calculatorProof':proof,'calculatorProofSha256':hashlib.sha256(dump(proof)).hexdigest()})


class HostedCalculatorBinding(ContextBinding):
    """Same collector/Provider, scoped to one pinned host+app relationship, main only."""
    def __init__(self, session, spec, hwnd=None, owned_popup=False, native=None):
        self.session=validate_session(session)
        if 'calculatorProof' not in session or spec!=CALCULATOR_POLICY or owned_popup or hwnd not in (None,session['mainHwnd']):
            fail('HOSTED_MAIN_ONLY')
        from calculator_tutor.windows import CalculatorMetadataNative
        self.native=native if native is not None else CalculatorMetadataNative()
        self.gui,self.process=self.native.gui,self.native.process_api
        self.hwnd=session['mainHwnd']
        self.expected=Path(session['expectedExe'])  # real app, never host as app identity
        self.spec=spec
        self.proof=session['calculatorProof']
        self.verify_metadata()
        self.initial=self.state()

    def verify_metadata(self):
        from calculator_tutor.windows import calculator_metadata
        # Never inspect a newly focused foreign window during a bound visit.
        current=calculator_metadata(self.native,expected_root=self.hwnd)
        current_json=validate_calculator_proof(loads(dump(current)))
        if dump(current_json)!=dump(self.proof): fail('HOSTED_METADATA_CHANGED')
        if hasattr(self,'initial'): self.guard()

    def state(self):
        validate_session(self.session)
        p=self.proof['private']
        if self.native.foreground()!=self.hwnd: fail('MAIN_CONTEXT_NOT_FOREGROUND')
        if self.native.window(self.hwnd)!=p['window']: fail('HOSTED_WINDOW_CHANGED')
        if (self.native.process(p['owner']['pid'])!=p['owner'] or self.native.process(p['appPid'])!=p['app']):
            fail('HOSTED_PROCESS_CHANGED')
        rect=tuple(self.gui.GetWindowRect(self.hwnd))
        foreground=self.native.foreground()
        if foreground!=self.hwnd: fail('MAIN_CONTEXT_NOT_FOREGROUND')
        return (p['owner']['pid'],p['owner']['created'],rect,foreground,self.session['calculatorProofSha256'])

    def metadata(self, root):
        self.guard()
        return {'id':label(self.expected.stem),'version':self.proof['applicationFileVersion'],'versionSource':'file_version',
                'locale':'und','localeSource':'unknown'}  # no UIA Culture or user locale read

    def check_uia_owner(self, control):
        self.guard()
        p=self.proof['private']; allowed={p['owner']['pid'],p['appPid']}
        deadline=time.monotonic()+.2
        for _ in range(13):
            if time.monotonic()>=deadline: fail('HOSTED_UIA_PARENT_LIMIT')
            pid,h=control.ProcessId,control.NativeWindowHandle
            if type(pid) is not int or pid not in allowed: fail('FOREIGN_UIA_PROCESS')
            if type(h) is not int or h<0: fail('HOSTED_UIA_ANCESTRY_UNPROVEN')
            if h:
                if (self.gui.GetAncestor(h,2)!=self.hwnd or self.process.GetWindowThreadProcessId(h)[1]!=pid):
                    fail('OUTSIDE_SELECTED_WINDOW')
                if h==self.hwnd:
                    if pid!=p['owner']['pid']: fail('FOREIGN_UIA_PROCESS')
                    self.guard()
                    return
            control=control.GetParentControl()
            if control is None: fail('HOSTED_UIA_ANCESTRY_UNPROVEN')
        fail('HOSTED_UIA_PARENT_LIMIT')
