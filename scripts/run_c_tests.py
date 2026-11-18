import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
sys.path.insert(0,str(ROOT/'tests/core_regression'))
if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr,'reconfigure'): sys.stderr.reconfigure(encoding='utf-8')
parser = argparse.ArgumentParser(description="Run MoveSight regressions")
parser.add_argument("--c-only", action="store_true", help="Only C unit, geometry, research and offline feedback tests")
args = parser.parse_args()
tests = ROOT / "tests"
if args.c_only:
    sys.path.insert(0, str(tests))
    names = ["core_regression." + p.stem for p in sorted((tests / "core_regression").glob("test_*.py"))]
    names += [p.stem for p in sorted(tests.glob("test_c_*.py")) if p.stem != "test_c_schema2"]
    names += ["test_feedback_evaluation", "test_label_recovery", "test_projection_audit"]
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
else:
    suite = unittest.defaultTestLoader.discover(str(tests))

def cases(item):
    if isinstance(item,unittest.TestSuite):
        for child in item: yield from cases(child)
    else: yield item
categories=Counter(case.__class__.__module__ for case in cases(suite))
result=unittest.TextTestRunner(verbosity=2).run(suite)
print('TEST_COUNTS_JSON='+json.dumps(dict(sorted(categories.items()))),flush=True)
raise SystemExit(0 if result.wasSuccessful() else 1)
