"""Compare projected arm travel and shoulder/hip timing on the locked RGB panels."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from statistics import median

from study_c_directional_pushups import ROOT, floor, panel_paths
from movesight.coaching._core.rules.floor_motion import shoulder_travel
from movesight.coaching._core.rules.side_view import FLOOR_EVIDENCE_GAP_MS, _observe

LEGACY = ROOT / "configs/experimental_floor_caution.json"
PROFILE = ROOT / "configs/experimental_shoulder_travel.json"
PANELS = ("development", "transfer", "later", "middle")
# Keep all tested operating points, including false positives and abstentions.
LAG_RATIOS = (.01, .02, .03)


def load_panel(panel):
    lf, sf, pf = panel_paths("later" if panel == "middle" else panel)
    labels, sources = floor.locked_inputs(lf, sf)
    poses = floor.load_poses(pf, labels, sources)
    if panel == "middle":
        extra, _ = floor.locked_inputs(ROOT/"docs/C/evidence/v092/middle_labels.json", sf)
        earlier, _ = floor.locked_inputs(*panel_paths("transfer")[:2])
        low, high = floor.read(ROOT/"configs/c_floor_intervals_plan.json")["interval"]
        for key, clip in extra.items():
            if any(clip[field] != labels[key][field] for field in ("roi", "head_side", "variant", "source_sha256")):
                raise ValueError("Follow-up changed source mapping")
            if not (earlier[key]["reps"][-1]["last"] < low <= clip["reps"][0]["first"]
                    < clip["reps"][-1]["last"] <= high < labels[key]["reps"][0]["first"]):
                raise ValueError("Follow-up intervals overlap an earlier panel")
        labels = extra
    return labels, sources, poses


def phase_drop(rows, phase, settings):
    section = [r for r in rows if r.phase == phase]
    usable = [r for r in section if r.hip_drop is not None]
    if len(usable) < settings.min_valid_samples or len(usable) < settings.min_valid_coverage * len(section):
        return None
    times = [section[0].t_ms, *[r.t_ms for r in usable], section[-1].t_ms]
    if (usable[-1].t_ms - usable[0].t_ms < settings.stable_window_ms
            or max(b - a for a, b in zip(times, times[1:])) > min(FLOOR_EVIDENCE_GAP_MS, settings.max_gap_ms)):
        return None
    return median(r.hip_drop for r in usable)


def compare(panel, cfg, old):
    labels, sources, poses = load_panel(panel)
    for key, clip in sorted(labels.items()):
        context = floor.SetContext(key, "set", 1, "pushup", "manual", "pushup_side_v1",
                                   floor.CHECKS, cfg.digest(), "offline")
        for index, label in enumerate(clip["reps"], 1):
            detail, samples, rep = floor.rep_inputs(poses[key], clip, label["first"], label["last"], context, cfg, index)
            checks = [floor.evaluate_checks(samples, rep, context, c.rules) for c in (old, cfg)]
            arm, trunk = [[_observe(i, p, m, check, cfg.rules) for i, (p, m) in enumerate(samples)]
                          for check in floor.CHECKS]
            travel = shoulder_travel(samples, arm, cfg.rules, gap_ms=FLOOR_EVIDENCE_GAP_MS)
            angles = [row.angle for row in arm if row.angle is not None]
            turns = [row.angle for row in arm if row.angle is not None and row.phase == "turning"]
            turning, rising = (phase_drop(trunk, phase, cfg.rules) for phase in ("turning", "rising"))
            lag = None if turning is None or rising is None else rising - turning
            yield dict(panel=panel, clip=key, rep=index, person_group=sources[key]["person_group"],
                       variant=clip["variant"], first=label["first"], last=label["last"],
                       visual_bottom=label["bottom"], estimated_turn=detail["measured_turn_frame"], side=detail["side"],
                       reference={k:label[k] for k in ("range", "trunk")},
                       legacy={c.check_id:c.verdict for c in checks[0]},
                       candidate={c.check_id:c.verdict for c in checks[1]},
                       candidate_reasons={c.check_id:c.reason_code for c in checks[1]},
                       elbow_excursion_deg=max(angles)-min(angles) if angles else None,
                       turning_elbow_median_deg=median(turns) if turns else None,
                       shoulder_travel=travel, turning_hip_offset=turning, rising_hip_offset=rising, rising_lag=lag)


def summarize(rows):
    result = {}
    for name in PANELS:
        panel = [r for r in rows if r["panel"] == name and r["variant"] == "palms_toes_floor"]
        summary = {"standard_floor_reps": len(panel)}
        for label, check, classes in (("range", floor.CHECKS[0], ("pass", "shallow", "unknown")),
                                      ("trunk", floor.CHECKS[1], ("sag", "straight", "pike", "unknown"))):
            table = {}
            for kind in classes:
                hits = [r for r in panel if r["reference"][label] == kind]
                table[kind] = {v: dict(Counter(r[v][check] for r in hits)) for v in ("legacy", "candidate")}
                if label == "trunk":
                    lags = [r["rising_lag"] for r in hits if r["rising_lag"] is not None]
                    table[kind]["lag"] = dict(reps=len(hits), measured=len(lags),
                        min_max=[min(lags), max(lags)] if lags else None,
                        above={str(t):sum(v >= t for v in lags) for t in LAG_RATIOS})
            summary[label] = table
        result[name] = summary
    return result


def rgb_review(out):
    from PIL import Image, ImageDraw
    # Display original images alongside landmarks, for the three range false alarms,
    # the two shallow controls, all 021 sag examples and straight/pike comparators.
    keys = {"e221cf56", "15aaf44a", "21c5f083", "a450c190", "d79cdc9a"}
    sources_on_disk = floor.inventory()
    for panel in ("transfer", "later", "middle"):
        labels, _, poses = load_panel(panel)
        for key, clip in sorted(labels.items()):
            if panel != "middle" and key not in keys:
                continue
            source = sources_on_disk[key][0]
            if floor.sha256(source) != clip["source_sha256"]:
                raise ValueError("Changed RGB source: " + key)
            for index, label in enumerate(clip["reps"], 1):
                bottom = label["bottom"]
                anchors = [label["first"], (bottom+label["first"])//2, bottom,
                           (bottom+label["last"])//2, label["last"]]
                sheet = Image.new("RGB", (5*220, 2*148+20), "white")
                metadata = ImageDraw.Draw(sheet)
                for i, pts, rgb in floor.decoded_frames(source, anchors[0], anchors[-1]):
                    if i not in anchors:
                        continue
                    mark = rgb.copy()
                    draw = ImageDraw.Draw(mark)
                    frame = poses[key][i]
                    if frame[1] != pts or rgb.size != tuple(frame[2:4]):
                        raise ValueError("RGB and pose differ")
                    points = floor.foreground(frame, clip)
                    for side, color in ((1, "cyan"), (0, "lime")):
                        for a, b in ((11,13),(13,15),(11,23),(23,27)):
                            if points and all(points[j+side][2]>=.6 and points[j+side][3]>=.5 for j in (a,b)):
                                draw.line([(points[j+side][0]*rgb.width,points[j+side][1]*rgb.height)
                                           for j in (a,b)], fill=color, width=max(3,rgb.width//260))
                    col = anchors.index(i)
                    for row, item in enumerate((rgb, mark)):
                        crop = item.crop(clip["roi"])
                        crop.thumbnail((220,146))
                        sheet.paste(crop, (col*220, row*148))
                    metadata.text((col*220,297), f"{key} {i} / {pts}ms", fill="black")
                sheet.save(out/f"{panel}_{key}_{index}.jpg", quality=92)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--rgb", action="store_true", help="Render paired raw/pose frames from cached originals")
    args = parser.parse_args()
    cfg, old = map(floor.load_config, (PROFILE, LEGACY))
    rows = [r for panel in PANELS for r in compare(panel, cfg, old)]
    args.out.mkdir(parents=True, exist_ok=False)
    floor.write_jsonl(args.out/"repetitions.jsonl", rows)
    floor.write_json(args.out/"report.json", dict(legacy=old.digest(), candidate=cfg.digest(), panels=summarize(rows)))
    if args.rgb:
        rgb_review(args.out)
    print(len(rows), "repetitions")
