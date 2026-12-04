"""Bounded ownership diagnostic, never permission to capture a popup or act."""
import time
from pathlib import Path
from .data import fail

KINDS=frozenset(('MAIN','OWNED_POPUP','FOREIGN','UNKNOWN','CHANGED'))


def validate_result(value):
    if (type(value) is not dict or set(value)!={'schemaVersion','foregroundKind','captureAuthorized'}
            or value['schemaVersion']!='foreground-diagnostic-1'
            or type(value['foregroundKind']) is not str or value['foregroundKind'] not in KINDS
            or value['captureAuthorized'] is not False):
        fail('INVALID_FOREGROUND_DIAGNOSTIC')
    return value


def classify(gui, process, session, verify_main, environment, clock=time.monotonic):
    """Read only current foreground PID and bounded same-process GW_OWNER chain.

    Foreign PID => no class/exe/name queries on that process/window. Owned proof
    requires stable main identity/version and two equal bounded observations.
    """
    environment.check(force=True)
    verify_main()
    started=clock()
    def observe():
        h=gui.GetForegroundWindow()
        foreground=h
        if not h or not gui.IsWindow(h): return 'UNKNOWN',foreground,()
        if process.GetWindowThreadProcessId(h)[1]!=session['pid']: return 'FOREIGN',h,()
        if h==session['mainHwnd']: return 'MAIN',h,(h,)
        chain,seen=[],set()
        while h!=session['mainHwnd']:
            if clock()-started>2 or not h or h in seen or len(chain)>=8:
                return 'UNKNOWN',foreground,()
            seen.add(h)
            if not gui.IsWindow(h) or process.GetWindowThreadProcessId(h)[1]!=session['pid']:
                return 'UNKNOWN',foreground,()
            if gui.GetAncestor(h,2)!=h or not gui.IsWindowVisible(h) or gui.IsIconic(h):
                return 'UNKNOWN',foreground,()
            chain.append(h)
            h=gui.GetWindow(h,4) # GW_OWNER only, no enumeration or siblings
        return 'OWNED_POPUP',foreground,tuple(chain)
    first=observe()
    verify_main()
    second=observe()
    last_h=gui.GetForegroundWindow()
    environment.check(force=True)
    verify_main()
    kind=first[0] if first==second and first[1]==last_h and clock()-started<=2 else 'CHANGED'
    return validate_result({'schemaVersion':'foreground-diagnostic-1','foregroundKind':kind,'captureAuthorized':False})


def inspect_foreground(session,spec):
    # Native imports only inside the explicitly approved worker operation.
    import psutil,win32gui,win32process,win32api
    from .contexts import ContextBinding,check_version,validate_session
    from .environment import EnvironmentGuard
    validate_session(session)
    bound=ContextBinding.__new__(ContextBinding)
    bound.session,bound.gui,bound.process,bound.psutil,bound.api=session,win32gui,win32process,psutil,win32api
    bound.expected=Path(session['expectedExe']).resolve(strict=True)
    def verify():
        bound.check_main()
        check_version(bound,session)
        if win32gui.GetClassName(session['mainHwnd'])!=spec['rootClass']:
            fail('CONTEXT_ROOT_CLASS_MISMATCH')
    return classify(win32gui,win32process,session,verify,EnvironmentGuard())
