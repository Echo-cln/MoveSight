from pathlib import Path
import json, sys, unittest
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
sys.path.insert(0,str(ROOT/'tests/core_regression'))
if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr,'reconfigure'): sys.stderr.reconfigure(encoding='utf-8')
suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
def cases(item):
    if isinstance(item,unittest.TestSuite):
        for child in item: yield from cases(child)
    else: yield item
categories=Counter(case.__class__.__module__ for case in cases(suite))
result=unittest.TextTestRunner(verbosity=2).run(suite)
print('TEST_COUNTS_JSON='+json.dumps(dict(sorted(categories.items()))),flush=True)
raise SystemExit(0 if result.wasSuccessful() else 1)
