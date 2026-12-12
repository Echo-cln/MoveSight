"""Run the comparison CLI from a source checkout (project Python 3.13)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from movesight.handoff.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
