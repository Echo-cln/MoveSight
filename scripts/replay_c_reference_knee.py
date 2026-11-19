"""Replay frontal camera queries with two earlier labelled source repetitions bound to their recording."""

import argparse
from dataclasses import replace
from pathlib import Path

from run_c_candidate_study import PEOPLE
from study_c_side_pushups import ROOT, read, write_json

from movesight.coaching._core.rules.personal_knee import bottom_ratio
from movesight.coaching.config import KneeSpacingReference, load_config
from movesight.coaching.engine import RuleBasedCoachingEngine
from movesight.coaching.public_sample import closed_event
from movesight.coaching.research import _prepare
from movesight.coaching.runtime import FakeClock, SequentialIds
from movesight.contracts import models as dto


def run(measurements, out, example=None):
    if out.exists() or (example is not None and example.exists()):
        raise FileExistsError("Use new output paths")
    exp = read(measurements)["true_frontal"]
    base = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    reps, _ = _prepare(ROOT / "data/public/rehab26", list(PEOPLE), "offline")
    native = {r.identity: r for r in reps if r.check == "squat_knee_alignment"}
    cases = []
    for person, cam in sorted({(r["group"], r["view"]) for r in exp["rows"]}):
        ref = sorted(
            (r for r in exp["supports"] if (r["group"], r["view"]) == (person, cam)),
            key=lambda r: r["first"],
        )
        anchor_poses = [[p for p, _ in native[r["trial"]].samples] for r in ref]
        values = [bottom_ratio(poses, base.rules)[0] for poses in anchor_poses]
        if any(
            v is None or abs(v - r["spacing"]) > 1e-7
            for v, r in zip(values, ref, strict=True)
        ):
            raise ValueError(
                "Portable support calculation differs from the measured reference"
            )
        meta = anchor_poses[0][0].meta
        session = f"rehab26-{person}-cam{cam}"
        bound = KneeSpacingReference(
            session,
            "front",
            1,
            meta.width,
            meta.height,
            ref[0]["last"],
            ref[1]["last"],
            *values,
        )
        cfg = replace(
            base,
            rules=replace(base.rules, squat_knee_reference=bound),
            config_version="c-coaching-0.9.3-personal-knee-research",
        )
        if example is not None and not cases:
            write_json(example, cfg.to_dict())
        for row in (r for r in exp["rows"] if (r["group"], r["view"]) == (person, cam)):
            rep = native[row["trial"]]
            ctx = replace(rep.context(cfg), session_id=session, set_id="front")
            clock = FakeClock()
            engine = RuleBasedCoachingEngine(cfg, clock, SequentialIds(rep.identity))
            engine.reset(ctx)
            close = closed_event(rep, clock)
            close = replace(
                close,
                meta=replace(
                    close.meta,
                    session_id=session,
                    set_id="front",
                    emitted_mono_ns=rep.end_ms * 1000000,
                ),
            )
            start = replace(
                close,
                event_type="rep.started",
                status="started",
                end_ms=None,
                end_frame_id=None,
                completed_index=None,
                meta=replace(
                    close.meta,
                    event_id=rep.identity + "-start",
                    source_t_ms=rep.start_ms,
                    emitted_mono_ns=rep.start_ms * 1000000,
                ),
            )
            for i, (p, m) in enumerate(rep.samples):
                meta = replace(
                    p.meta, session_id=session, captured_mono_ns=p.meta.t_ms * 1000000
                )
                clock.set_ns(meta.captured_mono_ns)
                engine.process(
                    replace(p, meta=meta),
                    dto.MotionResult(
                        replace(m, meta=meta, set_id="front"),
                        (start,) if i == 0 else (),
                    ),
                    ctx,
                )
            clock.set_ns(close.meta.emitted_mono_ns)
            (final,) = engine.flush(
                (close,), dto.Boundary(1, "front", rep.end_ms, rep.last, "stop"), ctx
            ).quality_events
            c = next(v for v in final.checks if v.check_id == "squat_knee_alignment")
            if (
                final.stage != "final"
                or engine.open_rep_ids
                or c.verdict != row["prediction"]
            ):
                raise ValueError(
                    f"Public replay differs for {rep.identity}: {c.verdict}/{c.reason_code} vs {row['prediction']}"
                )
            cases.append(
                {
                    "trial": rep.identity,
                    "truth": rep.truth,
                    "public": c.verdict,
                    "reason": c.reason_code,
                    "evidence_ms": [c.start_ms, c.end_ms],
                    "configuration": cfg.digest(),
                }
            )
    write_json(out, {"cases": cases, "metrics": exp["metrics"]})
    print("Public replay matched", len(cases), "frontal camera outcomes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--measurements", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--example-config", type=Path)
    args = p.parse_args()
    run(args.measurements, args.out, args.example_config)
