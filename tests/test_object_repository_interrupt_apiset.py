"""Documented QueryInterruptTime resolver with mock DLLs only; no native calls."""
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from object_repository.environment import NativeEnvironment,EnvironmentGuard,REALTIME_APISET
from object_repository import diagnostics as d
from test_object_repository_api_preparation import dlls
from test_object_repository_environment_diagnostics import native_fixture


def modules(primary=True):
    values=dlls();values[REALTIME_APISET]=SimpleNamespace(QueryInterruptTime=Mock())
    if not primary:delattr(values['kernel32'],'QueryInterruptTime')
    return values


def resolve(values):
    with patch('ctypes.WinDLL',side_effect=lambda n,**kw:values[n]) as load:
        result=NativeEnvironment()
    return result,load


class InterruptApiSetTests(unittest.TestCase):
    def test_primary_success_never_loads_contract(self):
        values=modules();native,load=resolve(values)
        self.assertEqual(native.interrupt_time_source,'KERNEL32')
        self.assertIs(native.biased,values['kernel32'].QueryInterruptTime)
        self.assertEqual(load.call_count,3)
        values[REALTIME_APISET].QueryInterruptTime.assert_not_called()

    def test_documented_contract_resolves_exact_same_function_abi_without_calls(self):
        import ctypes as c
        values=modules(False);native,load=resolve(values)
        self.assertEqual(native.interrupt_time_source,'REALTIME_APISET_L1_1_1')
        self.assertEqual([x.args[0] for x in load.call_args_list],['user32','kernel32','wtsapi32',REALTIME_APISET])
        self.assertIs(native.biased,values[REALTIME_APISET].QueryInterruptTime)
        self.assertEqual(native.biased.argtypes,[c.POINTER(c.c_ulonglong)])
        self.assertIsNone(native.biased.restype)
        for dll in values.values():
            for fn in vars(dll).values():fn.assert_not_called()

    def test_contract_load_failure_or_malformed_loader_stops_once(self):
        for malformed in (False,True):
            values=modules(False)
            def load(name,**kwargs):
                if name==REALTIME_APISET:
                    if malformed:return None
                    raise OSError('private')
                return values[name]
            with patch('ctypes.WinDLL',side_effect=load) as loader:
                with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
            self.assertEqual(error.exception.environment_api_step,'DLL_LOAD_REALTIME_APISET')
            self.assertEqual(loader.call_count,4)

    def test_both_exports_unavailable_or_noncallable_fail_closed(self):
        for mode in ('missing','noncallable'):
            values=modules(False)
            if mode=='missing':delattr(values[REALTIME_APISET],'QueryInterruptTime')
            else:values[REALTIME_APISET].QueryInterruptTime=None
            with self.assertRaises(d.EnvironmentPause) as error:resolve(values)
            self.assertEqual(error.exception.environment_api_step,'EXPORT_QUERY_INTERRUPT_TIME_APISET')

    def test_bad_primary_signature_does_not_trigger_alternate(self):
        values=modules()
        class BadSignature:
            def __call__(self,*args):raise AssertionError('No calls')
            def __setattr__(self,k,v):raise TypeError('private')
        values['kernel32'].QueryInterruptTime=BadSignature()
        with patch('ctypes.WinDLL',side_effect=lambda n,**kw:values[n]) as load:
            with self.assertRaises(d.EnvironmentPause) as error:NativeEnvironment()
        self.assertEqual(error.exception.environment_api_step,'SIGNATURE_QUERY_INTERRUPT_TIME')
        self.assertEqual(load.call_count,3)

    def test_bad_contract_signature_is_not_ignored(self):
        values=modules(False)
        class BadSignature:
            def __call__(self,*args):raise AssertionError('No calls')
            def __setattr__(self,k,v):raise TypeError('private')
        values[REALTIME_APISET].QueryInterruptTime=BadSignature()
        with self.assertRaises(d.EnvironmentPause) as error:resolve(values)
        self.assertEqual(error.exception.environment_api_step,'SIGNATURE_QUERY_INTERRUPT_TIME_APISET')

    def test_unbiased_is_still_required_and_not_replaced_by_another_clock(self):
        values=modules(False);delattr(values['kernel32'],'QueryUnbiasedInterruptTime')
        with self.assertRaises(d.EnvironmentPause) as error:resolve(values)
        self.assertEqual(error.exception.environment_api_step,'EXPORT_QUERY_UNBIASED_INTERRUPT_TIME')
        values[REALTIME_APISET].QueryInterruptTime.assert_not_called()

    def test_unwritten_or_zero_stub_clock_cannot_produce_ready(self):
        for field in ('biased','unbiased','zero','all_zero'):
            native=native_fixture()
            if field=='biased':native.biased.side_effect=lambda p:None
            if field=='unbiased':native.unbiased.side_effect=lambda p:True
            if field=='zero':native.biased.side_effect=lambda p:setattr(p._obj,'value',0)
            if field=='all_zero':
                native.biased.side_effect=lambda p:setattr(p._obj,'value',0)
                native.unbiased.side_effect=lambda p:setattr(p._obj,'value',0) or True
            with self.assertRaises(d.EnvironmentPause) as error:EnvironmentGuard(native).check(force=True)
            self.assertEqual(error.exception.environment_subreason,'CLOCK_SAMPLE_WINDOW' if field=='zero' else 'CLOCK_QUERY')

    def test_sleep_bias_and_current_session_guards_unchanged_for_both_routes(self):
        for primary in (True,False):
            for sleep in (False,True):
                native,_=resolve(modules(primary));fixture=native_fixture()
                native.query,native.free,native.thread,native.desktop,native.info=fixture.query,fixture.free,fixture.thread,fixture.desktop,fixture.info
                unbiased=iter((100_000_000,100_000_010,110_000_000,110_000_010))
                biased=iter((100_000_005,140_000_005 if sleep else 110_000_005))
                native.unbiased.side_effect=lambda p:setattr(p._obj,'value',next(unbiased)) or True
                native.biased.side_effect=lambda p:setattr(p._obj,'value',next(biased))
                guard=EnvironmentGuard(native);guard.check(force=True)
                if sleep:
                    with self.assertRaisesRegex(ValueError,'PAUSE_RESUME_DETECTED'):guard.check(force=True)
                else:guard.check(force=True)
            native=native_fixture()
            def non_input(handle,kind,value,size,needed):
                value._obj.value=0;needed._obj.value=size;return True
            native.info.side_effect=non_input
            with self.assertRaisesRegex(ValueError,'PAUSE_LOCKED_OR_SECURE_DESKTOP'):EnvironmentGuard(native).check(force=True)

    def test_report_origin_is_closed_preparation_evidence_not_capability(self):
        for source in d.INTERRUPT_TIME_SOURCES:
            report=dict(d.environment_report(),checkScope='API_PREPARATION',interruptTimeSource=source)
            d.validate_environment_report(report)
        for extra in (dict(interruptTimeSource='PRIVATE'),dict(interruptTimeSource='KERNEL32'),dict(checkScope='API_PREPARATION',interruptTimeSource=123)):
            with self.assertRaises(ValueError):d.validate_environment_report(dict(d.environment_report(),**extra))
        for step in ('DLL_LOAD_REALTIME_APISET','EXPORT_QUERY_INTERRUPT_TIME_APISET','SIGNATURE_QUERY_INTERRUPT_TIME_APISET'):
            error=d.parse_worker_diagnostic(d.worker_diagnostic(d.EnvironmentPause('API_RESOLUTION',step),'binding',0).encode())
            self.assertEqual(d.environment_report(error)['environmentApiStep'],step)
        for bad in ('private path','KERNELBASE',object()):
            with self.assertRaises(ValueError):d.validate_environment_report(dict(d.environment_report(),checkScope='API_PREPARATION',interruptTimeSource=bad))

    def test_missing_contract_stays_sticky_and_never_uses_other_modules(self):
        values=modules(False)
        with patch('ctypes.WinDLL',side_effect=lambda n,**kw:values[n] if n!=REALTIME_APISET else None) as load:
            guard=EnvironmentGuard()
            for _ in range(2):
                with self.assertRaises(d.EnvironmentPause):guard.check(force=True)
            self.assertEqual(load.call_count,4)
            self.assertEqual({x.args[0] for x in load.call_args_list},{'user32','kernel32','wtsapi32',REALTIME_APISET})
