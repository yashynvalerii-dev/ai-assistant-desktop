"""Read-only owned-context binding over the existing Binding/Provider and collector."""
import uuid
import math
import re
import time
from contextlib import contextmanager
from pathlib import Path

from .data import dump, fail, label, read_json
from .semantics import SEMANTIC_VERSION, empty_label, policy_hash, read_label, validate_policy, validate_view, selector_matches, view_scope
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
    extra = {'expectedVersion', 'preliminaryBudget', 'preliminaryVisits', 'finalVisits', 'finalPolicySha256'}
    if (type(session) is not dict or session.get('schemaVersion') not in ('window-session-2', 'window-session-3')
            or set(session) != (fields | extra if session['schemaVersion'] == 'window-session-3' else fields)):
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
    if session['schemaVersion'] == 'window-session-3':
        if (type(session['expectedVersion']) is not str or len(session['expectedVersion']) > 80 or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){3}', session['expectedVersion'])
                or type(session['preliminaryBudget']) is not int or not 1 <= session['preliminaryBudget'] <= 16):
            fail('INVALID_PHASE_BUDGET')
        for field, cap in (('preliminaryVisits', 1), ('finalVisits', 2)):
            counts = session[field]
            if type(counts) is not dict or len(counts) > 16:
                fail('INVALID_PHASE_BUDGET')
            for key, count in counts.items():
                label(key)
                if type(count) is not int or not 1 <= count <= cap:
                    fail('INVALID_PHASE_BUDGET')
        if (sum(session['preliminaryVisits'].values()) > session['preliminaryBudget']
                or sum(session['finalVisits'].values()) != session['attempts']):
            fail('INVALID_PHASE_BUDGET')
        digest = session['finalPolicySha256']
        if (digest is not None and (type(digest) is not str or not re.fullmatch(r'[a-f0-9]{64}', digest))
                or bool(session['attempts']) != (digest is not None)):
            fail('INVALID_FINAL_POLICY_PIN')
    return session


def create_session(expected_exe, preliminary_budget=0, expected_version=None):
    if type(preliminary_budget) is not int or not 0 <= preliminary_budget <= 16:
        fail('INVALID_PHASE_BUDGET')
    if preliminary_budget and (type(expected_version) is not str or len(expected_version) > 80
                               or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){3}', expected_version)):
        fail('EXPECTED_VERSION_REQUIRED')
    if not preliminary_budget and expected_version is not None:
        fail('PHASE_BUDGET_REQUIRED_FOR_VERSION_PIN')
    binding = Binding(expected_exe)
    session = {'schemaVersion': 'window-session-2', 'mainHwnd': binding.hwnd,
            'pid': binding.initial[0], 'createdTime': binding.initial[1],
            'expectedExe': str(binding.expected), 'sessionId': uuid.uuid4().hex, 'startedAt': time.time(), 'attempts': 0}
    if preliminary_budget:
        session.update(schemaVersion='window-session-3', expectedVersion=expected_version,
                       preliminaryBudget=preliminary_budget, preliminaryVisits={}, finalVisits={}, finalPolicySha256=None)
        validate_session(session)
        check_version(binding, session)
    return session


@contextmanager
def reserve_visit(path, *, context=None, preliminary=False, reopened=False, policy_sha256=None):
    """One exclusive, counted capture attempt. Only the new private session is changed."""
    path = Path(path)
    if path.is_symlink():
        fail('SESSION_SYMLINK_REJECTED')
    lock, temporary = Path(str(path) + '.lock'), Path(str(path) + '.next')
    with lock.open('x'):
        pass
    try:
        session = validate_session(read_json(path))
        if session['schemaVersion'] == 'window-session-3':
            label(context)
            if preliminary:
                if session['attempts'] or reopened or sum(session['preliminaryVisits'].values()) >= session['preliminaryBudget']:
                    fail('PRELIMINARY_BUDGET_EXHAUSTED_OR_CLOSED')
                counts, cap = session['preliminaryVisits'], 1
            else:
                if context not in session['preliminaryVisits']:
                    fail('PRELIMINARY_CONTEXT_REQUIRED')
                if type(policy_sha256) is not str or not re.fullmatch(r'[a-f0-9]{64}', policy_sha256):
                    fail('FINAL_POLICY_REQUIRED')
                if session['finalPolicySha256'] not in (None, policy_sha256):
                    fail('FINAL_POLICY_CHANGED')
                if reopened != (session['finalVisits'].get(context, 0) == 1):
                    fail('FINAL_REOPEN_CONFIRMATION_MISMATCH')
                counts, cap = session['finalVisits'], 2
            if counts.get(context, 0) >= cap or (context not in counts and len(counts) >= 16):
                fail('CONTEXT_VISIT_BUDGET_EXHAUSTED')
            counts[context] = counts.get(context, 0) + 1
            if not preliminary:
                session['finalPolicySha256'] = policy_sha256
                session['attempts'] += 1
        elif preliminary:
            fail('PHASE_BUDGET_SESSION_REQUIRED')
        else:
            if session['attempts'] >= 32:
                fail('WINDOW_SESSION_ATTEMPT_LIMIT')
            session['attempts'] += 1
        validate_session(session)
        with temporary.open('xb') as stream:
            stream.write(dump(session))
        temporary.replace(path)
        yield session
    finally:
        lock.unlink()


class ContextBinding(Binding):
    def __init__(self, session, spec, hwnd=None, owned_popup=False):
        self.session, self.spec = validate_session(session), spec
        if spec['kind'] == 'view':
            if session['schemaVersion'] != 'window-session-3':
                fail('VIEW_REQUIRES_VERSIONED_PHASE_SESSION')
            if owned_popup or hwnd not in (None, session['mainHwnd']):
                fail('VIEW_REQUIRES_PINNED_MAIN')
            hwnd = session['mainHwnd']
        if owned_popup:
            candidates = self.list_owned(session, spec)
            if len(candidates) != 1:
                fail('OWNED_CONTEXT_NOT_UNIQUE_OR_UNSUPPORTED')
            hwnd = candidates[0]
        super().__init__(session['expectedExe'], hwnd)
        check_version(self, session)

    @classmethod
    def list_owned(cls, session, spec):
        if spec['kind'] in ('main', 'view'):
            fail('OWNED_CHILD_CONTEXT_REQUIRED')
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
        self.check_environment()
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
        if self.spec['kind'] in ('main', 'view'):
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


def check_version(binding, session):
    if session['schemaVersion'] != 'window-session-3':
        return
    try:
        v = binding.api.GetFileVersionInfo(str(binding.expected), '\\')
        ms, ls = v['FileVersionMS'], v['FileVersionLS']
        version = f'{ms >> 16}.{ms & 65535}.{ls >> 16}.{ls & 65535}'
    except Exception:
        fail('APPLICATION_VERSION_UNAVAILABLE')
    if version != session['expectedVersion']:
        fail('APPLICATION_VERSION_CHANGED')


def collect_context(root, provider, guard, spec, seconds=2.0, clock=time.monotonic, before_labels=lambda: None):
    """Reuse one bounded collect. View Name reads wait for complete unique anchor proof."""
    from .scan import collect
    if spec['kind'] != 'view':
        return collect(root, provider, guard, seconds=seconds, clock=clock,
                       annotate=lambda c, n, a: read_label(provider, c, n, a, spec))
    pending, deadline = [], clock() + seconds
    def defer(control, node, ancestors):
        pending.append((control, node, ancestors))
        return empty_label()
    data, coverage = collect(root, provider, guard, seconds=seconds, clock=clock, annotate=defer)
    def check_view():
        if clock() >= deadline:
            fail('SCAN_DEADLINE')
        guard()
    validate_view(data, coverage, spec, check=check_view)
    before_labels()
    for rule in spec['nameRules']:
        if sum(selector_matches(rule['selector'], n, a) and view_scope(n, a, spec)
               for _, n, a in pending) > 1:
            fail('VIEW_LABEL_NOT_UNIQUE')
    for control, node, ancestors in pending:  # preorder: denied parents still suppress descendants
        if clock() >= deadline:
            fail('SCAN_DEADLINE')
        guard()
        provider.check_owner(control)
        if provider.password(control) is not False:
            fail('VIEW_PASSWORD_STATE_CHANGED')
        fresh = provider.structure(control)
        if fresh != {k: node[k] for k in ('type', 'automationId', 'className', 'isEnabled', 'isOffscreen')}:
            fail('VIEW_STRUCTURE_CHANGED')
        node['label'] = read_label(provider, control, node, ancestors, spec)
        if clock() >= deadline:
            fail('SCAN_DEADLINE')
        guard()
    return data, coverage


class SemanticProvider(Provider):
    def static_name(self, control):
        return control.Name  # Called only by validated static policy, never for text/window types.

    def command_keys(self, control):
        return control.AcceleratorKey, control.AccessKey


def capture_visit(session, policy, context_id, hwnd=None, owned_popup=False, reopened=False,
                  progress=lambda stage, completed: None, preliminary=False):
    from library_highlight.adapter import load_uia_backend_for_worker
    validate_policy(policy)
    spec = policy['contexts'].get(label(context_id))
    if spec is None:
        fail('CONTEXT_NOT_IN_POLICY')
    if preliminary and (session['schemaVersion'] != 'window-session-3' or any(c['nameRules'] for c in policy['contexts'].values())):
        fail('PRELIMINARY_MUST_DENY_NAMES')
    if session['schemaVersion'] == 'window-session-3' and not preliminary and session['finalPolicySha256'] != policy_hash(policy):
        fail('FINAL_POLICY_CHANGED')
    if spec['kind'] == 'view' and spec['viewRoot'] is None and not preliminary:
        fail('VIEW_ROOT_REQUIRED_FOR_FINAL')
    progress('binding', 0)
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
    if session['schemaVersion'] == 'window-session-3' and application['version'] != session['expectedVersion']:
        fail('APPLICATION_VERSION_CHANGED')
    data, coverage = collect_context(root, provider, binding.guard, spec,
                                     before_labels=lambda: check_version(binding, session))
    check_version(binding, session)
    binding.guard()
    result = {'schemaVersion': 'context-visit-1', 'contextId': context_id,
            'context': {'policyContexts': policy['contexts']}, 'application': application,
            'snapshot': data, 'coverage': coverage, 'visitId': uuid.uuid4().hex, 'sessionId': session['sessionId'],
            'reopenedConfirmed': reopened, 'policySha256': policy_hash(policy), 'scannerVersion': SEMANTIC_VERSION}
    if preliminary:
        result['purpose'] = 'preliminary'
    return result
