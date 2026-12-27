"""Turn the faces of one structure into a closed two-manifold.

Where two voxels of a structure touch only along an edge or at a corner, their
faces share points, and an edge can belong to four triangles. Such a mesh
encloses the right volume but is not a closed manifold. The rule used here is
that voxels touching only along an edge or corner are not joined there: the
shared points are duplicated. No point moves.
"""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def _paired_edges(triangles: np.ndarray, owner: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Pairs of triangle sides that join, and the number of triangles on each pair's edge.

    A side is numbered 3 * triangle + position. On an edge with four triangles,
    the two that bound the same voxel (``owner``) belong together.
    """
    start, end = triangles.ravel(), np.roll(triangles, -1, axis=1).ravel()
    key = np.minimum(start, end) * n + np.maximum(start, end)
    order = np.argsort(key, kind="stable")
    key = key[order]
    first = np.flatnonzero(np.concatenate([[True], key[1:] != key[:-1]]))
    counts = np.diff(np.append(first, len(key)))
    if np.any((counts != 2) & (counts != 4)):
        raise ValueError("the surface is not closed")
    crowded = first[counts == 4]
    if len(crowded):
        rows = crowded[:, None] + np.arange(4)
        group = order[rows]
        by_owner = np.argsort(owner[group // 3], axis=1, kind="stable")
        order[rows] = np.take_along_axis(group, by_owner, axis=1)
    return order.reshape(-1, 2), np.repeat(counts, counts // 2)


def split_to_manifold(
    triangles: np.ndarray, owner: np.ndarray, n_points: int
) -> tuple[np.ndarray, np.ndarray]:
    """Return new triangles and, per new point, the two old points whose midpoint it is.

    For nearly every point both entries are the same old point. They differ only
    where two sheets still share both ends of an edge after splitting; there one
    sheet gets an extra point halfway along the edge.
    """
    pairs, _ = _paired_edges(triangles, owner, n_points)
    after = np.arange(3 * len(triangles)).reshape(-1, 3)
    after = np.roll(after, -1, axis=1).ravel()  # the corner at the far end of a side
    a, b = pairs.T
    rows = np.concatenate([a, after[a]])
    cols = np.concatenate([after[b], b])
    corners = triangles.ravel()
    if not np.array_equal(corners[rows], corners[cols]):
        raise ValueError("neighbouring triangles are not wound the same way")
    n = len(corners)
    graph = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n, n))
    count, component = connected_components(graph, directed=False)
    parent = np.empty(count, dtype=np.int64)
    parent[component] = corners
    return _separate_shared_edges(
        component.astype(np.int64).reshape(-1, 3), owner, np.stack([parent, parent], axis=1)
    )


def _separate_shared_edges(triangles, owner, parents) -> tuple[np.ndarray, np.ndarray]:
    while True:
        pairs, counts = _paired_edges(triangles, owner, len(parents))
        shared = pairs[counts == 4][1::2]  # the first pair on each edge stays as it is
        if not len(shared):
            return triangles, parents
        triangles, owner = triangles.copy(), owner.copy()
        used: set[int] = set()
        new_triangles, new_owner, new_parents = [], [], []
        for sides in shared:
            tri_ids = {int(s) // 3 for s in sides}
            if tri_ids & used:
                continue  # its triangle changed in this pass; handled in the next one
            used |= tri_ids
            first = int(sides[0])
            u = triangles[first // 3, first % 3]
            v = triangles[first // 3, (first + 1) % 3]
            middle = len(parents) + len(new_parents)
            new_parents.append((parents[u, 0], parents[v, 0]))
            for side in map(int, sides):
                t, s = divmod(side, 3)
                half = triangles[t].copy()
                half[s] = middle
                new_triangles.append(half)
                new_owner.append(owner[t])
                triangles[t, (s + 1) % 3] = middle
        triangles = np.concatenate([triangles, np.array(new_triangles)])
        owner = np.concatenate([owner, np.array(new_owner)])
        parents = np.concatenate([parents, np.array(new_parents)])
