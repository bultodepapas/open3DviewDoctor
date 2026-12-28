"""Compare frozen meshes with a registered image, without changing any geometry.

Edge agreement measures image contrast. It cannot establish anatomical accuracy.
Only a series withheld from fitting offers a separate check.
"""

from __future__ import annotations

import numpy as np

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.verify.image_edges import blur, edge_agreement

# Cap sampling cost on large surfaces and avoid counting tiny fragments thousands
# of times. Only a fraction of the samples pass the thick-slice and tilt filters.
MAX_SAMPLES = 16_384
SAMPLES_PER_MM2 = 6


def _sample(mesh: TriangleMesh, seed: int) -> tuple[np.ndarray, np.ndarray]:
    areas = np.linalg.norm(mesh.area_vectors(), axis=1)
    cumulative = np.cumsum(areas)
    if not len(cumulative) or cumulative[-1] <= 0:
        return np.empty((0, 3)), np.empty((0, 3))

    # One independent draw per equal-area stratum, then uniform barycentric
    # coordinates in that triangle. This avoids over-weighting detailed regions.
    rng = np.random.default_rng(seed)
    total = cumulative[-1]
    n = min(MAX_SAMPLES, int(np.ceil(total * SAMPLES_PER_MM2)))
    draws = (np.arange(n) + rng.random(n)) * (total / n)
    faces = mesh.triangles[np.searchsorted(cumulative, draws, side="right")]
    u, v = rng.random((2, n))
    s = np.sqrt(u)
    weights = np.column_stack((1 - s, s * (1 - v), s * v))
    points = np.einsum("ij,ijk->ik", weights, mesh.points[faces])
    normals = np.einsum("ij,ijk->ik", weights, mesh.point_normals()[faces])
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 1e-12
    return points[valid], normals[valid] / lengths[valid, None]


def evaluate(
    meshes: dict[str, TriangleMesh], volume: Volume, matrix: np.ndarray, seed: int = 321
) -> dict[str, dict | None]:
    """Apply the rigid transform from mesh LPS mm into the second series' LPS mm.

    A missing result means too few eligible samples or no detectable edge.
    The point count describes numerical sampling, not independent observations.
    """
    matrix = np.asarray(matrix, dtype=float)
    if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
        raise ValueError("Expected a finite 4x4 registration matrix")
    rotation = matrix[:3, :3]
    if (
        not np.allclose(matrix[3], (0, 0, 0, 1))
        or not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-6)
        or np.linalg.det(rotation) < 0
    ):
        raise ValueError("Expected a rigid registration without reflection")
    image = blur(volume)
    results = {}
    for key, mesh in meshes.items():
        points, normals = _sample(mesh, seed)
        score = edge_agreement(
            image, points @ rotation.T + matrix[:3, 3], normals @ rotation.T, blurred=True
        )
        if score is None or not np.isfinite(score.offset_mm):
            results[key] = None
            continue
        results[key] = {
            "points": int(score.points),
            "on_edge": float(score.on_edge),
            "displaced": float(score.displaced),
            "offset_mm": float(score.offset_mm),
        }
    return results


def summarize(results: dict[str, dict | None]) -> dict[str, dict]:
    """Average the scores of evaluable pieces, one vote per piece even in 'all'."""
    groups = {
        "all": list(results),
        "vertebrae": [k for k in results if k.startswith("vertebrae_")],
        "discs": [k for k in results if k.startswith("intervertebral_disc_")],
        "sacrum": [k for k in results if k == "sacrum"],
        "spinal": [k for k in results if k.startswith("spinal")],
    }
    summary = {}
    for group, keys in groups.items():
        rows = [results[k] for k in keys if results[k] is not None]
        summary[group] = {
            "total": len(keys),
            "evaluated": len(rows),
            "coverage": len(rows) / len(keys) if keys else None,
            **{
                field: float(np.mean([r[field] for r in rows])) if rows else None
                for field in ("on_edge", "displaced", "offset_mm")
            },
        }
    return summary
