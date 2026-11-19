"""Match an independently completed blind review CSV to the frozen first-reader observations."""

import argparse
import csv
import io
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from prepare_c_floor_review_pack import CLIPS, LABELS, REVIEW_FIELDS

VOCAB = (
    {"掌趾": "palms_toes_floor", "其他": "other", "不清": "unknown"},
    {"足幅": "pass", "浅幅": "shallow", "不清": "unknown"},
    {"平直": "straight", "塌腰": "sag", "撅髋": "pike", "不清": "unknown"},
)


def agreement(pairs):
    usable = [(a, b) for a, b in pairs if "unknown" not in (a, b)]

    def stats(values):
        count = len(values)
        if not count:
            return {"n": 0, "agreement": None, "cohen_kappa": None}
        a, b = map(Counter, zip(*values, strict=True))
        same = sum(x == y for x, y in values)
        expected = sum(a[k] * b[k] for k in a)
        denom = count * count - expected
        return {
            "n": count,
            "agreement": same / count,
            "cohen_kappa": (same * count - expected) / denom if denom else None,
        }

    return {
        "including_unknown_category": stats(pairs),
        "mutually_decided": stats(usable),
        "mutually_decided_fraction": len(usable) / len(pairs) if pairs else None,
    }


def compare(text):
    sheet = csv.DictReader(io.StringIO(text, newline=""))
    if tuple(sheet.fieldnames or ()) != REVIEW_FIELDS:
        raise ValueError("Expected the original seven review.csv columns")
    entries = {}
    for row in sheet:
        if None in row or any(v is None for v in row.values()):
            raise ValueError("Incomplete CSV columns")
        key = row["片段"].strip()
        if key in entries:
            raise ValueError("Duplicate blind review ID: " + key)
        entries[key] = [row[k].strip() for k in REVIEW_FIELDS[1:]]
    if set(entries) != {f"R{i:02d}" for i in range(1, len(CLIPS) + 1)}:
        raise ValueError(
            "Expected each of the ten original blind clip identifiers exactly once"
        )
    first = json.loads(LABELS.read_text(encoding="utf-8"))["clips"]
    pairs = {k: [] for k in ("support", "range", "trunk")}
    rows = []
    for i, clip_id in enumerate(CLIPS, 1):
        key = f"R{i:02d}"
        values = entries[key]
        if not any(values):
            rows.append({"id": key, "state": "pending"})
            continue
        _, ran, trunk, grade, evidence, note = values
        if any(v not in terms for v, terms in zip(values[:3], VOCAB, strict=True)):
            raise ValueError(
                key
                + " needs a support, range and trunk rating; use 不清 when ungradable"
            )
        if (trunk == "塌腰" and grade not in ("轻度", "明显", "不清")) or (
            trunk != "塌腰" and grade not in ("", "不清")
        ):
            raise ValueError(key + " has an inconsistent severity rating")
        marks = []
        for span in re.split(r"[,，、;；\s]+", evidence):
            if not span:
                continue
            match = re.fullmatch(r"(\d+)(?:[-–~至](\d+))?", span)
            if not match:
                raise ValueError(
                    key + " has an unrecognized source frame number or interval"
                )
            lo = int(match[1])
            hi = int(match[2] or lo)
            if hi < lo:
                raise ValueError(key + " has a reversed frame interval")
            marks.append([lo, hi])
        source = first[clip_id]
        (rep,) = source["reps"]
        if any(lo < rep["first"] or hi > rep["last"] for lo, hi in marks):
            raise ValueError(key + " cites frames outside the blinded excerpt")
        if not marks and (ran != "不清" or trunk != "不清"):
            raise ValueError(
                key + " needs an original evidence frame for a definite movement rating"
            )
        other = [terms[v] for v, terms in zip(values[:3], VOCAB, strict=True)]
        known = [source["variant"], rep["range"], rep["trunk"]]
        pairs["support"].append((known[0], other[0]))
        if known[0] == other[0] == "palms_toes_floor":
            for j, k in enumerate(("range", "trunk"), 1):
                pairs[k].append((known[j], other[j]))
        rows.append(
            {
                "id": key,
                "state": "rated",
                "first": known,
                "second": other,
                "source_frames": marks,
                "severity_second": grade or None,
                "severity_first": rep["severity"],
                "observation": note,
            }
        )
    return {
        "total": len(rows),
        "returned": sum(r["state"] == "rated" for r in rows),
        "scope": "One frozen model reader and one supplied review. Runtime predictions and error rates are not reader-agreement measures.",
        "measures": {k: agreement(v) for k, v in pairs.items()},
        "rows": rows,
    }


def compare_readers(left, right):
    first, second = compare(left), compare(right)
    rows = []
    pairs = {k: [] for k in ("support", "range", "trunk")}
    for a, b in zip(first["rows"], second["rows"], strict=True):
        if a["id"] != b["id"]:
            raise ValueError("Mismatched blinded clips")
        if a["state"] != "rated" or b["state"] != "rated":
            rows.append(
                {
                    "id": a["id"],
                    "state": "pending",
                    "rated_by": [a["state"], b["state"]],
                }
            )
            continue
        left_values, right_values = a["second"], b["second"]
        pairs["support"].append((left_values[0], right_values[0]))
        if left_values[0] == right_values[0] == "palms_toes_floor":
            for i, k in enumerate(("range", "trunk"), 1):
                pairs[k].append((left_values[i], right_values[i]))
        rows.append(
            {
                "id": a["id"],
                "state": "rated",
                "first": left_values,
                "second": right_values,
                "evidence_frames": [a["source_frames"], b["source_frames"]],
                "severity": [a["severity_second"], b["severity_second"]],
            }
        )
    return {
        "total": len(rows),
        "returned": sum(r["state"] == "rated" for r in rows),
        "scope": "Two supplied review sheets. Reader identity and independent acquisition are established by the collector.",
        "measures": {k: agreement(v) for k, v in pairs.items()},
        "rows": rows,
    }


def read_review(path):
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as z:
            return z.read("review.csv").decode("utf-8-sig")
    return path.read_text(encoding="utf-8-sig")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--review",
        required=True,
        type=Path,
        help="The completed CSV or the original packet ZIP to check review status",
    )
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--reference-review",
        type=Path,
        help="Compare two independently returned CSVs instead of using the original model reader",
    )
    args = parser.parse_args()
    raw = read_review(args.review)
    if args.reference_review is None:
        study = compare(raw)
    else:
        if args.reference_review.samefile(args.review):
            parser.error("Supply two separate review sheets")
        study = compare_readers(read_review(args.reference_review), raw)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(study, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    print(study["returned"], "/", study["total"], "rated")
