"""Report the range of signed projected hip offsets consistent with visually placed box corners."""

from argparse import ArgumentParser
from itertools import product
from math import hypot
from pathlib import Path

from study_c_late_floor import EVIDENCE, LABELS, SOURCES
from study_c_side_pushups import locked_inputs, read, write_json


def offsets(boxes):
    def ratio(points):
        (sx, sy), (hx, hy), (ax, ay) = points
        dx, dy = ax - sx, ay - sy
        # Signed perpendicular distance / shoulder-to-ankle length; down is positive for either facing.
        if dx == 0:
            raise ValueError("Undefined facing direction")
        return (1 if dx > 0 else -1) * (dx * (hy - sy) - dy * (hx - sx)) / hypot(dx, dy) ** 2

    corners = [list(product((x0, x1), (y0, y1))) for x0, y0, x1, y1 in boxes]
    ratios = [ratio(combo) for combo in product(*corners)]
    center = ratio([((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1 in boxes])
    return [round(x, 5) for x in (min(ratios), center, max(ratios))]


def study():
    labels, _ = locked_inputs(LABELS, SOURCES)
    rows = []
    for key, frames in read(EVIDENCE / "hip_boxes.json")["clips"].items():
        rep = labels[key]["reps"][0]
        for t, boxes in frames.items():
            if (
                not rep["first"] <= int(t) <= rep["last"]
                or len(boxes) != 3
                or any(x1 <= x0 or y1 <= y0 for x0, y0, x1, y1 in boxes)
            ):
                raise ValueError("Invalid frame or reference boxes")
            rows.append({"clip": key, "frame": int(t), "min_center_max": offsets(boxes)})
    return rows


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    rows = study()
    write_json(args.out, rows)
    print([(r["clip"], r["frame"], r["min_center_max"]) for r in rows])
