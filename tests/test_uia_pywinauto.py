"""Offline tests for the T-009b pywinauto adapter: fakes only, no windows, no COM."""
from pathlib import Path
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import Mock

from calculator_pilot.core import Rect
from calculator_tutor.client import WorkerClient
from calculator_tutor.engine import Executor
from calculator_tutor.lesson import STEPS
from calculator_tutor.uia_pywinauto import (ALLOWED_IDS, LESSON_BUTTONS, PywinautoTarget, Ticket,
                                            display_matches, parse_display)

APPS = Path(r'C:\Program Files\WindowsApps')
CALC = APPS / 'Microsoft.WindowsCalculator_11.2607.0.0_x64__8wekyb3d8bbwe' / 'CalculatorApp.exe'


class Element:
    def __init__(self, auto_id, name='', control_type=50000, rect=(110, 210, 150, 250), pid=7):
        self.CurrentAutomationId, self.CurrentName = auto_id, name
        self.CurrentControlType, self.CurrentIsEnabled, self.CurrentIsOffscreen = control_type, True, False
        self.CurrentBoundingRectangle = SimpleNamespace(left=rect[0], top=rect[1], right=rect[2], bottom=rect[3])
        self.CurrentProcessId = pid
        self.CurrentNativeWindowHandle = 0


class Found:
    def __init__(self, items):
        self.items = items
        self.Length = len(items)

    def GetElement(self, n):
        return self.items[n]


def make_target(elements, allow_input=True):
    t = object.__new__(PywinautoTarget)
    t.stop_event, t.allow_input = threading.Event(), allow_input
    t.windows_apps, t.package_root = APPS, None
    t.frame_host = Path(r'C:\Windows\System32\ApplicationFrameHost.exe')
    t.hwnd, t.ticket, t.conditions = 42, None, {}
    t.binding = ((1, 1), Rect(100, 200, 400, 700), 96)
    t.guard = Mock()
    t._invoke_pattern = lambda element: Mock()
    t.proc = SimpleNamespace(info=lambda pid: (CALC, 5))
    root = Element('', control_type=50032)
    root.CurrentNativeWindowHandle = 42
    queries = []

    def find_all(scope, cond):
        queries.append(cond)
        return Found([e for e in elements if e.CurrentAutomationId in cond])
    root.FindAll = find_all
    iuia = SimpleNamespace(ElementFromHandle=lambda h: root,
                           CreatePropertyCondition=lambda prop, value: frozenset({value}),
                           CreateOrCondition=lambda a, b: a | b)
    t.uia = SimpleNamespace(iuia=iuia, UIA_dll=SimpleNamespace(UIA_AutomationIdPropertyId=30011),
                            tree_scope={'descendants': 4})
    t.queries = queries
    return t


def calculator(display='Отображать как 9'):
    return [Element(i) for i in sorted(LESSON_BUTTONS)] + [Element('CalculatorResults', display, 50020)]


class ParseTests(unittest.TestCase):
    def test_known_prefixes_and_values(self):
        self.assertEqual(parse_display('Display is 14'), '14')
        self.assertEqual(parse_display('Отображать как 9'), '9')
        self.assertEqual(parse_display('\u202aОтображать как 14\u202c'), '14')
        self.assertEqual(parse_display('14'), '14')

    def test_fail_closed(self):
        for value in (None, 7, 'Display is 15', 'Display is -14', 'x' * 200, ''):
            self.assertIsNone(parse_display(value))

    def test_display_only_compare(self):
        self.assertTrue(display_matches(('9', None), ('9', '9+')))
        self.assertFalse(display_matches(('5', None), ('9', '')))
        self.assertFalse(display_matches(None, ('0', '')))


class TargetTests(unittest.TestCase):
    def test_scan_reads_only_allowlisted_ids(self):
        t = make_target(calculator())
        nodes = t.scan({'Header', 'CalculatorExpression', 'num9Button', 'CalculatorResults'})
        self.assertEqual(set(nodes), {'num9Button', 'CalculatorResults'})
        self.assertTrue(all(q <= ALLOWED_IDS for q in t.queries))
        with self.assertRaises(ValueError):
            t.scan({'memoryButton'})

    def test_scan_rejects_duplicates_and_foreign_process(self):
        t = make_target(calculator() + [Element('num9Button')])
        with self.assertRaisesRegex(ValueError, 'AMBIGUOUS_CONTROL'):
            t.scan({'num9Button'})
        t = make_target(calculator())
        t.proc = SimpleNamespace(info=lambda pid: (Path(r'C:\Windows\notepad.exe'), 5))
        with self.assertRaisesRegex(ValueError, 'WRONG_PROCESS'):
            t.scan({'num9Button'})

    def test_observe_and_single_invoke(self):
        t = make_target(calculator('Display is 9'))
        obs = t.observe(STEPS[2])
        self.assertEqual(obs.state, ('9', None))
        self.assertEqual(obs.rect, Rect(110, 210, 150, 250))
        pattern = Mock()
        ticket = t.ticket = Ticket(obs.button.control, pattern, time.monotonic())
        self.assertIs(t.invoke(ticket), True)
        pattern.Invoke.assert_called_once_with()
        with self.assertRaisesRegex(ValueError, 'INPUT_NOT_AUTHORIZED'):
            t.invoke(ticket)  # consumed

    def test_invoke_requires_input_permission_and_lesson_button(self):
        t = make_target(calculator(), allow_input=False)
        t.ticket = Ticket(Element('num9Button'), Mock(), time.monotonic())
        with self.assertRaisesRegex(ValueError, 'INPUT_NOT_AUTHORIZED'):
            t.invoke(t.ticket)
        t = make_target(calculator())
        t.ticket = Ticket(Element('CalculatorResults', control_type=50020), Mock(), time.monotonic())
        with self.assertRaisesRegex(ValueError, 'CONTROL_NOT_ALLOWED'):
            t.invoke(t.ticket)
        bad_step = SimpleNamespace(control_id='CalculatorResults')
        with self.assertRaisesRegex(ValueError, 'CONTROL_NOT_ALLOWED'):
            t.observe(bad_step)

    def test_unreadable_display_is_unknown(self):
        t = make_target(calculator('что-то другое'))
        self.assertIsNone(t.read_state())
        ex = Executor(t, Mock(), t.stop_event, simulation=True)
        self.assertIsNone(ex.check(STEPS[4]))

    def test_executor_compares_display_only(self):
        t = make_target(calculator('Display is 14'))
        ex = Executor(t, Mock(), t.stop_event)
        self.assertTrue(ex.check(STEPS[4]))
        self.assertFalse(ex.check(STEPS[3]))
        plain = Executor(Mock(), Mock(), threading.Event())
        self.assertFalse(plain.matches(('9', None), ('9', '9+')))  # legacy targets unchanged

    def test_package_identity(self):
        t = make_target([])
        self.assertTrue(t.is_calculator(CALC))
        self.assertFalse(t.is_calculator(APPS / 'Evil.App_1.0.0.0_x64__8wekyb3d8bbwe' / 'CalculatorApp.exe'))
        self.assertFalse(t.is_calculator(Path(r'C:\Temp\CalculatorApp.exe')))


class ClientTests(unittest.TestCase):
    def test_backend_flag_and_optional_package(self):
        popen = Mock()
        popen.return_value.stdout.readline.return_value = b''
        c = WorkerClient(Path('py.exe'), None, Path('j.jsonl'), allow_input=True, popen=popen, backend='pywinauto')
        c.start()
        command = popen.call_args[0][0]
        self.assertIn('--backend', command)
        self.assertEqual(command[command.index('--backend') + 1], 'pywinauto')
        self.assertNotIn('--calculator-package-root', command)
        self.assertIn('--approved-demo-input', command)
        with self.assertRaises(ValueError):
            WorkerClient(Path('py.exe'), None, Path('j.jsonl'), backend='other')


if __name__ == '__main__':
    unittest.main()
