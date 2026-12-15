"""Shared phase-local multivariate DTW with bounded work and original IDs."""
from __future__ import annotations

import math

MAX_PHASE_SAMPLES = 160


def sample_indices(length, maximum=MAX_PHASE_SAMPLES):
    if length <= maximum:
        return list(range(length))
    return sorted({round(i * (length - 1) / (maximum - 1)) for i in range(maximum)})


def dtw_path(user_vectors, reference_vectors, scales):
    """Return (user_index, reference_index) path.

    This function receives only vectors from the same explicit phase. Missing
    dimensions incur no fictitious match; an all-missing pair costs 1. A common
    path is reused across all metrics to retain relationships between limbs.
    """
    n, m = len(user_vectors), len(reference_vectors)
    if not n or not m:
        return []
    cost = [[math.inf] * (m + 1) for _ in range(n + 1)]
    parent = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            distances = [min(2.0, abs(u - r) / scale) for u, r, scale in zip(user_vectors[i - 1], reference_vectors[j - 1], scales) if u is not None and r is not None]
            local = sum(distances) / len(distances) if distances else 1.0
            # Prefer diagonal on equal cost; penalties discourage unnecessary
            # horizontal/vertical stretching without pretending to infer pace.
            options = [(cost[i - 1][j - 1], i - 1, j - 1),
                       (cost[i - 1][j] + 0.02, i - 1, j),
                       (cost[i][j - 1] + 0.02, i, j - 1)]
            best, pi, pj = min(options, key=lambda x: x[0])
            cost[i][j], parent[i][j] = local + best, (pi, pj)
    path = []
    i, j = n, m
    while i and j:
        path.append((i - 1, j - 1))
        i, j = parent[i][j]
    return list(reversed(path))
