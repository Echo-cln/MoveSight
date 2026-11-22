"""Select Penn Action clips from their original action/view tags and recover the source JPEGs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fetch_c_camera_evidence import publish
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_penn_floor_confirmation.json"
GRID = range(1150, 1801, 50)


def acquire(root, names, bound, cap):
    """Reserve a full response bound for each in-flight request before sending it."""
    cfg = read(PLAN)

    def transfer(name):
        dest = root / name
        params = [
            ("datasetVersionNumber", cfg["version"]),
            ("filename", "Penn_Action/" + name),
        ]
        errors = []
        for attempt in range(4):
            host = "www.kaggle.com" if attempt < 2 else "api.kaggle.com"
            base = f"https://{host}/api/v1/datasets/download/" + cfg["mirror"] + "?"
            u = base + urlencode(params if attempt % 2 == 0 else params[::-1])
            try:
                with urlopen(
                    Request(
                        u,
                        headers={
                            "Accept-Encoding": "identity",
                            "User-Agent": "MoveSight-C-research",
                            "Range": f"bytes=0-{bound - 1}",
                        },
                    ),
                    timeout=15,
                ) as res:
                    if int(res.headers.get("Content-Length", 0)) > bound:
                        raise ValueError("Individual Penn member exceeds allocation")
                    payload = res.read(bound)
                    if (
                        res.status == 206
                        and res.headers.get("Content-Range")
                        != f"bytes 0-{len(payload) - 1}/{len(payload)}"
                    ):
                        raise OSError("Incomplete Penn member range")
                    if len(payload) >= bound:
                        raise ValueError("Unbounded Penn member")
                if name.endswith(".mat"):
                    if not payload.startswith(b"MATLAB 5.0"):
                        raise ValueError("Expected Penn joint annotation")
                elif not payload.startswith(b"\xff\xd8") or not payload.endswith(
                    b"\xff\xd9"
                ):
                    raise ValueError("Expected a complete original JPEG")
                publish(dest, payload)
                return
            except OSError as exc:
                errors.append(str(exc))
                if attempt < 3:
                    sleep(1 + attempt)
        raise OSError("Cannot read " + name + ": " + " | ".join(errors))

    pending = [s for s in names if not (root / s).exists()]
    spent = sum(
        f.stat().st_size
        for pattern in ("labels/*.mat", "frames/*/*.jpg")
        for f in root.glob(pattern)
    )
    with ThreadPoolExecutor(8) as pool:
        while pending:
            n = min(len(pending), 8, (cap - spent) // bound)
            if n <= 0:
                return
            batch, pending = pending[:n], pending[n:]
            list(pool.map(transfer, batch))
            spent += sum((root / s).stat().st_size for s in batch)


def label(root, i):
    from scipy.io import loadmat

    file = root / f"labels/{i:04}.mat"
    data = loadmat(
        file, variable_names=("action", "pose", "nframes", "train"), squeeze_me=True
    )
    return dict(
        action=str(data["action"]),
        view=str(data["pose"]),
        nframes=int(data["nframes"]),
        train=int(data["train"]),
        sha256=sha256(file),
        bytes=file.stat().st_size,
    )


def pushup(data):
    return str(data["action"]).lower().replace("_", "").replace(" ", "") in {
        "pushup",
        "pushups",
    }


def side_tests(index):
    if any(d["train"] not in (-1, 1) for d in index.values()):
        raise ValueError("Unexpected official Penn train/test flag")
    cases = [i for i, d in sorted(index.items()) if pushup(d) and d["train"] == -1]
    side = [
        i
        for i in cases
        if index[i]["view"].lower()
        in {"left", "right", "side", "left_side", "right_side"}
    ]
    choices = side or cases
    size = min(8, len(choices))
    return [
        choices[round(j * (len(choices) - 1) / max(1, size - 1))] for j in range(size)
    ]


def roster(root, out):
    cap = read(PLAN)["max_bytes"]

    def inspect(ids):
        ids = sorted(set(ids))
        acquire(root, [f"labels/{i:04}.mat" for i in ids], 128000, cap)
        return {i: label(root, i) for i in ids}

    index = inspect(GRID)
    if not any(pushup(x) for x in index.values()):
        index.update(inspect(range(50, 2327, 50)))
    hits = [i for i, d in index.items() if pushup(d)]
    if hits:
        lo, hi = max(1, min(hits) - 50), min(2326, max(hits) + 50)
        index.update(inspect(range(lo, hi + 1, 5)))
    selected = side_tests(index)
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            index={f"{i:04}": d for i, d in index.items()},
            selected=[f"{i:04}" for i in selected],
            labels_bytes=sum(d["bytes"] for d in index.values()),
        ),
    )
    print([(i, index[i]["view"], index[i]["nframes"]) for i in selected], flush=True)


def frames(root, manifest, out):
    cfg = read(PLAN)
    m = read(manifest)
    if m["plan_sha256"] != sha256(PLAN):
        raise ValueError("Sampling plan changed")
    results, problems, unused = {}, {}, {}
    for key in m["selected"]:
        last = min(120, m["index"][key]["nframes"])
        files = [f"frames/{key}/{i:06}.jpg" for i in range(1, last + 1)]
        try:
            acquire(root, files, 192000, cfg["max_bytes"])
        except OSError as exc:
            problems[key] = str(exc)
        rows = []
        for i, f in enumerate(files, 1):
            if not (root / f).exists():
                break
            rows.append(
                dict(frame=i, sha256=sha256(root / f), bytes=(root / f).stat().st_size)
            )
        unused[key] = [
            dict(frame=i, bytes=(root / f).stat().st_size, sha256=sha256(root / f))
            for i, f in enumerate(files, 1)
            if i > len(rows) and (root / f).exists()
        ]
        results[key] = rows
        print(key, len(rows), "/", last, flush=True)
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            roster_sha256=sha256(manifest),
            frames=results,
            unavailable=problems,
            acquired_after_gap=unused,
            unique_source_bytes=m["labels_bytes"]
            + sum(
                r["bytes"]
                for groups in (results, unused)
                for rows in groups.values()
                for r in rows
            ),
        ),
    )


def tail(root, manifest, out):
    review = read(manifest)
    if (
        not review["followup"].startswith("Only 1450")
        or review["clips"]["1450"]["reps"]
    ):
        raise ValueError("No registered incomplete Penn sequence")
    names = [f"frames/1450/{i:06}.jpg" for i in range(121, 155)]
    acquire(root, names, 192000, read(PLAN)["max_bytes"])
    records = [
        dict(frame=i, bytes=(root / name).stat().st_size, sha256=sha256(root / name))
        for i, name in enumerate(names, 121)
    ]
    write_json(
        out,
        dict(
            primary_review_sha256=sha256(manifest),
            clip="1450",
            frames=records,
            unique_source_bytes=sum(r["bytes"] for r in records),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("roster", "frames", "tail"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    if args.task == "roster":
        roster(args.cache, args.out)
    elif args.task == "frames":
        frames(args.cache, args.manifest, args.out)
    else:
        tail(args.cache, args.manifest, args.out)
