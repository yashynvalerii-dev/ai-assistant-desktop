"""Read-only owned-context binding over the existing Binding/Provider and collector."""
import uuid
import math
import re
import time
from contextlib import contextmanager
from pathlib import Path

from .data import dump, fail, label, read_json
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
        if session['attempts'] >= 32:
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
        if owned_popup:
            candidates = self.list_owned(session, spec)
            if len(candidates) != 1:
                fail('OWNED_CONTEXT_NOT_UNIQUE_OR_UNSUPPORTED')
            hwnd = candidates[0]
        super().__init__(session['expectedExe'], hwnd)

    @classmethod
    def list_owned(cls, session, spec):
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
    binding.guard()
    return {'schemaVersion': 'context-visit-1', 'contextId': context_id,
            'context': {'policyContexts': policy['contexts']}, 'application': application,
            'snapshot': data, 'coverage': coverage, 'visitId': uuid.uuid4().hex, 'sessionId': session['sessionId'],
            'reopenedConfirmed': reopened, 'policySha256': policy_hash(policy), 'scannerVersion': SEMANTIC_VERSION}
