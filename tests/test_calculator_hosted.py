"""Hosted Calculator synthetic ownership chain; no live Windows/UIA calls."""
import copy
import hashlib
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from calculator_tutor.windows import calculator_metadata
from object_repository.contexts import (CALCULATOR_POLICY, HostedCalculatorBinding,
    calculator_session, validate_session, reserve_visit, capture_visit)
from object_repository.data import PATTERNS, dump, loads, read_json
from object_repository.context_export import export_contexts
from object_repository.windows import Provider
from test_calculator_metadata import NativeFake, FAMILY


def native_fixture():
    f=NativeFake()
    full='Microsoft.WindowsCalculator_11.2607.0.0_x64__8wekyb3d8bbwe'
    f.app=str(f.windows_apps/full/'CalculatorApp.exe')
    f.package=lambda pid:(full,FAMILY)
    f.file_version=lambda exe:'11.2607.0.0'
    f.gui=Mock();f.process_api=Mock()
    f.gui.GetWindowRect.return_value=(0,0,500,700)
    f.gui.GetAncestor.side_effect=lambda h,kind:10 if h in (10,11) else h
    f.process_api.GetWindowThreadProcessId.side_effect=lambda h:(1,1 if h==10 else 2)
    return f


class Control:
    def __init__(self,pid,hwnd,parent=None,typ='WindowControl',aid='root'):
        self.ProcessId,self.NativeWindowHandle,self.parent=pid,hwnd,parent
        self.ControlTypeName,self.AutomationId=typ,aid
        self.ClassName='ApplicationFrameWindow' if parent is None else 'SyntheticButton'
        self.IsEnabled,self.IsOffscreen,self.IsPassword=True,False,False
        self.children=[]
    def GetParentControl(self):return self.parent
    def GetFirstChildControl(self):return next(iter(self.children),None)
    def GetNextSiblingControl(self):return None
    def GetPropertyValue(self,key):return key=='Invoke' and self.ControlTypeName=='ButtonControl'
    @property
    def Name(self):raise AssertionError('NAME_FORBIDDEN')
    @property
    def Value(self):raise AssertionError('VALUE_FORBIDDEN')
    @property
    def Culture(self):raise AssertionError('CULTURE_FORBIDDEN')


class HostedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'metadata.private.json'
        self.native=native_fixture()
        self.path.write_bytes(dump(calculator_metadata(self.native)))
        # A reviewed proof predates session creation; avoid Windows file-clock rounding.
        observed=time.time()-1
        os.utime(self.path,(observed,observed))
        self.sha=hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.session=calculator_session(self.path,self.sha)
        self.binding=HostedCalculatorBinding(self.session,CALCULATOR_POLICY,native=self.native)

    def test_scoped_host_app_virtual_controls_and_real_app_metadata(self):
        root=Control(1,10)
        for control in (root,Control(2,11,root),Control(2,0,root)):
            Provider(None,self.binding).check_owner(control)
        self.assertEqual(self.binding.metadata(root),{'id':'CalculatorApp','version':'11.2607.0.0',
            'versionSource':'file_version','locale':'und','localeSource':'unknown'})
        self.assertEqual(self.binding.expected.name,'CalculatorApp.exe')

    def test_same_app_pid_in_other_window_and_unrooted_virtual_object_rejected(self):
        for control in (Control(2,99),Control(2,0,Control(2,99)),Control(3,0,Control(1,10)),Control(2,0)):
            with self.subTest(control=control),self.assertRaises(ValueError):
                Provider(None,self.binding).check_owner(control)

    def test_root_pid_mismatch_cycles_and_parent_budget_rejected(self):
        cyclic=Control(2,0);cyclic.parent=cyclic
        for value in (Control(2,10),cyclic):
            with self.assertRaises(ValueError):self.binding.check_uia_owner(value)
        with patch('object_repository.contexts.time.monotonic',side_effect=[0.,1.]):
            with self.assertRaisesRegex(ValueError,'LIMIT'):self.binding.check_uia_owner(Control(2,0))

    def test_metadata_revalidation_never_follows_focus_to_a_foreign_window(self):
        self.native.fg=99
        self.native.window=Mock(side_effect=AssertionError('FOREIGN_WINDOW_INSPECTION_FORBIDDEN'))
        with self.assertRaisesRegex(ValueError,'FOREGROUND'):self.binding.verify_metadata()
        self.native.window.assert_not_called()

    def test_focus_geometry_creation_and_executable_changes_stop(self):
        for defect in ('focus','geometry','creation','exe'):
            f=native_fixture();b=HostedCalculatorBinding(copy.deepcopy(self.session),CALCULATOR_POLICY,native=f)
            if defect=='focus':f.fg=99
            elif defect=='geometry':f.gui.GetWindowRect.return_value=(0,0,600,700)
            else:
                original=f.process
                def process(pid):
                    result=original(pid)
                    if pid==2:result['created' if defect=='creation' else 'exe']=101. if defect=='creation' else 'C:/wrong/CalculatorApp.exe'
                    return result
                f.process=process
            with self.subTest(defect=defect),self.assertRaises(ValueError):b.guard()

    def test_changed_version_package_or_child_membership_fails_before_capture(self):
        for defect in ('version','package','children','replaced_app_pid'):
            f=native_fixture()
            if defect=='version':f.file_version=lambda p:'12.0.0.0'
            elif defect=='package':f.package=lambda pid:('other',FAMILY)
            elif defect=='children':f.extra=[{'hwnd':12,'root':10,'pid':3}]
            else:f.children=lambda root,check:[{'hwnd':11,'root':root,'pid':3}]
            with self.subTest(defect=defect),self.assertRaises(ValueError):
                HostedCalculatorBinding(self.session,CALCULATOR_POLICY,native=f)

    def test_missing_forged_hash_stale_and_boolean_pid_proof_rejected(self):
        with self.assertRaises(ValueError):calculator_session(self.path,'0'*64)
        for defect in ('stale','hash','pid','missing'):
            s=copy.deepcopy(self.session)
            if defect=='stale':s['startedAt']-=4000
            elif defect=='hash':s['calculatorProofSha256']='0'*64
            elif defect=='pid':s['calculatorProof']['private']['app']['pid']=True
            else:s.pop('calculatorProofSha256')
            with self.subTest(defect=defect),self.assertRaises(ValueError):validate_session(s)

    def test_names_dialogs_explicit_other_hwnd_and_third_attempt_denied(self):
        for spec,kwargs in ((dict(CALCULATOR_POLICY,nameRules=[{}]),{}),
                (dict(CALCULATOR_POLICY,kind='dialog'),{}),(CALCULATOR_POLICY,{'hwnd':99}),
                (CALCULATOR_POLICY,{'owned_popup':True})):
            with self.assertRaises(ValueError):HostedCalculatorBinding(self.session,spec,native=self.native,**kwargs)
        path=Path(self.tmp.name)/'session.json';path.write_bytes(dump(self.session))
        for i in (1,2):
            with reserve_visit(path) as s:self.assertEqual(s['attempts'],i)
        with self.assertRaises(ValueError):
            with reserve_visit(path):pass

    def test_existing_capture_export_two_visits_without_name_value_or_culture(self):
        root=Control(1,10)
        root.children=[Control(2,0,root,'ButtonControl','synthetic-button')]
        uia=SimpleNamespace(ControlFromHandle=lambda h:root,
            PropertyId=SimpleNamespace(**{'Is'+p+'PatternAvailableProperty':p for p in PATTERNS}))
        policy={'schemaVersion':'label-policy-1','contexts':{'main':copy.deepcopy(CALCULATOR_POLICY)}}
        with patch('calculator_tutor.windows.CalculatorMetadataNative',return_value=self.native), \
                patch('library_highlight.adapter.load_uia_backend_for_worker',return_value=uia):
            first=capture_visit(self.session,policy,'main')
            second=capture_visit(self.session,policy,'main',reopened=True)
        self.assertEqual(first['snapshot']['windows'][0]['elements'][0]['label']['status'],'not_requested')
        self.assertEqual(first['application']['locale'],'und')
        out=Path(self.tmp.name)/'export'
        export_contexts([first,second],policy,out,reviewed=True)
        passport=read_json(out/'passport.json')
        self.assertEqual(passport['schemaVersion'],'0.3')
        self.assertEqual(passport['application']['version'],'11.2607.0.0')
        self.assertTrue(all(r['uniqueAcrossVisits'] for r in passport['objects'].values()))

    def test_bad_policy_rejected_without_uia_loader(self):
        policy={'schemaVersion':'label-policy-1','contexts':{'main':dict(CALCULATOR_POLICY,staticContextConfirmed=True)}}
        with patch('library_highlight.adapter.load_uia_backend_for_worker') as loader:
            with self.assertRaises(ValueError):capture_visit(self.session,policy,'main')
            loader.assert_not_called()

    def test_metadata_change_after_traversal_rejects_whole_visit(self):
        root=Control(1,10)
        uia=SimpleNamespace(ControlFromHandle=lambda h:root,
            PropertyId=SimpleNamespace(**{'Is'+p+'PatternAvailableProperty':p for p in PATTERNS}))
        self.native.file_version=Mock(side_effect=['11.2607.0.0','11.2607.0.0','12.0.0.0','12.0.0.0'])
        policy={'schemaVersion':'label-policy-1','contexts':{'main':copy.deepcopy(CALCULATOR_POLICY)}}
        with patch('calculator_tutor.windows.CalculatorMetadataNative',return_value=self.native), \
                patch('library_highlight.adapter.load_uia_backend_for_worker',return_value=uia):
            with self.assertRaises(ValueError):capture_visit(self.session,policy,'main')


if __name__=='__main__':unittest.main()
