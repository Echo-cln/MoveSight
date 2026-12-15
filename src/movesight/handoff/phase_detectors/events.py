"""Split continuous observations at credible returns, reversals and holds."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from math import hypot
from statistics import median

from .signals import excursion, start_plausible


@dataclass(frozen=True)
class Peak:
    start: int
    departure: int
    apex_start: int
    apex_end: int
    returned: int
    stop: int
    peak: int
    amplitude: float


def runs(mask):
    """Consecutive True runs as inclusive index pairs."""
    for flag, indices in groupby(range(len(mask)), key=mask.__getitem__):
        if flag:
            group = list(indices)
            yield group[0], group[-1]


def filtered(rows):
    # A 3-sample median rejects an isolated spike, never bridging gaps.
    result = [rows[0]]
    for i in range(1, len(rows) - 1):
        result.append(tuple(median(x) for x in zip(*rows[i - 1:i + 2])))
    result.append(rows[-1])
    return result


def excursions(values, times, floor, reasons):
    """Positive outward motion between two returns to a local rest band."""
    order = sorted(values)
    baseline = order[int((len(order) - 1) * .05)]
    span = order[int((len(order) - 1) * .95)] - baseline
    # The cap limits sensitivity to abnormally large stray points. Even
    # a short rep surrounded by a long pause must clear the noise gate.
    band = min(floor * .50, max(.22 * span, .18 * floor))
    low = [x <= baseline + band for x in values]
    rest = [(a, b) for a, b in runs(low) if b > a and times[b] - times[a] >= 35]
    if not rest:
        reasons.add("NO_STABLE_START_OR_RETURN")
        return
    if max(values[:rest[0][0] + 1]) - baseline >= floor:
        reasons.add("LEADING_PARTIAL")
    if max(values[rest[-1][1]:]) - baseline >= floor:
        reasons.add("TRAILING_PARTIAL")
    for j, ((a, b), (c, d)) in enumerate(zip(rest, rest[1:])):
        peak = max(range(b + 1, c), key=values.__getitem__)
        # A wide rest band from a larger neighbouring rep can swallow the
        # first part of a small rep. Measure local excursion from the resting
        # medians, not the last sample on the upward slope of the band.
        local_base = max(median(values[a:b + 1]), median(values[c:d + 1]))
        size = values[peak] - local_base
        if size < floor * .80 or values[peak] - baseline < floor:
            continue
        if c - b < 5 or times[c] - times[b] < 200:
            reasons.add("MOTION_TOO_BRIEF")
            continue
        # Do not join separate peaks across a shallow/incomplete reset.
        inner = values[b + 1:c]
        # Only the part above the return band can distinguish multiple tops.
        # Counting the resting shoulders in this test would merge shallow peaks.
        above_band = values[peak] - max(values[b], values[c])
        high = values[peak] - .24 * above_band
        maxima = [i for i, v in enumerate(inner) if v >= high]
        if min(inner[maxima[0]:maxima[-1] + 1]) < values[peak] - .55 * above_band:
            reasons.add("UNRESOLVED_MULTIPLE_PEAKS")
            continue
        lo = hi = peak
        apex_threshold = values[peak] - .10 * size
        while lo > b + 1 and values[lo - 1] >= apex_threshold:
            lo -= 1
        while hi < c - 1 and values[hi + 1] >= apex_threshold:
            hi += 1
        if lo == hi:
            if lo > b + 1 and values[lo - 1] > values[hi + 1]:
                lo -= 1
            else:
                hi += 1
        if lo <= b + 1 or hi >= c - 1:
            reasons.add("TURNING_POINT_UNRESOLVED")
            continue
        # Adjacent accepted repetitions have disjoint rest intervals.
        start = (a + b) // 2 + 1 if j else a
        stop = (c + d) // 2 if j + 2 < len(rest) else d
        yield Peak(start, b + 1, lo, hi, c, stop, peak, size)


def dynamic(aid, profile, rows, times, reasons):
    values = [excursion(profile, row) for row in rows]
    for peak in excursions(values, times, profile.floor, reasons):
        b, c = peak.departure - 1, peak.returned
        if not all(start_plausible(aid, rows[i]) for i in (b, c)):
            reasons.add("START_POSTURE_UNCONFIRMED")
            continue
        idx = range(b + 1, c)
        peaks = [max(idx, key=lambda i: profile.direction * rows[i][k]) for k in range(len(rows[b]))]
        changes = [min(profile.direction * (rows[p][k] - rows[i][k]) for i in (b, c))
                   for k, p in enumerate(peaks)]
        evidence = {"excursion": round(peak.amplitude, 6), "peak_t_ms": times[peak.peak],
                    "channel_peak_t_ms": [times[i] for i in peaks],
                    "channel_changes": [round(v, 6) for v in changes]}
        if profile.family == "jack":
            # Keep both events in the configured open_cycle for pre-DTW lag.
            if min(changes[:2]) < .30 or changes[2] < .12:
                reasons.add("ARMS_OR_FEET_INCOMPLETE")
                continue
            end_open = max(peak.apex_end, *peaks) + 1
            if c - end_open < 2:
                reasons.add("CLOSING_EVENT_INCOMPLETE")
                continue
            yield [peak.start, b + 1, end_open, c, peak.stop + 1], evidence
        else:
            if len(changes) > 1 and min(changes) < .65 * profile.floor:
                reasons.add("BILATERAL_MOTION_INCOMPLETE")
                continue
            yield [peak.start, b + 1, peak.apex_start, peak.apex_end + 1, c, peak.stop + 1], evidence


def side_motion(aid, row, initial):
    """Left and right activity relative to the starting pose in native units."""
    if aid == "dead_bug":
        # Left arm + right knee must extend together, then vice versa.
        return tuple(min(row[k] - initial[k], row[3 - k] - initial[3 - k]) for k in (0, 1))
    if aid == "mountain_climber":
        # A projecting knee alone cannot establish a drive to the chest.
        return tuple(min(initial[k] - row[k], (initial[k + 2] - row[k + 2]) / 100) for k in (0, 1))
    # Reverse lunge: projected ankle travel identifies the stepping foot.
    # Knee flexion establishes the lower position. Require both.
    bend = min(initial[k] - row[k] for k in (0, 1))
    return tuple(min(bend, 100 * hypot(row[k] - initial[k], row[k + 1] - initial[k + 1]) / initial[7])
                 for k in (3, 5))


def alternating(aid, profile, rows, times, reasons):
    initial = tuple(median(column) for column in zip(*rows[:3]))
    if not start_plausible(aid, initial):
        reasons.add("START_POSTURE_UNCONFIRMED")
        return
    sides = [side_motion(aid, row, initial) for row in rows]
    values = [max(0, *v) for v in sides]
    left = None
    for peak in excursions(values, times, profile.floor, reasons):
        pair = sides[peak.peak]
        if min(pair) > .55 * max(pair):
            reasons.add("AMBIGUOUS_ALTERNATING_SIDE")
            left = None
            continue
        if pair[0] > pair[1]:
            if left:
                reasons.add("REPEATED_SAME_SIDE")
            left = peak
            continue
        if not left:
            reasons.add("EXPECTED_LEFT_FIRST")
            continue
        # A failed extra excursion must not be silently swallowed by reset.
        if max(values[left.returned:peak.departure]) >= profile.floor:
            reasons.add("INTERRUPTED_ALTERNATION")
            left = None
            continue
        starts = [left.start, left.departure, left.apex_start, left.apex_end + 1,
                  peak.departure, peak.apex_start, peak.apex_end + 1, peak.stop + 1]
        yield starts, {"order": ["left", "right"], "left_peak_t_ms": times[left.peak],
                       "right_peak_t_ms": times[peak.peak], "left_excursion": round(left.amplitude, 6),
                       "right_excursion": round(peak.amplitude, 6)}
        left = None
    if left:
        reasons.add("MISSING_RIGHT_HALF")


def holds(rows, times, reasons):
    # Use calibrated-in-image predicates only. No contact/force classification.
    aligned = []
    for i, (offset, height, elbow) in enumerate(rows):
        # Entry/exit can already be nearly horizontal. Require a plateau
        # in hip height and body line before starting the hold clock.
        window = rows[max(0, i - 2):i + 3]
        stable = all(max(channel) - min(channel) <= .045 for channel in list(zip(*window))[:2])
        aligned.append(stable and offset <= .20 and abs(height) <= .65 and abs(elbow) <= .35)
    spans = list(runs(aligned))
    for j, (a, b) in enumerate(spans):
        prev_stop = spans[j - 1][1] if j else -1
        next_start = spans[j + 1][0] if j + 1 < len(spans) else len(rows)
        if a - prev_stop < 3 or next_start - b < 3:
            reasons.add("HOLD_ENTRY_OR_EXIT_MISSING")
            continue
        duration = times[b] - times[a]
        if duration < 1000:
            reasons.add("HOLD_TOO_SHORT")
            continue
        heights = [r[1] for r in rows[a:b + 1]]
        if max(heights) - min(heights) > .15:
            reasons.add("UNSTABLE_HOLD")
            continue
        start = (a + prev_stop) // 2 + 1 if j else 0
        stop = (b + next_start) // 2 if j + 1 < len(spans) else len(rows) - 1
        center = tuple(median(v) for v in zip(*rows[a:b + 1]))
        def moved(window):
            return any(max(abs(x - y) for x, y in zip(row, center)) > .075 for row in window)
        if not moved(rows[start:a]) or not moved(rows[b + 1:stop + 1]):
            reasons.add("HOLD_ENTRY_OR_EXIT_MISSING")
            continue
        yield [start, a, b + 1, stop + 1], {"hold_ms": duration, "height_range": round(max(heights) - min(heights), 6)}
