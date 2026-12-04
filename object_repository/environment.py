"""Current-session availability only; no hooks, desktop switching or user data.

Native calls occur only after explicit construction/check in an approved worker.
"""
import time
import math
from .data import fail
from .diagnostics import EnvironmentPause


REALTIME_APISET = 'api-ms-win-core-realtime-l1-1-1.dll'
CLOCK_UNWRITTEN = (1 << 64) - 1


class NativeEnvironment:
    def __init__(self):
        try:
            import ctypes as c
            from ctypes import wintypes as w
            self.c, self.w = c, w
        except Exception:
            raise EnvironmentPause('API_RESOLUTION', 'CTYPES_IMPORT') from None
        user = self.load(c, 'user32', 'DLL_LOAD_USER32')
        kernel = self.load(c, 'kernel32', 'DLL_LOAD_KERNEL32')
        wts = self.load(c, 'wtsapi32', 'DLL_LOAD_WTSAPI32')
        self.thread = self.prepare(kernel, 'GetCurrentThreadId', lambda: ([], w.DWORD),
            'EXPORT_GET_CURRENT_THREAD_ID', 'SIGNATURE_GET_CURRENT_THREAD_ID')
        self.desktop = self.prepare(user, 'GetThreadDesktop', lambda: ([w.DWORD], w.HANDLE),
            'EXPORT_GET_THREAD_DESKTOP', 'SIGNATURE_GET_THREAD_DESKTOP')
        self.info = self.prepare(user, 'GetUserObjectInformationW',
            lambda: ([w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)],w.BOOL),
            'EXPORT_GET_USER_OBJECT_INFORMATION_W', 'SIGNATURE_GET_USER_OBJECT_INFORMATION_W')
        self.query = self.prepare(wts, 'WTSQuerySessionInformationW',
            lambda: ([w.HANDLE,w.DWORD,c.c_int,c.POINTER(c.c_void_p),c.POINTER(w.DWORD)],w.BOOL),
            'EXPORT_WTS_QUERY_SESSION_INFORMATION_W', 'SIGNATURE_WTS_QUERY_SESSION_INFORMATION_W')
        self.free = self.prepare(wts, 'WTSFreeMemory', lambda: ([c.c_void_p],None),
            'EXPORT_WTS_FREE_MEMORY', 'SIGNATURE_WTS_FREE_MEMORY')
        self.biased, self.interrupt_time_source = self.prepare_interrupt_time(c, kernel)
        self.unbiased = self.prepare(kernel, 'QueryUnbiasedInterruptTime', lambda: ([c.POINTER(c.c_ulonglong)],w.BOOL),
            'EXPORT_QUERY_UNBIASED_INTERRUPT_TIME', 'SIGNATURE_QUERY_UNBIASED_INTERRUPT_TIME')

    @classmethod
    def prepare_interrupt_time(cls, c, kernel):
        signature = lambda: ([c.POINTER(c.c_ulonglong)],None)
        try:
            fn = cls.prepare(kernel, 'QueryInterruptTime', signature,
                'EXPORT_QUERY_INTERRUPT_TIME', 'SIGNATURE_QUERY_INTERRUPT_TIME')
            return fn, 'KERNEL32'
        except EnvironmentPause as error:
            # Only a missing/noncallable primary export allows the one documented
            # alternate. Signature/type/setup errors are never bypassed.
            if error.environment_api_step != 'EXPORT_QUERY_INTERRUPT_TIME':
                raise
        contract = cls.load(c, REALTIME_APISET, 'DLL_LOAD_REALTIME_APISET')
        fn = cls.prepare(contract, 'QueryInterruptTime', signature,
            'EXPORT_QUERY_INTERRUPT_TIME_APISET', 'SIGNATURE_QUERY_INTERRUPT_TIME_APISET')
        return fn, 'REALTIME_APISET_L1_1_1'

    @staticmethod
    def load(c, name, step):
        try:
            dll = c.WinDLL(name, use_last_error=True)
            if dll is None:
                raise ValueError()
            return dll
        except Exception:
            raise EnvironmentPause('API_RESOLUTION', step) from None

    @staticmethod
    def prepare(dll, name, signature, export_step, signature_step):
        try:
            fn = getattr(dll, name)
            if not callable(fn):
                raise ValueError()
        except Exception:
            raise EnvironmentPause('API_RESOLUTION', export_step) from None
        try:
            args, result = signature()
            fn.argtypes = args
            fn.restype = result
            if fn.argtypes != args or fn.restype is not result:
                raise ValueError()
            return fn
        except Exception:
            raise EnvironmentPause('API_RESOLUTION', signature_step) from None

    @staticmethod
    def call(subreason, fn, *args):
        try:
            return fn(*args)
        except Exception:
            raise EnvironmentPause(subreason) from None

    def sample(self):
        c,w = self.c,self.w
        ptr,size = c.c_void_p(),w.DWORD()
        primary_error = None
        try:
            if not self.call('WTS_QUERY',self.query,None,0xFFFFFFFF,8,c.byref(ptr),c.byref(size)): # current session / WTSConnectState only
                raise EnvironmentPause('WTS_QUERY')
            if size.value != c.sizeof(c.c_int) or not ptr.value:
                raise EnvironmentPause('WTS_SHAPE')
            state = c.cast(ptr,c.POINTER(c.c_int)).contents.value
            if state not in range(10): raise EnvironmentPause('WTS_SHAPE')
            active = state == 0 # WTSActive
        except Exception as error:
            primary_error = error
            raise
        finally:
            if ptr.value:
                try:
                    self.call('WTS_RELEASE',self.free,ptr)
                except EnvironmentPause:
                    if primary_error is None:
                        raise
        thread = self.call('DESKTOP_HANDLE',self.thread)
        desktop = self.call('DESKTOP_HANDLE',self.desktop,thread) if thread else None
        if not desktop: raise EnvironmentPause('DESKTOP_HANDLE')
        receiving,needed = w.BOOL(),w.DWORD()
        if not self.call('DESKTOP_IO_QUERY',self.info,desktop,6,c.byref(receiving),c.sizeof(receiving),c.byref(needed)):
            raise EnvironmentPause('DESKTOP_IO_QUERY')
        if needed.value != c.sizeof(receiving):
            raise EnvironmentPause('DESKTOP_IO_SHAPE')
        a,b,d = (c.c_ulonglong(CLOCK_UNWRITTEN) for _ in range(3))
        if not self.call('CLOCK_QUERY',self.unbiased,c.byref(a)) or a.value == CLOCK_UNWRITTEN:
            raise EnvironmentPause('CLOCK_QUERY')
        self.call('CLOCK_QUERY',self.biased,c.byref(b)) # VOID return, never interpret as BOOL
        if b.value == CLOCK_UNWRITTEN: raise EnvironmentPause('CLOCK_QUERY')
        if not self.call('CLOCK_QUERY',self.unbiased,c.byref(d)) or d.value == CLOCK_UNWRITTEN:
            raise EnvironmentPause('CLOCK_QUERY')
        if a.value == b.value == d.value == 0:
            raise EnvironmentPause('CLOCK_QUERY')
        if b.value < a.value or d.value < a.value:
            raise EnvironmentPause('CLOCK_SAMPLE_WINDOW')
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
        self.environment_subreason = None
        self.environment_api_step = None

    def check(self, force=False):
        if self.paused:
            if self.paused == 'PAUSE_ENVIRONMENT_UNKNOWN': raise EnvironmentPause(self.environment_subreason, self.environment_api_step)
            fail(self.paused)
        try:
            now=NativeEnvironment.call('CLOCK_QUERY',self.clock)
            if type(now) not in (int,float) or not math.isfinite(now):
                raise EnvironmentPause('SAMPLE_SHAPE')
            if not force and self.last is not None and 0 <= now-self.last < .1: return
            if self.backend is None: self.backend=NativeEnvironment()
            value=self.backend.sample()
            if (type(value) is not dict or set(value) != {'active','inputDesktop','unbiasedBefore','biased','unbiasedAfter'}
                    or type(value['active']) is not bool or type(value['inputDesktop']) is not bool
                    or any(type(value[k]) is not int or value[k]<0 for k in ('unbiasedBefore','biased','unbiasedAfter'))):
                raise EnvironmentPause('SAMPLE_SHAPE')
            a,b,d=value['unbiasedBefore'],value['biased'],value['unbiasedAfter']
            if a>d or d-a>2_500_000: raise EnvironmentPause('CLOCK_SAMPLE_WINDOW') # sample uncertainty >250ms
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
            if type(error) is EnvironmentPause:
                self.paused = 'PAUSE_ENVIRONMENT_UNKNOWN'
                self.environment_subreason = error.environment_subreason
                self.environment_api_step = error.environment_api_step
                raise EnvironmentPause(self.environment_subreason, self.environment_api_step) from None
            code=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
            self.paused=code if type(code) is str and code in known else 'PAUSE_ENVIRONMENT_UNKNOWN'
            if self.paused == 'PAUSE_ENVIRONMENT_UNKNOWN':
                self.environment_subreason = 'UNKNOWN'
                raise EnvironmentPause('UNKNOWN') from None
            fail(self.paused)
