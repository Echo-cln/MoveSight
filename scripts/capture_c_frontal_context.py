"""Extract shoulders and feet from cached RGB, verifying the historical six-joint capture."""

import argparse
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from capture_c_frontal_rgb import CONTEXT_JOINTS, FIELDS, JOINTS, capture
from study_c_frontal_rgb import EVIDENCE
from study_c_side_pushups import pose_output, read, sha256

ORIGINAL = EVIDENCE / "frontal_poses.jsonl.gz"


def run(model, out):
    if out.exists():
        raise FileExistsError(out)
    original_sha = sha256(ORIGINAL)
    if original_sha != read(EVIDENCE / "frontal_results.json")["detector_sha"]:
        raise ValueError("Frozen six-joint capture changed")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as directory:
        joined = Path(directory) / "joined.gz"
        capture(model, joined, with_context=True)
        with (
            gzip.open(ORIGINAL, "rt", encoding="utf8") as old,
            gzip.open(joined, "rt", encoding="utf8") as new,
            pose_output(out) as stream,
        ):

            def emit(r):
                stream.write(
                    (
                        json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n"
                    ).encode()
                )

            old_header, header = (json.loads(next(file)) for file in (old, new))
            if header != {**old_header, "joints": list(JOINTS + CONTEXT_JOINTS)}:
                raise ValueError("Detector settings or source movies changed")
            emit(
                {
                    **header,
                    "joints": list(CONTEXT_JOINTS),
                    "fields": list(FIELDS[:5]),
                    "original_sha256": original_sha,
                }
            )
            count = 0
            for raw_old, raw_new in zip(old, new, strict=True):
                a, b = json.loads(raw_old), json.loads(raw_new)
                if (
                    a[:3] != b[:3]
                    or a[3] != b[3][: len(JOINTS)]
                    or (b[3] and len(b[3]) != len(JOINTS + CONTEXT_JOINTS))
                ):
                    raise ValueError(f"Original joints or clock differ at {a[:3]}")
                emit([*a[:3], [p[:5] for p in b[3][len(JOINTS) :]]])
                count += 1
            print(count, "matched source frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.model, args.out)
