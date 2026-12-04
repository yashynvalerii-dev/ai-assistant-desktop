"""Offline integration of the existing Validator, Builder, Session and Executor."""
import copy
from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

from calculator_pilot.core import Rect
from calculator_tutor.engine import Engine, Executor, Journal, Observation, Stopped
from calculator_tutor.lesson import ResultObservation, VerificationStatus as Status
from calculator_tutor.portable import compile_lesson, digest
from examples.calculator_synthetic_fixture import bundle
from integrations.lesson_validator.lesson_validator import validate, _validate_legacy
from object_repository.data import dump, read_json
from test_calculator_tutor import InstantLease, PublicBackend


class SyntheticTarget:
    def __init__(self):
        self.state, self.invocations, self.pending = ('0', ''), [], None
        self.failure = None
        self.result = None

    def guard(self):
        if self.failure: raise ValueError(self.failure)

    bind = refresh_geometry = guard

    def foreground(self): return True

    def observe(self, step):
        self.guard()
        self.pending = step
        return Observation(Rect(0, 0, 20, 20), self.state, 10., step.control_id)

    def invoke(self, button):
        self.invocations.append(button)
        self.state = self.pending.after
        return True

    def read_state(self): return self.state

    def observe_result(self, key):
        return self.result or ResultObservation(self.state[0], 10., True, 'synthetic', key)


class PortableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = bundle()

    def setUp(self):
        self.lesson, self.passport, self.policy, self.visits = copy.deepcopy(self.fixture)

    def compile(self):
        return compile_lesson(dump(self.lesson), self.passport, self.policy, self.visits)

    def runtime(self, journal=None):
        plan = self.compile()
        target, stop = SyntheticTarget(), threading.Event()
        executor = Executor(target, PublicBackend(), stop, True, clock=lambda: 10.,
                            sleep=lambda _: None, lease_factory=InstantLease, simulation=True)
        return Engine(executor, journal, plan=plan), target

    def final_practice(self):
        engine, target = self.runtime()
        engine.session.index = 4
        engine.handle('bind')
        target.state = engine.session.step.before
        engine.handle('ready', True)
        engine.handle('show')
        engine.handle('practice')
        engine.handle('ready', True)
        return engine, target

    def test_portable_example_is_reproducible_and_pinned(self):
        path = Path(__file__).resolve().parents[1] / 'examples/calculator_9_plus_5.synthetic.json'
        self.assertEqual(read_json(path), self.lesson)
        self.assertEqual(len(self.compile().steps), 5)
        errors, warnings = validate(self.lesson, self.passport, policy=self.policy, visits=self.visits)
        self.assertEqual(errors, [])
        self.assertTrue(any('NOT_LIVE' in w for w in warnings))

    def test_complete_cycle_repeat_practice_verification_and_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = Journal(Path(tmp)/'events.jsonl', Path(tmp)/'state.json')
            engine, target = self.runtime(journal)
            engine.handle('bind')
            for index in range(5):
                step = engine.session.step
                target.state = step.before or ('0', '')  # learner prepares; no teacher reset
                engine.handle('ready', True)
                engine.handle('show')
                if index == 1:
                    engine.handle('repeat')
                    target.state = step.before
                    engine.handle('ready', True)
                    engine.handle('show')
                count = len(target.invocations)
                engine.handle('practice')
                target.state = step.before or ('0', '')
                engine.handle('ready', True)
                target.state = step.after  # simulated learner, not executor.invoke
                engine.handle('check')
                self.assertEqual(engine.session.verification_status, Status.VERIFIED if index == 4 else Status.UNKNOWN)
                if index < 4: engine.confirm_manual(True)
                engine.handle('next', True)
                self.assertEqual(len(target.invocations), count)
            self.assertEqual(engine.session.phase, 'complete')
            self.assertEqual(len(target.invocations), 6)
            events = [json.loads(line) for line in (Path(tmp)/'events.jsonl').read_text().splitlines()]
            self.assertTrue(all(e['verification_status'] == 'UNKNOWN' for e in events if e['op']=='manual_confirmation'))
            self.assertEqual(events[-1]['verification_status'], 'VERIFIED')
            self.assertEqual(events[-1]['confidence'], 'verified')
            state = read_json(Path(tmp)/'state.json')
            self.assertEqual(state['phase'], 'complete')
            self.assertEqual(state['verification_status'], 'VERIFIED')
            self.assertIs(state['auto_resume'], False)
            self.assertLess((Path(tmp)/'events.jsonl').stat().st_size, 65536)
            engine.handle('stop')
            self.assertEqual(read_json(Path(tmp)/'state.json')['phase'], 'stopped')
            self.assertTrue(engine.executor.stop_event.is_set())

    def test_three_result_states_and_privacy(self):
        for value, expected in [('14', Status.VERIFIED), ('5', Status.NOT_VERIFIED),
                                (None, Status.UNKNOWN), ('private document', Status.UNKNOWN)]:
            with self.subTest(value=value):
                engine, target = self.final_practice()
                key = engine.session.step.result_check.target_key
                target.result = ResultObservation(value, 10., True, 'synthetic', key)
                engine.handle('check')
                self.assertEqual(engine.session.verification_status, expected)
                self.assertNotIn('private document', json.dumps(list(engine.journal.events)))
                if expected == Status.NOT_VERIFIED:
                    with self.assertRaises(ValueError): engine.handle('next', True)
                elif expected == Status.UNKNOWN:
                    engine.handle('next', True)
                    self.assertEqual(engine.journal.events[-1]['confidence'], 'unknown')

    def test_untrusted_or_stale_observation_is_unknown(self):
        engine, target = self.final_practice()
        good = ResultObservation('14', 10., True, 'synthetic', engine.session.step.result_check.target_key)
        for value in (replace(good, captured=9.), replace(good, captured=11.),
                      replace(good, captured=True), replace(good, captured=float('nan')),
                      replace(good, scope_verified=False), replace(good, evidence_origin='native'),
                      replace(good, target_key='other'), {'display': '14'}):
            with self.subTest(value=value):
                target.result = value
                engine.handle('check')
                self.assertEqual(engine.session.verification_status, Status.UNKNOWN)
        target.observe_result = Mock(side_effect=RuntimeError('private message'))
        engine.handle('check')
        self.assertEqual(engine.session.verification_status, Status.UNKNOWN)

    def test_stop_and_guard_failure_during_result_read_never_verify(self):
        for reason in ('STOP', 'IDENTITY_CHANGED', 'FOREGROUND_CHANGED', 'TARGET_CHANGED'):
            with self.subTest(reason=reason):
                engine, target = self.final_practice()
                good = ResultObservation('14', 10., True, 'synthetic', engine.session.step.result_check.target_key)
                def reader(_):
                    if reason == 'STOP': engine.executor.stop_event.set()
                    else: target.failure = reason
                    return good
                target.observe_result = reader
                with self.assertRaises((ValueError, Stopped)): engine.handle('check')
                self.assertEqual(engine.session.phase, 'stopped')
                self.assertNotEqual(engine.session.verification_status, Status.VERIFIED)
                self.assertEqual(len(target.invocations), 1)

    def test_immutable_plan_explicit_simulation_and_step_membership(self):
        plan = self.compile()
        self.lesson['steps'][0]['label'] = 'edited after validation'
        self.assertNotEqual(plan.steps[0].label, self.lesson['steps'][0]['label'])
        with self.assertRaises(FrozenInstanceError): plan.steps[0].label = 'changed'
        executor = Executor(SyntheticTarget(), PublicBackend(), threading.Event())
        with self.assertRaisesRegex(ValueError, 'BLOCKED_REAL_PASSPORT'): Engine(executor, plan=plan)
        with self.assertRaises(ValueError): Engine(executor, plan=replace(plan, _seal=None))
        engine, target = self.runtime()
        with self.assertRaises(ValueError): engine.executor.fresh(replace(engine.session.step))
        engine.executor.allow_input = False
        engine.handle('bind'); engine.handle('ready', True)
        with self.assertRaisesRegex(ValueError, 'NOT_AUTHORIZED'): engine.handle('show')
        self.assertEqual(target.invocations, [])

    def test_stop_before_show_and_failed_journal_cancel_without_retry(self):
        engine, target = self.runtime()
        engine.handle('stop')
        with self.assertRaises(Stopped): engine.handle('show')
        self.assertEqual(target.invocations, [])
        engine, target = self.runtime()
        engine.journal.add = Mock(side_effect=OSError('private'))
        with self.assertRaises(OSError): engine.handle('bind')
        self.assertEqual(engine.session.phase, 'stopped')
        self.assertTrue(engine.executor.stop_event.is_set())

    def test_stop_during_hint_prevents_teacher_input(self):
        engine, target = self.runtime()
        engine.handle('bind'); engine.handle('ready', True)
        def lease_factory(backend):
            lease = InstantLease(backend)
            lease.after_start = engine.executor.stop_event.set
            return lease
        engine.executor.lease_factory = lease_factory
        with self.assertRaises(Stopped): engine.handle('show')
        self.assertEqual(target.invocations, [])
        self.assertEqual(engine.session.phase, 'stopped')
        self.assertIsNone(engine.executor.lease)

    def test_checkpoint_error_is_terminal_and_does_not_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = Journal(Path(tmp)/'events.jsonl', Path(tmp)/'state.json')
            engine, target = self.runtime(journal)
            # A pre-existing temporary file must never be overwritten as a workaround.
            (Path(tmp)/'state.next').write_text('reserved', encoding='utf-8')
            with self.assertRaises(FileExistsError): engine.handle('bind')
            self.assertEqual(engine.session.phase, 'stopped')
            self.assertTrue(engine.executor.stop_event.is_set())
            self.assertEqual(target.invocations, [])
            self.assertEqual((Path(tmp)/'state.next').read_text(), 'reserved')

    def test_invalid_portable_contracts_rejected(self):
        variants = [lambda l: l.update(extra='execute'), lambda l: l.update(applicationVersion='1.0'),
            lambda l: l.update(dataOrigin='reviewed'), lambda l: l.update(passportSha256='0'*64),
            lambda l: l['steps'][0].update(target='missing'),
            lambda l: l['steps'][1].update(id=l['steps'][0]['id']),
            lambda l: l['steps'][0]['demonstration'].update(action='exec'),
            lambda l: l['steps'][0]['demonstration'].update(durationMs=True),
            lambda l: l['steps'][0].update(before=['private','']),
            lambda l: l['steps'][4]['result_check'].update(expected='15'),
            lambda l: l['steps'][4]['result_check'].update(target=l['steps'][0]['target']),
            lambda l: l['steps'][0].update(verification={'mode':'typed'}),
            lambda l: l['steps'][0].update(reset=''), lambda l: l['steps'].pop()]
        for mutate in variants:
            with self.subTest(mutate=mutate):
                self.lesson = copy.deepcopy(self.fixture[0]); mutate(self.lesson)
                with self.assertRaises(ValueError): self.compile()
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b' '*65537):
            with self.assertRaises(ValueError): compile_lesson(raw,self.passport,self.policy,self.visits)

    def test_corrupt_evidence_or_forged_unique_passport_rejected(self):
        for defect in ('mixed_session','reopen','truncated','password','private','hidden','duplicate','changed_version','changed_policy'):
            with self.subTest(defect=defect):
                self.lesson, self.passport, self.policy, self.visits = copy.deepcopy(self.fixture)
                if defect=='mixed_session': self.visits[1]['sessionId']='b'*32
                elif defect=='reopen': self.visits[1]['reopenedConfirmed']=False
                elif defect=='truncated': self.visits[1]['coverage']['truncated']=True
                elif defect=='password': self.visits[1]['coverage']['excludedPasswordBranches']=1
                elif defect=='private': self.visits[0]['snapshot']['windows'][0]['elements'][0]['Name']='private'
                elif defect=='hidden': self.visits[1]['snapshot']['windows'][0]['elements'][0]['children'][0]['isOffscreen']=True
                elif defect=='duplicate': self.visits[1]['snapshot']['windows'][0]['elements'][0]['children'].append(copy.deepcopy(self.visits[1]['snapshot']['windows'][0]['elements'][0]['children'][0]))
                elif defect=='changed_version': self.visits[1]['application']['version']='1.0'
                else: self.policy['contexts']['main']['rootClass']='Changed'
                self.lesson['evidenceSha256']=digest(self.visits)
                self.lesson['contextPolicySha256']=digest(self.policy)
                with self.assertRaises(ValueError): self.compile()
        self.lesson, self.passport, self.policy, self.visits = copy.deepcopy(self.fixture)
        self.passport['objects'][self.lesson['steps'][0]['target']]['uniqueAcrossVisits']=False
        self.lesson['passportSha256']=digest(self.passport)
        with self.assertRaises(ValueError): self.compile()

    def test_missing_evidence_and_unreviewed_native_origin_blocked(self):
        errors,_=validate(self.lesson,self.passport)
        self.assertTrue(errors)
        self.passport['dataOrigin']='real'
        self.lesson['passportSha256']=digest(self.passport)
        with self.assertRaises(ValueError): self.compile()


class LegacyValidatorTests(unittest.TestCase):
    def test_existing_kit_rules_with_synthetic_legacy_inputs(self):
        lesson = dict(schemaVersion='0.1',application='test',applicationVersion='1.0',language='ru',title='test',steps=[dict(
            id='one',page='main',target='key',explanation='test',practice='test',reset='test',
            demonstration={'action':'highlight_then_click','durationMs':3500},verification={'mode':'manual'})])
        passport = {'schemaVersion':'0.1','pages':{'main':{'elements':{'key':1},'ambiguousAutomationIds':[]}},
            'catalog':{'key':{'candidateInteractive':True,'automationId':'button','pages':{'main':{'count':1,'enabledVisibleCount':1}}}}}
        self.assertEqual(validate(lesson,passport), _validate_legacy(lesson,passport))
        for defect in ('missing','ambiguous','exec','reset','duplicate','hidden','extra','bool_count'):
            l,p=copy.deepcopy(lesson),copy.deepcopy(passport)
            if defect=='missing': l['steps'][0]['target']='missing'
            elif defect=='ambiguous': p['pages']['main']['ambiguousAutomationIds']=['button']
            elif defect=='exec': l['steps'][0]['demonstration']['action']='exec'
            elif defect=='reset': l['steps'][0]['reset']=''
            elif defect=='duplicate': l['steps'].append(copy.deepcopy(l['steps'][0]))
            elif defect=='hidden': p['catalog']['key']['pages']['main']['enabledVisibleCount']=0
            elif defect=='bool_count': p['catalog']['key']['pages']['main']['count']=True
            else: l['extra']='bad'
            with self.subTest(defect=defect): self.assertTrue(validate(l,p)[0])


if __name__ == '__main__': unittest.main()
