"""Audit bounded edits of closed surfaces, independently of their proposals."""

from numbers import Real

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from trasluz.mesh import TriangleMesh, mesh_stats, signed_volume_mm3
from trasluz.mesh.contact import TOLERANCE_MM, self_crossings
from trasluz.mesh.manifold import split_to_manifold


def _topology(mesh, preserve):
    if not mesh_stats(mesh).watertight:
        raise ValueError("Expected a closed surface with consistent winding")
    n, t = len(mesh.points), mesh.triangles
    edges = t.ravel(), np.roll(t, -1, axis=1).ravel()
    graph = coo_matrix((np.ones(t.size, bool), edges), shape=(n, n))
    count, labels = connected_components(graph, directed=False)
    if (count != 1 and not preserve) or not np.bincount(t.ravel(), minlength=n).all():
        raise ValueError("Disconnected surface or unused vertex")
    # Each edge is paired and every vertex is used. A split now means that a
    # vertex has multiple disjoint fans of triangles. Never apply the split.
    _, parents = split_to_manifold(t, np.arange(len(t)), n)
    if len(parents) != n:
        raise ValueError("Pinched vertex")
    return labels


def _orientation(mesh, labels, edited):
    # A small reversed component can hide in a positive total. Only unchanged
    # shells (e.g. cavity walls) may retain a negative orientation.
    if len(edited) == 1:
        volumes = np.array([signed_volume_mm3(mesh)])
    else:
        shell = labels[mesh.triangles[:, 0]]
        groups = np.split(mesh.triangles[shell.argsort()], np.cumsum(np.bincount(shell))[:-1])
        volumes = np.empty(len(groups))
        for i, group in enumerate(groups):
            ids, faces = np.unique(group, return_inverse=True)
            volumes[i] = signed_volume_mm3(TriangleMesh(mesh.points[ids], faces.reshape(-1, 3)))
    if not np.isfinite(volumes).all() or np.any(volumes == 0):
        raise ValueError("Invalid shell volume")
    if volumes.sum() <= 0 or np.any(volumes[edited] < 0):
        raise ValueError("Expected an outward surface")


def _geometry(mesh, changed_faces, preserve):
    area = mesh.area_vectors()
    sizes = np.linalg.norm(area, axis=1)
    if not np.isfinite(sizes).all() or np.any(sizes <= 1e-12):
        raise ValueError("Degenerate triangle")
    _, index, counts = np.unique(mesh.points, axis=0, return_inverse=True, return_counts=True)
    shared = counts[index.ravel()] > 1
    if shared.any() and (not preserve or shared[mesh.triangles[changed_faces]].any()):
        raise ValueError("Coincident vertices or changed incident triangles")
    # The project tolerance catches near-flat folds. The tighter check also
    # catches crossings shorter than that tolerance.
    if len(self_crossings(mesh, tolerance_mm=TOLERANCE_MM)):
        raise ValueError("Self-crossing or fold")
    pairs = self_crossings(mesh, tolerance_mm=1e-6)
    if len(pairs) and (not preserve or changed_faces[pairs].any()):
        raise ValueError("Self-crossing at fine tolerance on a blocked or new pair")
    return area, int(shared.sum()), set(map(tuple, pairs))


def check_edit(
    before: TriangleMesh, after: TriangleMesh, permitted: np.ndarray, bound: float
) -> dict:
    """Check both endpoints with identical indexing and a per-vertex motion cap in mm."""
    return _audit(before, after, permitted, bound, preserve=False)


def check_preserved_edit(
    before: TriangleMesh, after: TriangleMesh, permitted: np.ndarray, bound: float
) -> dict:
    """Allow split shells, freezing faces at coincident vertices and fine-only crossing pairs.

    Both meshes must still pass the project crossing check. Neither exception permits
    changes to any corner of a protected triangle, even inside the supplied mask.
    """
    return _audit(before, after, permitted, bound, preserve=True)


def _audit(before, after, permitted, bound, preserve):
    if not all(isinstance(m, TriangleMesh) and m.triangles.size for m in (before, after)):
        raise ValueError("Expected two nonempty triangle meshes")
    # TriangleMesh is frozen, but its arrays are mutable. Revalidate their contents.
    before = TriangleMesh(before.points, before.triangles)
    after = TriangleMesh(after.points, after.triangles)
    n = len(before.points)
    if len(after.points) != n or not np.array_equal(before.triangles, after.triangles):
        raise ValueError("Changed indexing")
    if type(permitted) is not np.ndarray or permitted.dtype != bool or permitted.shape != (n,):
        raise ValueError("Expected a boolean mask over vertices")
    if isinstance(bound, bool) or not isinstance(bound, Real) or bound < 0:
        raise ValueError("Expected a nonnegative numeric bound")
    try:
        bound = float(bound)
        if not np.isfinite(bound):
            raise ValueError("Expected a finite bound")
        with np.errstate(over="raise", invalid="raise"):
            distance = np.hypot.reduce(after.points - before.points, axis=1)
            if distance[~permitted].any() or np.any(distance > bound):
                raise ValueError("Movement outside the mask or beyond the bound")
            # Both meshes share topology. For a no-op the geometry is also identical.
            labels = _topology(before, preserve)
            moved = distance > 0
            edited = np.bincount(labels[moved], minlength=labels.max() + 1) > 0
            changed_faces = moved[before.triangles].any(axis=1)
            _orientation(before, labels, edited)
            original, shared, pairs = _geometry(before, changed_faces, preserve)
            if distance.any():
                _orientation(after, labels, edited)
                candidate, _, remaining = _geometry(after, changed_faces, preserve)
                if remaining != pairs:
                    raise ValueError("Changed fine crossing pairs")
                if np.any(np.einsum("ij,ij->i", original, candidate) <= 0):
                    raise ValueError("Flipped face")
    except (OverflowError, FloatingPointError) as exc:
        raise ValueError("Numeric range exceeded") from exc
    report = {
        "changed_vertices": int(np.count_nonzero(distance)),
        "permitted_vertices": int(permitted.sum()),
        "max_movement_mm": float(distance.max()),
        "bound_mm": bound,
    }
    if preserve:
        report.update(
            shells=len(edited),
            edited_shells=int(edited.sum()),
            locked_coincident_vertices=shared,
            preserved_fine_pairs=len(pairs),
        )
    return report
