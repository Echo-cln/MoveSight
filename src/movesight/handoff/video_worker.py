"""Private subprocess entry for native Pose Landmarker calls."""
from pathlib import Path
import sys

from .io import load_json, write_json
from .video import _extract_video_inprocess


def main():
    try:
        request = load_json(sys.argv[1])
        trace, stats = _extract_video_inprocess(**request)
        root = Path(sys.argv[2])
        write_json(root / "trace.json", trace)
        write_json(root / "stats.json", stats)
        return 0
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
