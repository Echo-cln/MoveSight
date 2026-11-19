"""Refine an essential matrix on its original normalized, non-knee training inliers."""

import numpy as np


def skew(t):
    x, y, z = t
    return np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])


def refined_essential(initial, first, second, tolerance):
    import cv2
    from scipy.optimize import least_squares

    a, b = (
        np.column_stack((points, np.ones(len(points)))) for points in (first, second)
    )
    linear, _ = cv2.findFundamentalMat(first, second, cv2.FM_8POINT)
    starts = [initial]
    if linear is not None and linear.shape == (3, 3) and np.isfinite(linear).all():
        u, singular, vh = np.linalg.svd(linear)
        if singular[1] > 1e-12 * singular[0]:
            starts.append(u @ np.diag((1.0, 1.0, 0.0)) @ vh)

    def matrix(x):
        r = cv2.Rodrigues(x[:3])[0]
        azimuth, elevation = x[3:]
        horizontal = np.cos(elevation)
        t = [
            np.cos(azimuth) * horizontal,
            np.sin(azimuth) * horizontal,
            np.sin(elevation),
        ]
        return skew(t) @ r

    def residual(e):
        rb, la = a @ e.T, b @ e
        denominator = np.sqrt(np.sum(rb[:, :2] ** 2 + la[:, :2] ** 2, axis=1))
        return np.sum(b * rb, axis=1) / np.maximum(denominator, 1e-12)

    def pose(e):
        count, rot, t, _, _ = cv2.recoverPose(
            e, first, second, np.eye(3), distanceThresh=1e9
        )
        t = t.ravel()
        return count, np.r_[
            cv2.Rodrigues(rot)[0].ravel(),
            np.arctan2(t[1], t[0]),
            np.arcsin(np.clip(t[2], -1, 1)),
        ]

    best, best_cost = None, float("inf")
    for start in starts:
        _, x = pose(start)
        fit = least_squares(
            lambda args: residual(matrix(args)),
            x,
            loss="soft_l1",
            f_scale=tolerance,
            max_nfev=60,
        )
        for candidate in (start, matrix(fit.x)):
            err = residual(candidate) / tolerance
            # Stable form of sqrt(1 + err^2) - 1, including exact pinhole correspondences.
            cost = np.sum(err**2 / (np.hypot(1.0, err) + 1.0))
            if cost < best_cost and 4 * pose(candidate)[0] >= 3 * len(a):
                best, best_cost = candidate, cost
    return best
