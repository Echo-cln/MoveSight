"""Task 2 diagnostics: skeleton regions and *observed* 2-D reach.

Lengths and strips are geometric proxies, not muscle activation, physical
surface area, force or a medical range of motion. Reach uses a fixed within-clip
scale and never fills unseen angular sectors with an invented circle.
"""
from __future__ import annotations

import math
from statistics import median

from .geometry import point, midpoint, distance, convex_hull, polygon_area, REGION_SEGMENTS


LANDMARKS = [
    ("nose", "鼻"), ("left_eye_inner", "左眼内侧"), ("left_eye", "左眼"),
    ("left_eye_outer", "左眼外侧"), ("right_eye_inner", "右眼内侧"), ("right_eye", "右眼"),
    ("right_eye_outer", "右眼外侧"), ("left_ear", "左耳"), ("right_ear", "右耳"),
    ("mouth_left", "左嘴角"), ("mouth_right", "右嘴角"), ("left_shoulder", "左肩"),
    ("right_shoulder", "右肩"), ("left_elbow", "左肘"), ("right_elbow", "右肘"),
    ("left_wrist", "左腕"), ("right_wrist", "右腕"), ("left_pinky", "左小指侧标志"),
    ("right_pinky", "右小指侧标志"), ("left_index", "左食指标志"), ("right_index", "右食指标志"),
    ("left_thumb", "左拇指标志"), ("right_thumb", "右拇指标志"), ("left_hip", "左髋"),
    ("right_hip", "右髋"), ("left_knee", "左膝"), ("right_knee", "右膝"),
    ("left_ankle", "左踝"), ("right_ankle", "右踝"), ("left_heel", "左足跟"),
    ("right_heel", "右足跟"), ("left_foot_index", "左前足标志"), ("right_foot_index", "右前足标志"),
]


def _basis(frame, trace):
    w, h = trace["width"], trace["height"]
    if trace.get("view") == "side" and trace.get("visible_side") in ("left", "right"):
        a, b = (11, 23) if trace["visible_side"] == "left" else (12, 24)
        shoulder, hip = point(frame, a, w, h), point(frame, b, w, h)
        source = f"visible_{trace['visible_side']}_shoulder_hip"
    else:
        values = [point(frame, i, w, h) for i in (11, 12, 23, 24)]
        if any(p is None for p in values):
            return None
        shoulder, hip = midpoint(values[0], values[1]), midpoint(values[2], values[3])
        source = "bilateral_midpoints"
    if shoulder is None or hip is None:
        return None
    scale = distance(shoulder, hip)
    return (scale, source) if scale > 1e-6 else None


def describe_trace(trace: dict) -> dict:
    frames = trace["frames"]
    w, h = trace["width"], trace["height"]
    # Keep only annotated action time if annotations exist. This is not an auto phase detector.
    intervals = [(p["start_frame"], p["end_frame"]) for p in trace.get("phases", [])]
    chosen = [f for f in frames if not intervals or any(a <= f["frame_id"] <= b for a, b in intervals)]
    bases = [(f["frame_id"], _basis(f, trace)) for f in chosen]
    valid_bases = [(fid, x) for fid, x in bases if x is not None]
    baseline = valid_bases[:10]
    scale = median([x[0] for _, x in baseline]) if baseline else None
    summary = {"coordinate_space": "aspect_corrected_image_pixels", "projection_only": True,
        "scale_policy": "median_of_first_up_to_10_visible_annotated_torso_lengths_then_fixed",
        "scale_px": scale, "scale_frame_ids": [x[0] for x in baseline],
        "normalization_source": baseline[0][1][1] if baseline else None,
        "frames_in_annotations": len(chosen), "landmark_coverage": [], "regions": [], "reach": [],
        "limitations": ["Proxy regions do not describe skin boundaries or front/back anatomy.",
                        "Reach is only the visible reach in this recording, not maximum physiological ROM.",
                        "No force, muscle recruitment, pain, floor contact or equipment position is inferred.",
                        "Raw visible extrema retain original frames for review; not a validated outlier detector."]}
    for i, (name, zh) in enumerate(LANDMARKS):
        count = sum(point(f, i, w, h) is not None for f in chosen)
        summary["landmark_coverage"].append({"id": i, "name": name, "name_zh": zh,
            "valid_frames": count, "fraction": count/len(chosen) if chosen else 0})
    if scale is None:
        summary["reason"] = "NO_VISIBLE_TORSO_SCALE"
        return summary
    for name, indices in REGION_SEGMENTS.items():
        values = []
        for f in chosen:
            a, b = (point(f, i, w, h) for i in indices)
            if a is not None and b is not None:
                values.append((distance(a, b)/scale, f))
        if values:
            peak, f = max(values, key=lambda x: x[0])
            summary["regions"].append({"region": name, "point_ids": list(indices),
                "valid_frames": len(values), "mean_length_over_S": sum(v for v, _ in values)/len(values),
                "max_length_over_S": peak, "max_frame": f["frame_id"], "max_t_ms": f["t_ms"],
                "proxy_strip_full_width_over_S": 0.12, "mean_proxy_area_over_S2": 0.12*sum(v for v, _ in values)/len(values)})
        else:
            summary["regions"].append({"region": name, "point_ids": list(indices), "valid_frames": 0, "reason": "MISSING_ENDPOINTS"})
    # Midpoints subdivide the torso engineering polygon; they are not extra model predictions.
    torso_areas = {"torso_upper": [], "torso_lower": []}
    for f in chosen:
        p = [point(f, i, w, h) for i in (11, 12, 23, 24)]
        if any(x is None for x in p):
            continue
        ls, rs, lh, rh = p
        lm, rm = midpoint(ls, lh), midpoint(rs, rh)
        for name, poly in (("torso_upper", [ls, rs, rm, lm]), ("torso_lower", [lm, rm, rh, lh])):
            area = polygon_area(convex_hull(poly))/(scale*scale)
            if area > 1e-6:
                torso_areas[name].append(area)
    for name, areas in torso_areas.items():
        summary["regions"].append({"region": name, "point_ids": [11, 12, 23, 24],
            "boundary": "midpoints of same-side shoulder-hip segments", "view": trace["view"],
            "valid_frames": len(areas), "mean_proxy_area_over_S2": sum(areas)/len(areas) if areas else None,
            "reason": None if areas else "DEGENERATE_OR_OCCLUDED_TORSO_PROJECTION"})
    endpoints = [("left_hand_reach", 11, 15), ("right_hand_reach", 12, 16),
                 ("left_leg_reach", 23, 31), ("right_leg_reach", 24, 32)]
    for name, root, end in endpoints:
        bins = {}
        for f in chosen:
            a, b = point(f, root, w, h), point(f, end, w, h)
            if a is None or b is None:
                continue
            dx, dy = (b[0]-a[0])/scale, -(b[1]-a[1])/scale
            radius = math.hypot(dx, dy)
            degrees = math.degrees(math.atan2(dy, dx)) % 360
            bin_id = int(degrees // 15)
            record = {"radius_over_S": radius, "x_over_S": dx, "y_up_over_S": dy,
                      "frame_id": f["frame_id"], "t_ms": f["t_ms"]}
            bins.setdefault(bin_id, []).append(record)
        sectors = []
        for index, rows in sorted(bins.items()):
            peak = max(rows, key=lambda x: x["radius_over_S"])
            sectors.append({"start_degree": index*15, "end_degree": (index+1)*15,
                            "samples": len(rows), "observed_max": peak})
        summary["reach"].append({"name": name, "origin_point": root, "endpoint": end,
                                  "sector_width_degree": 15, "observed_sectors": sectors,
                                  "unobserved_sector_count": 24-len(sectors)})
    return summary
