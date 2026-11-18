"""Small, dependency-free geometry helpers for image-space example rules.

Normalized x and y have different scales on a rectangular image. Convert to
pixels before computing an angle; a missing/degenerate measurement is None.
"""
from math import acos, degrees, hypot, isfinite

from movesight.coaching._core.contracts.reference import Landmark

HIP_DROP_MIN_HORIZONTAL = .70
HIP_DROP_MIN_ALONG, HIP_DROP_MAX_ALONG = .15, .75


def pixel_point(landmark: Landmark, width: int, height: int) -> tuple[float, float] | None:
    if width <= 0 or height <= 0:
        return None
    if not all(isfinite(v) for v in (landmark.x, landmark.y, landmark.z)):
        return None
    return landmark.x * width, landmark.y * height


def angle_degrees(
    first: tuple[float, float],
    vertex: tuple[float, float],
    last: tuple[float, float],
) -> float | None:
    """Return the unsigned 0..180 degree angle, or None for invalid vectors."""
    if not all(isfinite(v) for point in (first, vertex, last) for v in point):
        return None
    ux, uy = first[0] - vertex[0], first[1] - vertex[1]
    vx, vy = last[0] - vertex[0], last[1] - vertex[1]
    denominator = hypot(ux, uy) * hypot(vx, vy)
    if not isfinite(denominator) or denominator <= 1e-12:
        return None
    cosine = (ux * vx + uy * vy) / denominator
    return degrees(acos(max(-1.0, min(1.0, cosine))))


def landmark_angle_degrees(
    first: Landmark, vertex: Landmark, last: Landmark, width: int, height: int
) -> float | None:
    points = tuple(pixel_point(p, width, height) for p in (first, vertex, last))
    if any(p is None for p in points):
        return None
    return angle_degrees(*points)


def projected_angle_observable(first, vertex, last, *, min_length=5.0, min_ratio=.25):
    """Reject unresolved image segments; this does not prove correct 3D viewing.

    The shorter/longer projected segment ratio is invariant to translation,
    reflection and uniform image scale. The pixel floor separately rejects
    insufficient image resolution. It is an experimental quality gate, not an
    anatomical proportion or a reconstructed 3D limb length.
    """
    if not all(isfinite(v) for point in (first, vertex, last) for v in point):
        return False
    lengths=(hypot(first[0]-vertex[0],first[1]-vertex[1]),
             hypot(last[0]-vertex[0],last[1]-vertex[1]))
    return min(lengths)>=min_length and max(lengths)>0 and min(lengths)/max(lengths)>=min_ratio


def shoulder_span_to_torso(near, far, hip, min_length):
    """Pixel-space shoulder separation divided by the near shoulder-to-hip length."""
    if any(p is None for p in (near, far, hip)) or not all(isfinite(v) for p in (near, far, hip) for v in p):
        return None
    length = hypot(near[0] - hip[0], near[1] - hip[1])
    if length <= 0 or length < min_length:
        return None
    return hypot(near[0] - far[0], near[1] - far[1]) / length


def projected_hip_drop(shoulder, hip, ankle, min_length):
    """Signed perpendicular distance / shoulder-ankle length. Image y grows down."""
    if any(p is None or not all(isfinite(v) for v in p) for p in (shoulder, hip, ankle)):
        return None
    dx, dy = ankle[0] - shoulder[0], ankle[1] - shoulder[1]
    length = hypot(dx, dy)
    if length < min_length or not length or abs(dx) < HIP_DROP_MIN_HORIZONTAL * length:
        return None
    hx, hy = hip[0] - shoulder[0], hip[1] - shoulder[1]
    along = (hx * dx + hy * dy) / length**2
    if not HIP_DROP_MIN_ALONG <= along <= HIP_DROP_MAX_ALONG:
        return None
    direction = 1 if dx > 0 else -1
    return direction * (dx * hy - dy * hx) / length**2


def frontal_leg_spans(points, min_length, min_hip_width):
    """Return ipsilateral hip-to-ankle chord lengths in the input's isotropic units."""
    if any(p is None or not all(isfinite(v) for v in p) for p in points):
        return None
    lh, rh, _, _, la, ra = points
    hip_width, ankle_width = rh[0] - lh[0], ra[0] - la[0]
    if abs(hip_width) < min_hip_width or abs(ankle_width) < min_length or hip_width * ankle_width <= 0:
        return None
    if min(la[1] - lh[1], ra[1] - rh[1]) < min_length:
        return None
    return hypot(lh[0]-la[0], lh[1]-la[1]), hypot(rh[0]-ra[0], rh[1]-ra[1])
