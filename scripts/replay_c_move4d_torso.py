"""Compare the actual C torso rule and the full-visibility study on calibrated single-view scans."""

import argparse
from pathlib import Path

import numpy as np
from replay_c_grouped_range import public_final
from study_c_grouped_floor import score
from study_c_move4d import EVIDENCE, ROOT
from study_c_side_camera_squat import CHECKS
from study_c_side_pushups import (
    AnalysisContext,
    EventMeta,
    FrameMeta,
    Landmark,
    MotionFrame,
    PoseFrame,
    RepEvent,
    SetContext,
    load_config,
    read,
    sha256,
    write_json,
)

from movesight.coaching.registry import definitions

CHECK = "squat_torso_control"
CFG = ROOT / "configs/experimental_shoulder_travel.json"
PLAN = ROOT / "configs/c_move4d_public_torso.json"


def camera_points(row):
    if row["proj_matrix"] is None or row["keypoints_scores"] is None:
        return None, (None,) * 33
    m = np.array(row["proj_matrix"]).reshape(3, 4)
    axis = m[2, :3]
    center = m[:2, :3] @ axis / (axis @ axis)
    if not np.isfinite(center).all() or abs(center[0] - center[1]) > 0.01:
        raise ValueError("Unverified square image")
    w = round(float(2 * center[0] + 1))
    if w <= 1 or abs(w - (2 * center[0] + 1)) > 0.02:
        raise ValueError("Cannot recover the image extent")
    joints = []
    for x, y, confidence in np.array(row["keypoints_scores"]).reshape(33, 3):
        if not np.isfinite([x, y, confidence]).all() or not (
            0 <= x <= w and 0 <= y <= w and 0 <= confidence <= 1
        ):
            joints.append(None)
        else:
            joints.append(
                Landmark(float(x / w), float(y / w), 0.0, float(confidence), None)
            )
    return w, tuple(joints)


def replay(records, frames, side, session, cfg):
    first, bottom, last = frames
    ctx = SetContext(
        session,
        "side",
        1,
        "squat",
        "manual",
        "squat_side_v1",
        CHECKS,
        cfg.digest(),
        "offline",
    )
    context = AnalysisContext(ctx)
    rep_id = session + "-rep"
    observed = [camera_points(records[i]) for i in range(first, last + 1)]
    extent = next((w for w, _ in observed if w is not None), 1)
    pairs = []
    missing = 0
    phase = None
    for i, (w, pts) in enumerate(observed, first):
        t = round(i * 1000 / 30)
        if w is not None:
            extent = w
        m = FrameMeta("1.0.1", session, i, t, extent, extent, t * 1_000_000)
        visible = any(p is not None for p in pts)
        missing += not visible
        pose = PoseFrame(
            m,
            pts,
            "tracked" if visible else "no_person",
            side + "_side",
            "manual",
            None,
            () if visible else ("NO_PERSON",),
            context,
        )
        current = (
            "lowering" if i < bottom - 3 else "turning" if i <= bottom + 3 else "rising"
        )
        if phase != current:
            onset = t
            phase = current
        motion = MotionFrame(
            m,
            ctx.set_id,
            "squat",
            phase,
            onset,
            rep_id,
            0,
            visible,
            () if visible else ("NO_PERSON",),
            None,
            None,
            context,
        )
        pairs.append((pose, motion))
    end = round((last + 1) * 1000 / 30)
    event = EventMeta(
        "1.0.1",
        session + "-close",
        session,
        ctx.set_id,
        1,
        end,
        end * 1_000_000,
        "motion",
    )
    close = RepEvent(
        event,
        "rep.closed",
        rep_id,
        "squat",
        1,
        "completed",
        pairs[0][0].meta.t_ms,
        end,
        first,
        last + 1,
        1,
        None,
    )
    verdict = public_final(ctx, pairs, close, cfg, check_id=CHECK)
    return {
        "prediction": verdict.verdict,
        "reason": verdict.reason_code,
        "evidence_ms": [verdict.start_ms, verdict.end_ms],
        "no_pose_frames": missing,
        "check_version": definitions(cfg)[CHECK].check_version,
    }


def study(root1, root2, out):
    if out.exists():
        raise FileExistsError(out)
    cfg = load_config(CFG)
    first = read(EVIDENCE / "move4d_first_aligned.json")
    second = read(EVIDENCE / "move4d_second.json")
    batch1 = read(EVIDENCE / "move4d_side_aligned.json")
    batch2 = read(EVIDENCE / "move4d_side_confirmation.json")
    neutral = [r for r in first["rows"] if "virtual_camera" in r]
    bundles = (
        ("first_001", first, neutral, root1),
        ("first_selected", first, batch1["rows"], root1),
        ("second_selected", second, batch2["rows"], root2),
    )
    trials = []
    for name, ref, cohort, root in bundles:
        movements = {(r["person"], r["first"], r["last"]): r for r in ref["rows"]}
        expected = (
            (batch1 if name == "first_selected" else batch2)["sources"]
            if name != "first_001"
            else None
        )
        for r in cohort:
            person, a, b = r["person"], r["first"], r["last"]
            view_path = root / f"views_aligned_{person}.json"
            digest = (
                expected[person]["sha256"]
                if expected
                else first["virtual_views"]["reduced_sha256"]
            )
            if sha256(view_path) != digest:
                raise ValueError("Changed aligned view")
            views = read(view_path)
            camera = views["views"]["side"]
            measured = {
                x["frame"]: x for x in views["records"] if x["camera"] == camera
            }
            virtual = r["virtual_camera"]
            calib = virtual["correspondence"]["side"]
            if (
                calib["calibration_id"] != camera
                or not calib["verified"]
                or any(
                    measured[i]["source_image_row_id"] != calib["image_row_id"]
                    for i in range(a, b + 1)
                )
            ):
                raise ValueError("Unverified registered single view")
            original = movements[person, a, b]
            vote = replay(
                measured,
                (a, original["bottom"], b),
                virtual["side"],
                f"scan-{person}-{a}",
                cfg,
            )
            trials.append(
                {
                    "block": name,
                    "person": person,
                    "frames": [a, original["bottom"], b],
                    "truth": r["truth"]["torso"],
                    "full_visibility": virtual["torso"],
                    "camera_data_sha256": digest,
                    **vote,
                }
            )
    metrics = {}
    for name, _, _, _ in bundles:
        selected = [r for r in trials if r["block"] == name]
        metrics[name] = score(
            [r["truth"] for r in selected],
            [r["prediction"] for r in selected],
            ("pass", "fail"),
        )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "config_hash": cfg.digest(),
            "rows": trials,
            "metrics": metrics,
        },
    )
    print(
        [
            (
                r["person"],
                r["truth"],
                r["full_visibility"],
                r["prediction"],
                r["reason"],
            )
            for r in trials
        ]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--first", required=True, type=Path)
    p.add_argument("--second", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    study(args.first, args.second, args.out)
