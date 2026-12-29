"""Compare visible openings of two independently checked, closed triangle meshes.

Each view uses a common orthographic grid. An opening is an enclosed patch of
background, so the result depends on the view and resolution. This check says
nothing about hidden surfaces, mesh topology or image support.
"""

import numpy as np
from scipy.ndimage import label
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_bipartite_matching

_AXES = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def _basis(direction):
    axis = np.eye(3)[np.argmin(abs(direction))]
    u = np.cross(direction, axis)
    u /= np.linalg.norm(u)
    return np.column_stack((u, np.cross(direction, u)))


def _intercept(p, q, y):
    t = (y - p[:, 1]) / (q[:, 1] - p[:, 1])
    return np.ceil((p[:, 0] + t * (q[:, 0] - p[:, 0])).round(9)).astype(int)


def _raster(points, triangles, size):
    """Accumulate scanline intervals. Positive coverage gives the triangle union."""
    delta = np.zeros((size, size), dtype=np.int64)
    # Bound temporary storage even for triangles that span the whole frame.
    for start in range(0, len(triangles), 2048):
        tri = triangles[start : start + 2048]
        order = points[tri, 1].argsort(axis=1)
        a, b, c = points[np.take_along_axis(tri, order, axis=1)].transpose(1, 0, 2)
        # Pixel centres at integer coordinates. Half-open spans skip edge-on faces
        # and use the same rule on shared edges, independent of face winding.
        lo = np.ceil(a[:, 1]).astype(int)
        count = np.ceil(c[:, 1]).astype(int) - lo
        face = np.repeat(np.arange(len(tri)), count)
        y = np.arange(len(face)) + (lo + count - count.cumsum())[face]

        a, b, c = a[face], b[face], c[face]
        lower = (y < b[:, 1])[:, None]
        x = _intercept(a, c, y)
        z = _intercept(np.where(lower, a, b), np.where(lower, b, c), y)
        np.add.at(delta, (y, np.minimum(x, z)), 1)
        np.add.at(delta, (y, np.maximum(x, z)), -1)
    mask = delta.cumsum(axis=1) > 0
    if not mask.any():
        raise ValueError("Mesh has no visible area at this resolution")
    return mask


def _project(before, after, direction, size):
    basis = _basis(direction)
    p, q = before.points @ basis, after.points @ basis
    low = np.minimum(p.min(axis=0), q.min(axis=0))
    high = np.maximum(p.max(axis=0), q.max(axis=0))
    span = (high - low).max()
    if not np.isfinite(span) or span <= 0:
        raise ValueError("Invalid projected extent")

    def render(points, faces):
        # Leave a background border around both silhouettes.
        grid = (points - (low + high) / 2) * ((size - 4) / span) + (size - 1) / 2
        return _raster(grid.round(9), faces, size)

    return render(p, before.triangles), render(q, after.triangles)


def _holes(mask, minimum):
    # A diagonal path to the padded border counts as open to the exterior.
    regions, _ = label(~mask, structure=np.ones((3, 3), bool))
    area = np.bincount(regions.ravel())
    keep = area >= minimum
    keep[[0, regions[0, 0]]] = False
    ids = np.where(keep, keep.cumsum(), 0)
    return ids[regions], area[keep]


def _match(old, new, minimum):
    a, area_a = _holes(old, minimum)
    b, area_b = _holes(new, minimum)
    n, m = len(area_a), len(area_b)
    both = (a != 0) & (b != 0)
    matched = 0
    if both.any():
        pairs, overlap = np.unique((a[both] - 1) * m + b[both] - 1, return_counts=True)
        i, j = np.divmod(pairs, m)
        # Require at least half of each opening, including for nested openings.
        keep = 2 * overlap >= np.maximum(area_a[i], area_b[j])
        graph = csr_matrix((np.ones(keep.sum(), bool), (i[keep], j[keep])), shape=(n, m))
        matched = int((maximum_bipartite_matching(graph) >= 0).sum())
    return {
        "before": n,
        "after": m,
        "matched": matched,
        "lost": n - matched,
        "added": m - matched,
        "changed_px": int(np.count_nonzero(old != new)),
    }


def compare(before, after, directions=_AXES, size=512):
    """Flag any unmatched opening of at least 16 pixels at 512², scaled by area.

    Inputs expose .points and .triangles in the same coordinate frame. Counts
    sum over views. A single opening can be visible in more than one view.
    """
    if not isinstance(size, (int, np.integer)) or size < 8:
        raise ValueError("Expected an integer grid size of at least 8")
    size = int(size)
    vectors = np.asarray(directions, dtype=float)
    if vectors.ndim != 2 or vectors.shape[1] != 3 or not len(vectors):
        raise ValueError("Expected one or more viewing directions")
    lengths = np.linalg.norm(vectors, axis=1)
    if not np.all(np.isfinite(lengths) & (lengths > 0)):
        raise ValueError("Expected finite nonzero viewing directions")
    for mesh in (before, after):
        p, t = mesh.points, mesh.triangles
        if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all():
            raise ValueError("Expected finite 3D points")
        if t.ndim != 2 or t.shape[1] != 3 or not len(t) or t.dtype.kind not in "iu":
            raise ValueError("Expected nonempty triangles")
        if t.min() < 0 or t.max() >= len(p):
            raise ValueError("Triangle index out of bounds")
        if np.unique(t).size != len(p):
            raise ValueError("Unused vertices could distort the projection scale")

    minimum = int(np.ceil(16 * (size / 512) ** 2))
    views = []
    for direction in vectors / lengths[:, None]:
        old, new = _project(before, after, direction, size)
        result = _match(old, new, minimum)
        views.append({"direction": direction.tolist(), **result})
    lost = sum(view["lost"] for view in views)
    added = sum(view["added"] for view in views)
    return {
        "passed": lost == added == 0,
        "size": size,
        "min_area_px": minimum,
        "lost": lost,
        "added": added,
        "views": views,
    }
