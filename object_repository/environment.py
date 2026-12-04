"""Current-session availability only; no hooks, desktop switching or user data.

Native calls occur only after explicit construction/check in an approved worker.
"""
import time
from .data import fail


class NativeEnvironment:
    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w
        self.c, self.w = c, w
        user, kernel, wts = (c.WinDLL(n, use_last_error=True) for n in ('user32', 'kernel32', 'wtsapi32'))
        def api(dll, name, args, result):
            fn = getattr(dll, name); fn.argtypes, fn.restype = args, result
            return fn
        self.thread = api(kernel,'GetCurrentThreadId',[],w.DWORD)
        self.desktop = api(user,'GetThreadDesktop',[w.DWORD],w.HANDLE)
        self.info = api(user,'GetUserObjectInformationW',[w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)],w.BOOL)
        self.query = api(wts,'WTSQuerySessionInformationW',[w.HANDLE,w.DWORD,c.c_int,c.POINTER(c.c_void_p),c.POINTER(w.DWORD)],w.BOOL)
        self.free = api(wts,'WTSFreeMemory',[c.c_void_p],None)
        self.biased = api(kernel,'QueryInterruptTime',[c.POINTER(c.c_ulonglong)],None)
        self.unbiased = api(kernel,'QueryUnbiasedInterruptTime',[c.POINTER(c.c_ulonglong)],w.BOOL)

    def sample(self):
        c,w = self.c,self.w
        ptr,size = c.c_void_p(),w.DWORD()
        try:
            if not self.query(None,0xFFFFFFFF,8,c.byref(ptr),c.byref(size)): # current session / WTSConnectState only
                raise ValueError('PAUSE_ENVIRONMENT_UNKNOWN')
            if size.value != c.sizeof(c.c_int) or not ptr.value:
                raise ValueError('PAUSE_ENVIRONMENT_UNKNOWN')
            active = c.cast(ptr,c.POINTER(c.c_int)).contents.value == 0 # WTSActive
        finally:
            if ptr.value: self.free(ptr)
        desktop = self.desktop(self.thread()) # borrowed current-thread desktop; do not close
        receiving,needed = w.BOOL(),w.DWORD()
        if not desktop or not self.info(desktop,6,c.byref(receiving),c.sizeof(receiving),c.byref(needed)) or needed.value!=c.sizeof(receiving): # UOI_IO, not NAME
            raise ValueError('PAUSE_ENVIRONMENT_UNKNOWN')
        a,b,d = c.c_ulonglong(),c.c_ulonglong(),c.c_ulonglong()
        if not self.unbiased(c.byref(a)): raise ValueError('PAUSE_ENVIRONMENT_UNKNOWN')
        self.biased(c.byref(b))
        if not self.unbiased(c.byref(d)): raise ValueError('PAUSE_ENVIRONMENT_UNKNOWN')
        return {'active':active,'inputDesktop':bool(receiving.value),
                'unbiasedBefore':a.value,'biased':b.value,'unbiasedAfter':d.value}


class EnvironmentGuard:
    """Sticky pause. No automatic retry/resume or reset of an existing session.

    Cache at most100ms to avoid WTS queries on every UIA property. Existing native
    foreground/owner guards still run every time. Phase boundaries force a read.
    """
    def __init__(self, backend=None, clock=time.monotonic):
        self.backend, self.clock = backend,clock
        self.previous, self.last, self.paused = None,None,None

    def check(self, force=False):
        if self.paused: fail(self.paused)
        now=self.clock()
        if not force and self.last is not None and 0 <= now-self.last < .1: return
        try:
            if self.backend is None: self.backend=NativeEnvironment()
            value=self.backend.sample()
            if (type(value) is not dict or set(value) != {'active','inputDesktop','unbiasedBefore','biased','unbiasedAfter'}
                    or type(value['active']) is not bool or type(value['inputDesktop']) is not bool
                    or any(type(value[k]) is not int or value[k]<0 for k in ('unbiasedBefore','biased','unbiasedAfter'))):
                fail('PAUSE_ENVIRONMENT_UNKNOWN')
            a,b,d=value['unbiasedBefore'],value['biased'],value['unbiasedAfter']
            if a>d or d-a>2_500_000: fail('PAUSE_ENVIRONMENT_UNKNOWN') # sample uncertainty >250ms
            low,high=b-d,b-a
            if self.previous:
                old_b,old_d,old_low,old_high=self.previous
                if b<old_b or a<old_d: fail('PAUSE_CLOCK_DISCONTINUITY')
                if low-old_high>20_000_000: fail('PAUSE_RESUME_DETECTED') # >2s sleep bias increase
            if not value['active']: fail('PAUSE_SESSION_NOT_ACTIVE')
            if not value['inputDesktop']: fail('PAUSE_LOCKED_OR_SECURE_DESKTOP')
            self.previous,self.last=(b,d,low,high),now
        except Exception as error:
            known={'PAUSE_ENVIRONMENT_UNKNOWN','PAUSE_CLOCK_DISCONTINUITY','PAUSE_RESUME_DETECTED',
                   'PAUSE_SESSION_NOT_ACTIVE','PAUSE_LOCKED_OR_SECURE_DESKTOP'}
            code=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
            self.paused=code if type(code) is str and code in known else 'PAUSE_ENVIRONMENT_UNKNOWN'
            fail(self.paused)
