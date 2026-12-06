"""Crash/failure injection against filesystem fixtures; never native GUI/API calls."""
import copy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from calculator_tutor.engine import Engine, Executor, Journal
from calculator_tutor.lesson import ResultObservation, VerificationStatus as Status
from calculator_tutor.portable import compile_lesson, digest
from examples.calculator_synthetic_fixture import bundle
from integrations.lesson_validator.lesson_validator import validate
from object_repository.data import dump, read_json
from test_calculator_tutor import InstantLease, PublicBackend
from test_portable_lesson import SyntheticTarget


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lesson, passport, policy, visits = bundle()
        cls.plan = compile_lesson(dump(lesson), passport, policy, visits)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path, self.cache = Path(self.tmp.name)/'events.jsonl', Path(self.tmp.name)/'state.json'
        self.journal = Journal(self.path, self.cache)
        self.target = SyntheticTarget()
        self.executor = Executor(self.target, PublicBackend(), threading.Event(), True,
            clock=lambda:10., sleep=lambda _:None, lease_factory=InstantLease, simulation=True)
        self.engine = Engine(self.executor, self.journal, plan=self.plan)

    def test_checkpoint_failure_keeps_committed_events_and_old_cache_until_rebuilt(self):
        self.engine.handle('bind')
        old = copy.deepcopy(self.journal.checkpoint)
        write = Journal._atomic_write
        def fail_cache(path, data):
            if path == self.cache: raise OSError('injected')
            write(path, data)
        with patch.object(Journal, '_atomic_write', side_effect=fail_cache):
            with self.assertRaises(OSError): self.engine.handle('ready', True)
        self.assertEqual(self.journal.sequence, 2)
        self.assertEqual(self.journal.checkpoint, old)
        self.assertEqual(read_json(self.cache), old)
        self.assertEqual(self.engine.session.phase, 'stopped')
        self.assertTrue(self.executor.stop_event.is_set())
        self.assertEqual(self.target.invocations, [])
        raw = self.path.read_bytes()
        repaired = Journal.rebuild_checkpoint(self.path, self.cache, self.plan)
        self.assertEqual(repaired['sequence'], 2)
        self.assertEqual(repaired['verification_status'], 'UNKNOWN')
        self.assertIs(repaired['auto_resume'], False)
        self.assertEqual(Journal.rebuild_checkpoint(self.path,self.cache,self.plan), repaired)
        self.assertEqual(self.path.read_bytes(), raw)
        with self.assertRaises(ValueError): self.journal.add('check',self.engine.session,'ok')

    def test_replace_failure_preserves_previous_journal_memory_and_checkpoint(self):
        self.engine.handle('bind')
        old_raw, old_state = self.path.read_bytes(), self.cache.read_bytes()
        with patch('calculator_tutor.engine.os.replace', side_effect=OSError('injected')):
            with self.assertRaises(OSError): self.engine.handle('ready', True)
        self.assertEqual(self.path.read_bytes(), old_raw)
        self.assertEqual(self.cache.read_bytes(), old_state)
        self.assertEqual(self.journal.sequence, 1)
        self.assertEqual(len(self.journal.events), 1)
        self.assertEqual(list(self.path.parent.glob('*.tmp')), [])
        self.assertEqual(self.engine.session.phase,'stopped')

    def test_fsync_failure_and_short_write_never_replace_authority(self):
        self.engine.handle('bind')
        raw = self.path.read_bytes()
        with patch('calculator_tutor.engine.os.fsync', side_effect=OSError('injected')):
            with self.assertRaises(OSError): Journal._atomic_write(self.path,b'incomplete')
        import os
        fdopen = os.fdopen
        class ShortWriter:
            def __init__(self, fd, mode): self.real = fdopen(fd, mode)
            def __enter__(self): return self
            def __exit__(self, *args): self.real.close()
            def write(self, data): return self.real.write(data[:2])
        with patch('calculator_tutor.engine.os.fdopen', side_effect=ShortWriter):
            with self.assertRaises(OSError): Journal._atomic_write(self.path,b'incomplete')
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(list(self.path.parent.glob('*.tmp')), [])

    def test_crash_after_authority_replace_is_recoverable_without_action_replay(self):
        self.engine.handle('bind')
        with patch.object(Journal, '_derive', side_effect=RuntimeError('injected crash boundary')):
            with self.assertRaises(RuntimeError): self.engine.handle('ready', True)
        self.cache.write_text('broken cache',encoding='utf-8')
        repaired = Journal.rebuild_checkpoint(self.path,self.cache,self.plan)
        self.assertEqual(repaired['phase'],'ready')  # last durable history, not live authorization
        self.assertIs(repaired['auto_resume'],False)
        self.assertEqual(self.engine.session.phase,'stopped')
        self.assertEqual(self.target.invocations,[])

    def test_stop_commits_stopped_checkpoint_and_can_be_rebuilt(self):
        self.engine.handle('bind')
        self.engine.handle('stop')
        self.assertEqual(self.journal.checkpoint['phase'],'stopped')
        self.cache.unlink()
        result=Journal.rebuild_checkpoint(self.path,self.cache,self.plan)
        self.assertEqual(result,self.journal.checkpoint)
        self.assertEqual(result['verification_status'],'UNKNOWN')
        self.assertTrue(self.executor.stop_event.is_set())

    def test_verified_typed_history_is_preserved_without_auto_resume(self):
        self.engine.session.index=4
        step=self.engine.session.step
        self.engine.handle('bind')
        self.target.state=step.before
        self.engine.handle('ready',True); self.engine.handle('show')
        self.engine.handle('practice'); self.engine.handle('ready',True)
        self.engine.handle('check'); self.engine.handle('next',True)
        result=Journal.rebuild_checkpoint(self.path,self.cache,self.plan)
        self.assertEqual(result['verification_status'],'VERIFIED')
        self.assertEqual(result['phase'],'complete')
        self.assertIs(result['auto_resume'],False)
        self.assertEqual(len(self.target.invocations),1)

    def test_stop_remains_effective_when_its_write_fails(self):
        self.engine.handle('bind')
        with patch.object(Journal,'_atomic_write',side_effect=OSError('injected')):
            with self.assertRaises(OSError): self.engine.handle('stop')
        self.assertEqual(self.engine.session.phase,'stopped')
        self.assertTrue(self.executor.stop_event.is_set())
        self.assertEqual(self.target.invocations,[])
        self.assertEqual(Journal.rebuild_checkpoint(self.path,self.cache,self.plan)['phase'],'restore')

    def test_partial_or_malformed_authority_is_rejected_without_using_cache(self):
        self.engine.handle('bind')
        old_cache = self.cache.read_bytes()
        event = json.loads(self.path.read_text().splitlines()[0])
        mutations = [lambda e:e.update(sequence=True),lambda e:e['state'].update(sequence=True),
            lambda e:e.update(extra='private'),lambda e:e['state'].update(extra='private'),
            lambda e:e.update(session_id='b'*32),lambda e:e.update(verification_status='VERIFIED'),
            lambda e:e['state'].update(verification_status='VERIFIED'),lambda e:e['state'].update(auto_resume=True),
            lambda e:e.update(lesson_sha256='0'*64)]
        corrupt=[b'{',b'{}',b'{}\n',b'{"sequence":1,"sequence":1}\n']
        for mutate in mutations:
            value=copy.deepcopy(event); mutate(value); corrupt.append(dump(value))
        corrupt.append(dump(event)+dump(event))  # duplicate sequence cannot be replayed
        for data in corrupt:
            with self.subTest(data=data[:40]):
                self.path.write_bytes(data)
                with self.assertRaisesRegex(ValueError,'INVALID_JOURNAL'):
                    Journal.rebuild_checkpoint(self.path,self.cache,self.plan)
                self.assertEqual(self.cache.read_bytes(),old_cache)

    def test_unknown_completion_and_manual_never_become_verified_in_any_projection(self):
        self.engine.handle('bind')
        for index in range(5):
            step=self.engine.session.step
            self.target.state=step.before or ('0','')
            self.engine.handle('ready',True); self.engine.handle('show')
            self.engine.handle('practice'); self.engine.handle('ready',True)
            if index<4:
                self.engine.confirm_manual(True)
            else:
                self.target.observe_result=lambda key:ResultObservation(None,10.,True,'synthetic',key)
                self.engine.handle('check')
            view=self.engine.handle('next',True)
            self.assertIsNone(view['checked'])
            self.assertEqual(self.journal.events[-1]['verification_status'],'UNKNOWN')
            self.assertNotEqual(self.journal.events[-1]['confidence'],'verified')
            self.assertEqual(self.journal.checkpoint['verification_status'],'UNKNOWN')
        self.assertEqual(view['phase'],'complete')
        self.assertEqual(Journal.rebuild_checkpoint(self.path,self.cache,self.plan)['verification_status'],'UNKNOWN')
        rows=[json.loads(line) for line in self.path.read_text().splitlines()]
        rows[-1]['verification_status']=rows[-1]['state']['verification_status']='VERIFIED'
        self.path.write_bytes(b''.join(dump(row) for row in rows))
        with self.assertRaisesRegex(ValueError,'INVALID_JOURNAL'):
            Journal.rebuild_checkpoint(self.path,self.cache,self.plan)

    def test_result_clock_boundary_and_strict_boolean_scope(self):
        self.engine.session.index=4
        step=self.engine.session.step
        good=ResultObservation('14',9.75,True,'synthetic',step.result_check.target_key)
        self.target.result=good
        self.assertEqual(self.executor.check_result(step),Status.VERIFIED)
        for value in (replace(good,captured=9.749999),replace(good,captured=10.000001),
                      replace(good,scope_verified=1),replace(good,display=14)):
            self.target.result=value
            self.assertEqual(self.executor.check_result(step),Status.UNKNOWN)


class ValidatorRegressionTests(unittest.TestCase):
    def test_removing_synthetic_marker_or_boolean_state_does_not_authorize_native_plan(self):
        for defect in ('missing_origin','real_origin','boolean_state'):
            lesson,passport,policy,visits=bundle()
            if defect=='missing_origin':passport.pop('dataOrigin')
            elif defect=='real_origin':passport['dataOrigin']=lesson['dataOrigin']='real'
            else:
                row=passport['objects'][lesson['steps'][0]['target']]
                row['states']['main__visit1'][0]['enabled']=1
            lesson['passportSha256']=digest(passport)
            with self.subTest(defect=defect),self.assertRaises(ValueError):
                compile_lesson(dump(lesson),passport,policy,visits)

    def test_nested_legacy_boolean_counts_are_not_numeric_evidence(self):
        lesson=dict(schemaVersion='0.1',application='test',applicationVersion='1.0',language='ru',title='test',steps=[dict(
            id='one',page='main',target='key',explanation='test',practice='test',reset='test',
            demonstration={'action':'highlight_then_click','durationMs':3500},verification={'mode':'manual'})])
        passport={'schemaVersion':'0.1','pages':{'main':{'elements':{'key':True},'ambiguousAutomationIds':[]}},
            'catalog':{'key':{'candidateInteractive':True,'automationId':'button','pages':{'main':{'count':1,'enabledVisibleCount':1}}}}}
        self.assertTrue(validate(lesson,passport)[0])
        for bad in (True,[],None,{'steps':[True]}):
            self.assertTrue(validate(bad,passport)[0])


if __name__=='__main__':unittest.main()
