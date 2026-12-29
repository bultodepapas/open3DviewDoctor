"""A shared physical acquisition operator for the ten volume experiments.

Internal arrays use depth, X, Y. The public affine and file interface use X,Y,Z.
Only retained reference measurements enter the operator and the pilot estimate.
"""

from dataclasses import dataclass

import fusion_volume
import numpy as np
import weave
from scipy.sparse import csr_matrix

FACTOR = 3


@dataclass(frozen=True)
class Problem:
    initial: np.ndarray
    pilot: np.ndarray
    spacing: np.ndarray
    sigma: float
    bound: float
    affine: np.ndarray
    observed: np.ndarray
    indices: np.ndarray
    exposure: csr_matrix
    retained: csr_matrix
    blocks: tuple
    coverage: np.ndarray

    def project(self, x):
        """Average the latent estimate over the original slab widths."""
        if x.shape != self.initial.shape or not np.isfinite(x).all():
            raise ValueError("Invalid latent estimate")
        return (self.exposure @ x.reshape(len(x), -1)).reshape((-1, *x.shape[1:]))

    def gradient(self, x):
        """Derivative of squared native loss plus robust cross-stack loss."""
        flat = x.reshape(len(x), -1)
        residual = self.retained @ flat - self.observed.reshape(len(self.observed), -1)
        out = (self.retained.T @ residual).reshape(x.shape)
        for b, y, weight in self.blocks:
            err = b @ flat.ravel() - y
            out += (b.T @ (weight * np.clip(err, -0.105, 0.105))).reshape(x.shape)
        return out


def prepare(reference, others, *, hidden=()):
    """Use Fusion 16's registered rays, same-polarity checks and warm start."""
    image = reference.image
    w, h, d = image.shape
    hide = np.atleast_1d(hidden)
    if (
        min(w, h, d) < 3
        or hide.ndim != 1
        or (
            hide.size
            and (
                hide.dtype.kind not in "iu"
                or hide.min() <= 0
                or hide.max() >= d - 1
                or len(np.unique(hide)) != len(hide)
            )
        )
    ):
        raise ValueError("Expected unique interior planes")
    keep = np.ones(d, bool)
    keep[hide.astype(int)] = False
    ids = np.flatnonzero(keep)
    data = np.ascontiguousarray(image.data[:, :, keep].transpose(2, 0, 1), dtype="f")
    if not np.isfinite(data).all():
        raise ValueError("Invalid retained samples")
    affine = image.affine.copy()
    affine[:3, 2] /= FACTOR
    z = np.arange((d - 1) * FACTOR + 1) / FACTOR
    j = np.clip(np.searchsorted(ids, z), 1, len(ids) - 1)
    t = ((z - ids[j - 1]) / (ids[j] - ids[j - 1])).astype("f")[:, None, None]
    initial = (1 - t) * data[j - 1] + t * data[j]
    op = weave.exposure(d, FACTOR, reference.thickness / image.spacing[2])
    blocks, support = fusion_volume._intersections(image, others, affine, initial, 1.0)
    pitch = np.linalg.norm(affine[:3, :3], axis=0)[[2, 0, 1]]
    r = csr_matrix(op[keep])
    pilot = fusion_volume._solve(initial, data, r, support, blocks, pitch, 12)
    if not np.isfinite(pilot).all():
        raise ValueError("Nonfinite pilot")
    # Each row of every exposure has unit mass. A^T A <= diag(A^T 1).
    bound = float(np.max(r.sum(axis=0).A1[:, None, None] + support)) * 1.00001
    if not 0 < bound < np.inf:
        raise ValueError("Invalid exposure mass")
    indices = FACTOR * ids
    coverage = support > 1.0e-6
    for arr in (initial, pilot, pitch, affine, data, indices, coverage):
        arr.setflags(write=False)
    return Problem(
        initial,
        pilot,
        pitch,
        fusion_volume._noise(data),
        bound,
        affine,
        data,
        indices,
        csr_matrix(op),
        r,
        tuple(blocks),
        coverage,
    )
