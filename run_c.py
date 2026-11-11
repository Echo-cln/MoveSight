from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent / "src"))
if hasattr(sys.stdout,"reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr,"reconfigure"): sys.stderr.reconfigure(encoding="utf-8")
from movesight.coaching.__main__ import main
raise SystemExit(main())
