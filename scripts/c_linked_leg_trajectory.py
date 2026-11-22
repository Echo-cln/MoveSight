"""Fit observed two-phone leg trajectories with participant-specific segment lengths."""

import numpy as np
from study_c_capital_cross_ankle import triangulate
from study_c_projection_knee_ambiguity import angle, project

# Local joint order is hips, knees and ankles, each left then right.
EDGES = ((0, 2), (1, 3), (2, 4), (3, 5), (0, 1))


def lengths(x):
    return np.stack(
        [np.linalg.norm(x[:, a] - x[:, b], axis=-1) for a, b in EDGES], axis=1
    )


def anatomy(training):
    d = lengths(training)
    counts = np.isfinite(d).sum(axis=0)
    info = {"training_segment_observations": counts.tolist(), "anchored_ankles": []}
    if (counts < 10).any():
        return None, info
    target = np.nanmedian(d, axis=0)
    scale = float(target[:4].sum() / 2)
    if not np.isfinite(scale) or np.min(target) <= 1e-9:
        return None, info
    anchors = {}
    for j in (4, 5):
        points = training[:, j]
        points = points[np.isfinite(points).all(axis=-1)] / scale
        if len(points) >= 10:
            center = np.median(points, axis=0)
            if np.quantile(np.linalg.norm(points - center, axis=1), 0.9) <= 0.05:
                anchors[j] = center
    info.update(
        anchored_ankles=list(anchors), segment_medians=target.tolist(), leg_scale=scale
    )
    return (scale, target / scale, anchors), info


def objective(flat, observations, cameras, scales, target, anchors):
    x = flat.reshape(-1, 6, 3)
    grad = np.zeros_like(x)
    value = 0.0
    for p, obs, scale in zip(cameras, observations, scales, strict=True):
        h = x @ p[:, :3].T + p[:, 3]
        z = h[:, :, 2:]
        if np.min(z) <= 1e-9:
            return 1e20, grad.ravel()
        uv = h[:, :, :2] / z
        sigma = 0.02 * scale
        r = (uv - obs) / sigma
        robust = np.hypot(1.0, r)
        value += np.sum(r * r / (robust + 1)) / 24
        du = r / (24 * robust * sigma * z)
        grad += du @ p[:2, :3] - (du * uv).sum(axis=-1, keepdims=True) * p[2, :3]
    for n, (a, b) in enumerate(EDGES):
        delta = x[:, a] - x[:, b]
        distance = np.linalg.norm(delta, axis=1)
        error = distance - target[n]
        weight = 1 / (5 * 0.03**2)
        value += 0.5 * weight * np.sum(error**2)
        g = (weight * error / np.maximum(distance, 1e-12))[:, None] * delta
        grad[:, a] += g
        grad[:, b] -= g
    accel = np.diff(x, n=2, axis=0)
    weight = 1 / (18 * 0.02**2)
    value += 0.5 * weight * np.sum(accel**2)
    grad[:-2] += weight * accel
    grad[1:-1] -= 2 * weight * accel
    grad[2:] += weight * accel
    for j, center in anchors.items():
        delta = x[:, j] - center
        weight = 1 / (3 * len(anchors) * 0.05**2)
        value += 0.5 * weight * np.sum(delta**2)
        grad[:, j] += weight * delta
    return float(value), grad.ravel()


def fit_run(start, obs, cameras, scales, target, anchors):
    from scipy.optimize import minimize

    args = (obs, cameras, scales, target, anchors)
    before = objective(start.ravel(), *args)[0]
    result = minimize(
        objective,
        start.ravel(),
        args=args,
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 100, "maxcor": 6, "ftol": 1e-9},
    )
    x = result.x.reshape(start.shape)
    costs = {
        "before": before,
        "after": float(result.fun) if np.isfinite(result.fun) else None,
        "iterations": int(result.nit),
        "solver_status": int(result.status),
    }
    if not np.isfinite(x).all() or costs["after"] is None or result.fun > before + 1e-9:
        return None, costs
    accept = np.abs(lengths(x) - target).max(axis=1) <= 0.10
    for p, uv, scale in zip(cameras, obs, scales, strict=True):
        dist = np.linalg.norm(project(p, x) - uv, axis=-1)
        accept &= (dist <= 0.05 * scale).all(axis=1)
    return np.where(accept[:, None, None], x, np.nan), costs


def linked_angles(front, side, train, test, cameras, scales):
    angles = np.full((len(test), 2), np.nan)
    info = {"eligible_frames": 0, "accepted_bilateral_frames": 0, "runs": []}
    if cameras is None:
        return angles, {**info, "reason": "missing_camera"}
    training = triangulate(*cameras, front[train, 6:], side[train, 6:], *scales)
    anatomy_params, details = anatomy(training)
    info.update(details)
    if anatomy_params is None:
        return angles, {**info, "reason": "insufficient_training_segments"}
    leg_scale, target, anchors = anatomy_params
    projections = [np.column_stack((p[:, :3] * leg_scale, p[:, 3])) for p in cameras]
    measured = [front[test, 6:], side[test, 6:]]
    start = triangulate(*cameras, *measured, np.inf, np.inf) / leg_scale
    good = np.flatnonzero(np.isfinite(start).all(axis=(1, 2)))
    info["eligible_frames"] = len(good)
    for run in np.split(good, np.flatnonzero(np.diff(good) != 1) + 1):
        if not len(run):
            continue
        fit, costs = fit_run(
            start[run],
            [uv[run] for uv in measured],
            projections,
            scales,
            target,
            anchors,
        )
        if fit is not None:
            angles[run] = angle(fit[:, :2], fit[:, 2:4], fit[:, 4:])
        info["runs"].append(
            {"frames": [int(test[run[0]]), int(test[run[-1]])], **costs}
        )
    info["accepted_bilateral_frames"] = int(np.isfinite(angles).all(axis=1).sum())
    return angles, {**info, "reason": None}
