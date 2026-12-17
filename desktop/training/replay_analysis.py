"""Explain a replay dump: what was missed, what was counted twice, and where.

Usage: python training/replay_analysis.py <dump.json> [variant]
Reads the file written by `node tests/replay.mjs --dump`. Prints recall and delay per camera,
orientation band and error type, the verdicts given to matched repetitions, and classifies
every unmatched detection.
"""
import collections
import json
import sys

path = sys.argv[1]
variant = sys.argv[2] if len(sys.argv) > 2 else None
runs = [r for r in json.load(open(path, encoding="utf-8")) if variant is None or r["variant"] == variant]
if not runs:
    raise SystemExit("no runs for " + str(variant))


def band(angle):
    a = abs(angle)
    return "0-20" if a < 20 else "20-45" if a < 45 else "45-70" if a < 70 else "70-80" if a < 80 else "80-90"


def error_of(rep):
    return rep["errors"][0] if rep["errors"] else "correct"


def median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else None


groups = {key: collections.defaultdict(lambda: [0, 0]) for key in ("camera", "band", "error", "person", "recording")}
loose_groups = {key: collections.defaultdict(lambda: [0, 0]) for key in ("band", "recording")}
delays = collections.defaultdict(list)
loose_delays = collections.defaultdict(list)
unmatched = collections.Counter()
verdict = collections.Counter()
peaks = collections.defaultdict(list)
matrix = collections.defaultdict(dict)
missed, missed_by_error, missed_peak = collections.Counter(), collections.Counter(), collections.defaultdict(list)
total = matched = loose_total = 0
for run in runs:
    header, truth, found = run["header"], run["header"]["truth"], run["found"]
    pairs = [tuple(p) for p in run["pairs"]]
    matched_truth = {t for t, _ in pairs}
    matched_found = {d for _, d in pairs}
    recording = "%s/cam%d" % (header["person"], header["camera"])
    total += len(truth)
    matched += len(pairs)
    for index, rep in enumerate(truth):
        error = error_of(rep)
        # Lenient: the system produced a confirmation anywhere inside the annotated repetition.
        hits = [d for d, det in enumerate(found)
                if rep["first_ms"] - 200 <= det["end"] <= rep["last_ms"] + 400 and det["start"] >= rep["first_ms"] - 800]
        if hits:
            loose_total += 1
            det = min((found[d] for d in hits), key=lambda det: abs(det["end"] - rep["last_ms"]))
            loose_delays[band(rep["view_angle"])].append(det["end"] - rep["last_ms"])
            for key, value in (("band", band(rep["view_angle"])), ("recording", recording)):
                loose_groups[key][value][0] += 1
        for key, value in (("band", band(rep["view_angle"])), ("recording", recording)):
            loose_groups[key][value][1] += 1
            matrix[recording].setdefault(str(rep["view_angle"]), [0, 0])[1] += 1
            if hits:
                matrix[recording][str(rep["view_angle"])][0] += 1
        for key, value in (("camera", "cam%d" % header["camera"]), ("band", band(rep["view_angle"])),
                           ("error", error), ("person", header["person"]), ("recording", recording)):
            groups[key][value][0] += index in matched_truth
            groups[key][value][1] += 1
        if index not in matched_truth:
            # A repetition without a confirmation: was a cycle run and given up, and why?
            overl = [d for d in run.get("discarded", []) if d["start"] <= rep["last_ms"] + 400 and d["end"] >= rep["first_ms"] - 300]
            if not overl:
                missed["no cycle ran"] += 1
                missed_by_error[("no cycle ran", error)] += 1
            for d in overl:
                why = d.get("why", "?")
                missed[why] += 1
                missed_by_error[(why, error)] += 1
                missed_peak.setdefault(why, []).append(d["peak"])
            if "--list" in sys.argv:
                print("MISSED %s rep %d view %+d %s first %d last %d return %s" % (recording, index, rep["view_angle"], error, rep["first_ms"], rep["last_ms"], rep.get("return_ms")))
    for t, d in pairs:
        delays[band(truth[t]["view_angle"])].append(found[d]["end"] - (truth[t].get("return_ms") or truth[t]["last_ms"]))
        verdict[(error_of(truth[t]), found[d]["quality"])] += 1
        peaks[error_of(truth[t])].append(found[d]["peak"])
    for index, detection in enumerate(found):
        if index in matched_found:
            continue
        end = detection["end"]
        near = [(abs(end - rep["last_ms"]), i) for i, rep in enumerate(truth) if abs(end - rep["last_ms"]) <= 3500]
        if not near:
            unmatched["no annotated repetition within 3.5 s"] += 1
            if "--list" in sys.argv:
                print("EXTRA  %s confirmation %d (%+d ms after the last repetition) start %d drop %s" % (
                    recording, end, end - truth[-1]["last_ms"], detection["start"], detection.get("hipDrop")))
            continue
        _, i = min(near)
        rep = truth[i]
        if "--list" in sys.argv:
            print("EXTRA  %s confirmation %d (%+d ms after rep %d end) start %d view %+d near %s drop %s" % (
                recording, end, end - rep["last_ms"], i, detection["start"], rep["view_angle"], error_of(rep), detection.get("hipDrop")))
        inside = rep["first_ms"] - 200 <= end <= rep["last_ms"] + 400
        kind = ("inside an annotated repetition" if inside else "between annotated repetitions") + \
               (" / annotation unmatched" if i not in matched_truth else " / annotation matched by another detection")
        unmatched["%s / %s / %+d ms" % (kind, band(rep["view_angle"]), round((end - rep["last_ms"]) / 400) * 400)] += 1

print("variant", runs[0]["variant"], "recordings", len(runs))
print("strict matched %d / %d = %.1f%%;  lenient (any confirmation inside the repetition) %d = %.1f%%" % (
    matched, total, 100 * matched / max(1, total), loose_total, 100 * loose_total / max(1, total)))
for key in ("recording", "camera", "band", "error", "person"):
    print(key.ljust(9), "  ".join("%s %d/%d=%.0f%%" % (name, m, n, 100 * m / max(1, n)) for name, (m, n) in sorted(groups[key].items())))
print("lenient by band ", "  ".join("%s %d/%d=%.0f%%" % (name, m, n, 100 * m / max(1, n)) for name, (m, n) in sorted(loose_groups["band"].items())))
print("lenient by file ", "  ".join("%s %d/%d" % (name, m, n) for name, (m, n) in sorted(loose_groups["recording"].items())))
angles = sorted({a for cells in matrix.values() for a in cells}, key=int)
print("lenient by viewing angle (each cell about 10 repetitions)")
print("%-13s%s" % ("", "".join(a.rjust(6) for a in angles)))
for recording in sorted(matrix):
    print("%-13s%s" % (recording, "".join(("%d/%d" % tuple(matrix[recording][a])).rjust(6) if a in matrix[recording] else "-".rjust(6) for a in angles)))
print("unmatched detections:")
for kind, n in unmatched.most_common():
    print("   %4d  %s" % (n, kind))
print("missed repetitions by reason (travel = hip and shoulder did not move together, unconfirmed = hip drop "
      "below 12% of the torso, short = under 400 ms, range = below the minimum excursion):")
for why, n in missed.most_common():
    print("   %4d  %-12s median peak %s   %s" % (n, why, None if not missed_peak.get(why) else round(median(missed_peak[why]), 1),
                                              {e: c for (w, e), c in missed_by_error.items() if w == why}))
print("strict delay by band (median ms):", {k: median(v) for k, v in sorted(delays.items())})
print("lenient delay by band (median ms):", {k: median(v) for k, v in sorted(loose_delays.items())})
print("system verdict by annotated type (matched repetitions):")
for (error, quality), n in sorted(verdict.items()):
    print("   %-22s %-8s %d" % (error, quality, n))
print("median measured peak by annotated type:", {k: round(median(v), 1) for k, v in sorted(peaks.items())})
