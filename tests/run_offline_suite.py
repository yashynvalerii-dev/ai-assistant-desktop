"""Run synthetic tests with hard constructor guards; never a GUI/native probe."""
import argparse
from contextlib import ExitStack
import ctypes
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--portable-only', action='store_true', help='No tkinter dependency')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'tests')]
    with ExitStack() as stack:
        if not args.portable_only:
            import tkinter
            for name in ('Tk', 'Toplevel', 'Tcl'):
                stack.enter_context(patch.object(tkinter, name, side_effect=AssertionError('GUI_FORBIDDEN')))
        for name in ('WinDLL', 'OleDLL', 'CDLL'):
            stack.enter_context(patch.object(ctypes, name, side_effect=AssertionError('NATIVE_FORBIDDEN')))
        stack.enter_context(patch.object(subprocess, 'Popen', side_effect=AssertionError('PROCESS_FORBIDDEN')))
        if args.portable_only:
            suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in
                                       ('test_calculator_tutor', 'test_portable_lesson', 'test_journal_recovery', 'test_calculator_metadata', 'test_calculator_hosted', 'test_real_passport'))
        else:
            import test_object_repository
            name = 'test_real_owned_stall_cleanup_without_uia_or_gui'
            for item in tuple(vars(test_object_repository).values()):
                if isinstance(item, type) and issubclass(item, unittest.TestCase) and hasattr(item, name):
                    setattr(item, name, unittest.skip('Offline scope: native integration excluded')(getattr(item, name)))
            suite = unittest.defaultTestLoader.discover(str(root / 'tests'))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
