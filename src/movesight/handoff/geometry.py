"""Small, dependency-free 2-D geometry primitives.

Coordinates are aspect-corrected pixels; normalized distances use the visible
torso length. Proxy polygons describe the skeleton, never the skin silhouette.
"""
from __future__ import annotations

import math

VISIBILITY_MIN = 0.5  # engineering setting, not a validated confidence cutoff
EPS = 1e-9
REGION_SEGMENTS = {
    "left_upper_arm": (11, 13), "right_upper_arm": (12, 14),
    "left_forearm": (13, 15), "right_forearm": (14, 16),
    "pelvis": (23, 24),
    "left_thigh": (23, 25), "right_thigh": (24, 26),
    "left_shin": (25, 27), "right_shin": (26, 28),
    "left_foot": (29, 31), "right_foot": (30, 32),
}


def point(frame, index, width, height, min_visibility=VISIBILITY_MIN):
    p = frame["landmarks"][index]
    if p is None or p["visibility"] < min_visibility:
        return None
    if p.get("presence", 1.0) < min_visibility:
        return None
    if not (0 <= p["x"] <= 1 and 0 <= p["y"] <= 1):
        return None
    return p["x"] * width, p["y"] * height


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def midpoint(a, b):
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2


def angle(a, b, c):
    u, v = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
    denom = math.hypot(*u) * math.hypot(*v)
    if denom <= EPS:
        return None
    return math.degrees(math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / denom))))


def torso(frame, width, height):
    """Return (hip root, shoulder root, scale, source), or None.

    Both visible sides are preferred. A visible same-side shoulder/hip pair is
    sufficient for a side-view recording; hidden points are never imputed.
    """
    p = {i: point(frame, i, width, height) for i in (11, 12, 23, 24)}
    if all(p.values()):
        shoulder, hip, source = midpoint(p[11], p[12]), midpoint(p[23], p[24]), "bilateral_midpoints"
    elif p[11] is not None and p[23] is not None:
        shoulder, hip, source = p[11], p[23], "visible_left_shoulder_hip"
    elif p[12] is not None and p[24] is not None:
        shoulder, hip, source = p[12], p[24], "visible_right_shoulder_hip"
    else:
        return None
    scale = distance(shoulder, hip)
    if scale <= EPS:
        return None
    return hip, shoulder, scale, source


def normalized_points(frame, width, height):
    t = torso(frame, width, height)
    if t is None:
        return None
    origin, _, scale, source = t
    points = []
    for i in range(33):
        p = point(frame, i, width, height)
        points.append(None if p is None else ((p[0] - origin[0]) / scale, (p[1] - origin[1]) / scale))
    return points, source


def line_offset(a, b, c):
    length = distance(a, c)
    if length <= EPS:
        return None
    return abs((c[0] - a[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (c[1] - a[1])) / length


def convex_hull(points):
    points = sorted(set(points))
    if len(points) <= 1:
        return points
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def polygon_area(poly):
    if len(poly) < 3:
        return 0.0
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))) / 2


def polygon_intersection(subject, clip):
    """Sutherland-Hodgman clipping for counterclockwise convex polygons."""
    output = list(subject)
    for a, b in zip(clip, clip[1:] + clip[:1]):
        old, output = output, []
        if not old:
            break
        def side(p):
            return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        previous = old[-1]
        for current in old:
            sp, sc = side(previous), side(current)
            if (sc >= -EPS) != (sp >= -EPS):
                denom = sp - sc
                if abs(denom) > EPS:
                    t = sp / denom
                    output.append((previous[0] + t * (current[0] - previous[0]), previous[1] + t * (current[1] - previous[1])))
            if sc >= -EPS:
                output.append(current)
            previous = current
    return output


def region_polygon(points, name, thickness=0.12):
    if name == "torso":
        p = [points[i] for i in (11, 12, 23, 24)]
        return None if any(x is None for x in p) else convex_hull(p)
    indices = REGION_SEGMENTS.get(name)
    if not indices:
        return None
    a, b = (points[i] for i in indices)
    if a is None or b is None:
        return None
    length = distance(a, b)
    if length <= EPS:
        return None
    dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    radius = thickness / 2
    # Fixed torso-relative strip width; no per-region fitting to the user.
    return convex_hull([
        (a[0] - dy * radius, a[1] + dx * radius),
        (a[0] + dy * radius, a[1] - dx * radius),
        (b[0] + dy * radius, b[1] - dx * radius),
        (b[0] - dy * radius, b[1] + dx * radius),
    ])


def region_iou(user_frame, reference_frame, user_size, reference_size, name):
    un = normalized_points(user_frame, *user_size)
    rn = normalized_points(reference_frame, *reference_size)
    if un is None or rn is None:
        return None
    # Different normalization fallback conventions can shift polygons, so decline
    # rather than mixing a hip midpoint origin with a unilateral hip origin.
    if un[1] != rn[1]:
        return None
    u, r = region_polygon(un[0], name), region_polygon(rn[0], name)
    if u is None or r is None or min(polygon_area(u), polygon_area(r)) <= EPS:
        return None
    intersection = polygon_area(polygon_intersection(u, r))
    union = polygon_area(u) + polygon_area(r) - intersection
    return max(0.0, min(1.0, intersection / union)) if union > EPS else None
