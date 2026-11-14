"""Small, dependency-free geometry helpers for image-space example rules.

Normalized x and y have different scales on a rectangular image. Convert to
pixels before computing an angle; a missing/degenerate measurement is None.
"""
from math import acos, degrees, hypot, isfinite

from movesight.coaching._core.contracts.reference import Landmark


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
