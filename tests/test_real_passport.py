"""Synthetic trust-anchor fixtures only; user's real files are not CI fixtures."""
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from calculator_tutor import real_passport as rp
from calculator_tutor.engine import Engine, Executor, Journal
from calculator_tutor.lesson import VerificationStatus
from calculator_tutor.portable import compile_lesson
from object_repository.contexts import CALCULATOR_POLICY, HostedCalculatorBinding, capture_visit
from object_repository.context_export import export_contexts
from object_repository.data import PATTERNS, dump, loads, read_json
from object_repository import supervisor
from test_calculator_hosted import Control, native_fixture
from test_calculator_tutor import PublicBackend


class Display(Control):
    raw='Отображать как 14'
    reads=0
    hook=lambda self:None
    @property
    def Name(self):
        self.reads+=1;self.hook();return self.raw


class RealPassportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)
        self.native=native_fixture()
        # Reuse the hosted test setup without loading native/UIA libraries.
        from test_calculator_hosted import HostedTests
        setup=HostedTests('test_scoped_host_app_virtual_controls_and_real_app_metadata')
        setup.setUp();self.addCleanup(setup.doCleanups)
        self.session=setup.session
        self.root=Control(1,10)
        children=[Control(2,0,self.root,'ButtonControl',aid) for aid in list(rp.TARGETS)[:-1]]
        self.display=Display(2,0,self.root,'TextControl','CalculatorResults');self.display.ClassName=''
        children.append(self.display)
        for i,item in enumerate(children):item.GetNextSiblingControl=lambda i=i:children[i+1] if i+1<len(children) else None
        self.root.children=children
        self.uia=SimpleNamespace(ControlFromHandle=lambda h:self.root,
            PropertyId=SimpleNamespace(**{'Is'+p+'PatternAvailableProperty':p for p in PATTERNS},AutomationIdProperty=30011,ControlTypeProperty=30003),
            TreeScope=SimpleNamespace(TreeScope_Descendants=4),
            CreatePropertyCondition=lambda key,value:(key,value),CreateAndCondition=lambda a,b:(a,b))
        self.root.FindAll=Mock(return_value=[self.display])
        policy={'schemaVersion':'label-policy-1','contexts':{'main':copy.deepcopy(CALCULATOR_POLICY)}}
        with patch('calculator_tutor.windows.CalculatorMetadataNative',return_value=self.native), \
             patch('library_highlight.adapter.load_uia_backend_for_worker',return_value=self.uia):
            visits=[capture_visit(self.session,policy,'main',reopened=i==2) for i in (1,2)]
        export_contexts(visits,policy,self.source/'author',reviewed=True)
        self.passport=read_json(self.source/'author/passport.json')
        self.anchors={r['locator']['automationId']:key for key,r in self.passport['objects'].items() if r['locator']['automationId'] in rp.TARGETS}
        for i,v in enumerate(visits,1):
            (self.source/f'visit{i}').mkdir();(self.source/f'visit{i}/capture.json').write_bytes(dump(v))
        self.session['attempts']=2
        (self.source/'session.json').write_bytes(dump(self.session))
        # Explicit test anchors; production anchors remain the reviewed real ones.
        self.addCleanup(patch.stopall)
        patch.object(rp,'PASSPORT_SHA',hashlib.sha256((self.source/'author/passport.json').read_bytes()).hexdigest()).start()
        patch.object(rp,'TARGETS',self.anchors).start()

    def evidence(self):return rp.load_reviewed(self.source,reviewed=True)

    def plan(self,evidence=None):
        e=evidence or self.evidence()
        return compile_lesson(dump(rp.bind_lesson(e)),*map(loads,(e.passport_bytes,e.policy_bytes,e.visits_bytes)),evidence=e)

    def probe(self,**kwargs):
        return rp.probe_display(self.evidence(),self.session,approved_read=True,
            binding_factory=lambda s,p:HostedCalculatorBinding(s,p,native=self.native),
            backend_loader=lambda:self.uia,**kwargs)

    def test_existing_validator_compiles_immutable_real_plan_with_explicit_provenance(self):
        e=self.evidence();plan=self.plan(e)
        self.assertEqual(plan.application,'CalculatorApp')
        self.assertEqual(plan.data_origin,'native-reviewed')
        self.assertEqual(plan.provenance_sha256,e.provenance_sha256)
        from calculator_tutor.lesson import STEPS
        self.assertEqual([s.target_key for s in plan.steps],[self.anchors[s.control_id] for s in STEPS])
        lesson=rp.bind_lesson(e)
        with self.assertRaises(ValueError):
            compile_lesson(dump(lesson),*map(loads,(e.passport_bytes,e.policy_bytes,e.visits_bytes)))
        with self.assertRaises(ValueError):self.plan(replace(e,_seal=None))

    def test_four_files_manifest_and_provenance_cannot_be_substituted(self):
        for file in ('passport.json','manifest.json','ai_reference.md','REPORT.txt'):
            p=self.source/'author'/file;old=p.read_bytes();p.write_bytes(old+b'changed')
            with self.subTest(file=file),self.assertRaises(ValueError):self.evidence()
            p.write_bytes(old)
        p=self.source/'session.json';old=p.read_bytes();s=loads(old);s['sessionId']='b'*32;p.write_bytes(dump(s))
        with self.assertRaises(ValueError):self.evidence()
        p.write_bytes(old)
        p=self.source/'visit2/capture.json';v=read_json(p);v['application']['version']='12.0.0.0';p.write_bytes(dump(v))
        with self.assertRaises(ValueError):self.evidence()

    def test_changed_semantic_target_and_origin_flip_rejected(self):
        e=self.evidence();l=rp.bind_lesson(e);p,policy,visits=map(loads,(e.passport_bytes,e.policy_bytes,e.visits_bytes))
        for mutate in (lambda x:x['steps'][0].update(target='missing'),lambda x:x.update(dataOrigin='synthetic'),
                       lambda x:x.update(applicationVersion='12.0.0.0')):
            bad=copy.deepcopy(l);mutate(bad)
            with self.assertRaises(ValueError):compile_lesson(dump(bad),p,policy,visits,evidence=e)

    def test_real_plan_uses_existing_engine_stop_journal_but_does_not_authorize_actions_or_result(self):
        plan=self.plan();target=Mock()
        executor=Executor(target,PublicBackend(),threading.Event(),simulation=True)
        j=Journal(self.source/'events.jsonl',self.source/'state.json')
        engine=Engine(executor,j,plan=plan)
        engine.handle('bind');engine.session.index=4;engine.session.phase='practice'
        engine.handle('check')
        self.assertEqual(engine.session.verification_status,VerificationStatus.UNKNOWN)
        target.observe_result.assert_not_called()
        engine.handle('next',True)
        self.assertNotEqual(j.events[-1]['confidence'],'verified')
        self.assertEqual(j.events[-1]['data_origin'],'native-reviewed')
        self.assertEqual(j.events[-1]['execution_scope'],'offline-rehearsal')
        self.assertEqual(Journal.rebuild_checkpoint(j.path,j.checkpoint_path,plan)['verification_status'],'UNKNOWN')
        engine.handle('stop');self.assertTrue(executor.stop_event.is_set())
        target.invoke.assert_not_called()
        with self.assertRaises(ValueError):Engine(Executor(target,PublicBackend(),threading.Event(),True,simulation=True),plan=plan)
        with self.assertRaises(ValueError):Engine(Executor(target,PublicBackend(),threading.Event()),plan=plan)

    def test_one_property_probe_does_not_promote_unknown_locale_or_return_neighbor_data(self):
        result=self.probe()
        self.assertEqual(result['verificationStatus'],'UNKNOWN')
        self.assertEqual(result['privateName'],'Отображать как 14')
        self.assertEqual(self.display.reads,1)
        self.root.FindAll.assert_called_once_with(4,((30011,'CalculatorResults'),(30003,50020)))
        self.assertIs(result['liveExecutionAuthorized'],False)
        self.assertIsNone(rp.parse_display(result['privateName'],'und'))
        self.assertEqual(rp.parse_display(result['privateName'],'ru-RU'),'14')
        self.assertEqual(rp.parse_display('Display is 5','en-US'),'5')
        for raw in (None,14,'private content','Отображать как 999','1'*161):self.assertIsNone(rp.parse_display(raw,'ru-RU'))

    def test_no_grant_missing_ambiguous_offscreen_or_wrong_path_do_not_read_name(self):
        with self.assertRaises(ValueError):rp.probe_display(self.evidence(),self.session)
        for matches in ([],[self.display,self.display]):
            self.root.FindAll.return_value=matches
            with self.assertRaises(ValueError):self.probe()
        self.root.FindAll.return_value=[self.display];self.display.IsOffscreen=True
        with self.assertRaises(ValueError):self.probe()
        self.display.IsOffscreen=False;self.display.ClassName='different'
        with self.assertRaises(ValueError):self.probe()
        self.assertEqual(self.display.reads,0)

    def test_stale_session_focus_stop_and_deadline_reject_without_value_read(self):
        self.session['startedAt']-=4000
        with self.assertRaises(ValueError):self.probe()
        self.session['startedAt']+=4000;self.native.fg=99
        with self.assertRaises(ValueError):self.probe()
        self.native.fg=10
        with self.assertRaises(ValueError):self.probe(stop=lambda:True)
        with self.assertRaises(ValueError):self.probe(clock=Mock(side_effect=[0.,3.]))
        self.assertEqual(self.display.reads,0)

    def test_stop_or_focus_loss_after_read_never_yields_a_verified_result(self):
        self.display.hook=lambda:setattr(self.native,'fg',99)
        with self.assertRaises(ValueError):self.probe()
        self.assertEqual(self.display.reads,1)

    def test_missing_scalar_stale_read_and_real_engine_focus_failure_are_unknown_or_stop(self):
        self.display.raw=None
        result=self.probe()
        self.assertIsNone(result['privateName']);self.assertEqual(result['verificationStatus'],'UNKNOWN')
        # A supplied clock advances past the freshness window on the Name read.
        now=[0.]
        self.display.hook=lambda:now.__setitem__(0,1.)
        with self.assertRaisesRegex(ValueError,'STALE'):self.probe(clock=lambda:now[0])
        target=Mock();target.guard.side_effect=ValueError('FOREGROUND_CHANGED')
        engine=Engine(Executor(target,PublicBackend(),threading.Event(),simulation=True),plan=self.plan())
        engine.session.phase='practice'
        with self.assertRaises(ValueError):engine.handle('check')
        self.assertEqual(engine.session.phase,'stopped')
        self.assertIsNone(engine.session.checked)

    def test_existing_supervisor_result_mode_keeps_private_value_in_local_ipc_and_safe_errors(self):
        value={'code':'RESULT_PROPERTY_OBSERVED','verificationStatus':'UNKNOWN',
            'reason':'DISPLAY_SEMANTICS_AND_LOCALE_NOT_REVIEWED','nameReadCount':1,
            'liveExecutionAuthorized':False,'privateName':'test-only private scalar'}
        process=Mock();process.returncode=0;process.poll.return_value=0
        process.communicate.return_value=(json.dumps(value).encode(),b'')
        popen=Mock(return_value=process)
        with patch.object(supervisor.sys,'version_info',(3,14,10)):
            result=supervisor.run_capture(None,'main',popen=popen,result_request={'source':self.source,'session':self.source/'session.json'})
        self.assertEqual(result,value)
        self.assertIn('--approved-result-probe',popen.call_args.args[0])
        self.assertNotIn('--approved-gui',popen.call_args.args[0])
        for diagnostic in (b'MAIN_CONTEXT_NOT_FOREGROUND\n',b'private information\n'):
            process.returncode=2;process.communicate.return_value=(b'',diagnostic)
            with patch.object(supervisor.sys,'version_info',(3,14,10)),patch.object(supervisor,'stop_owned'):
                with self.assertRaises(ValueError) as error:
                    supervisor.run_capture(None,'main',popen=popen,result_request={'source':self.source,'session':self.source/'session.json'})
            self.assertNotIn('private information',str(error.exception))


if __name__=='__main__':unittest.main()
