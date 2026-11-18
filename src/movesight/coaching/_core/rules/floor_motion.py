"""Within-repetition shoulder travel relative to the supporting wrist."""
from itertools import groupby
from math import dist
from statistics import median

from ..geometry import pixel_point


def shoulder_travel(samples, arm_rows, settings, *, gap_ms):
    """Return descent and ascent excursion in projected arm lengths when both are observed."""
    indices = {row.index: row.joints for row in arm_rows if row.angle is not None}
    phases = [(phase, list(group)) for phase, group in
              groupby(enumerate(samples), key=lambda item: item[1][1].phase)]
    if [phase for phase, _ in phases] != ["lowering", "turning", "rising"]:
        return None
    if len({(p.meta.width, p.meta.height, p.view) for p, _ in samples}) != 1:
        return None
    _, lowering = phases[0]
    _, turning = phases[1]
    _, rising = phases[2]

    def edge_half(group, early):
        mid = (group[0][1][0].meta.t_ms + group[-1][1][0].meta.t_ms) / 2
        return [item for item in group if (item[1][0].meta.t_ms <= mid if early else item[1][0].meta.t_ms >= mid)]

    heights = []
    lengths = []
    for group in (edge_half(lowering, True), turning, edge_half(rising, False)):
        observed = [(i, p) for i, (p, _) in group if i in indices]
        if len(observed) < settings.min_valid_samples or len(observed) < settings.min_valid_coverage * len(group):
            return None
        times = [group[0][1][0].meta.t_ms, *[p.meta.t_ms for _, p in observed], group[-1][1][0].meta.t_ms]
        if max(b - a for a, b in zip(times, times[1:])) > min(settings.max_gap_ms, gap_ms):
            return None
        group_heights = []
        for i, pose in observed:
            shoulder, elbow, wrist = [pixel_point(pose.landmarks[j], pose.meta.width, pose.meta.height)
                                      for j in indices[i]]
            group_heights.append(wrist[1] - shoulder[1])
            lengths.append(dist(shoulder, elbow) + dist(elbow, wrist))
        heights.append(median(group_heights))
    scale = median(lengths)
    if scale < 2 * settings.min_reference_length_px:
        return None
    before, bottom, after = heights
    return (before - bottom) / scale, (after - bottom) / scale
