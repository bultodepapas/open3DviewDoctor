"""Paired native-plane image transitions for independently tessellated surfaces.

Adapted from GOLD 07. Crossings, never vertices or facets, are the sampling
units. Nearby crossings are correlated and a transition may be unrelated to
the surface. This comparison does not establish completeness or accuracy.
"""

import numpy as np

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, mesh_stats

_COLUMNS = (
    "parent",
    "edited",
    "control_minus",
    "control_plus",
    "parent_control_minus",
    "parent_control_plus",
)
_STEP = 1.6  # mm along an acquired in-plane axis
_EPS = 1e-12


def _expand(lo, hi):
    """Enumerate each integer in each half-open interval, retaining source indices."""
    count = hi - lo
    source = np.repeat(np.arange(len(lo)), count)
    offset = np.arange(len(source)) - (count.cumsum() - count)[source]
    return source, lo[source] + offset


def _sections(mesh, volume):
    """Intersect only triangles spanning integer k. Shared seams belong to one side."""
    if not mesh_stats(mesh).watertight:
        raise ValueError("Expected closed meshes with consistent winding")
    vertices = volume.patient_to_index(mesh.points).round(9)
    z = vertices[:, 2][mesh.triangles]
    lo = np.ceil(z.min(axis=1)).clip(0, volume.shape[2]).astype(int)
    hi = np.ceil(z.max(axis=1)).clip(0, volume.shape[2]).astype(int)
    faces, k = _expand(lo, hi)
    if not len(k):
        return {}

    # Sort within each triangle only after restricting to actual sections.
    order = z[faces].argsort(axis=1)
    corners = np.take_along_axis(mesh.triangles[faces], order, axis=1)
    a, b, c = vertices[corners].transpose(1, 0, 2)

    def at(x, y):
        w = (k - x[:, 2]) / (y[:, 2] - x[:, 2])
        return (x[:, :2] + w[:, None] * (y[:, :2] - x[:, :2])).round(9)

    first = (b[:, 2] > k)[:, None]
    u = at(a, c)
    v = at(np.where(first, a, b), np.where(first, b, c))
    # Preserve the original winding in physical coordinates, including reflected grids.
    a, b, c = mesh.points[mesh.triangles[faces]].transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    unit = normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), _EPS)
    projection = unit @ volume.direction[:, :2]
    planes, sizes = np.unique(k, return_counts=True)
    groups = np.split(k.argsort(), sizes.cumsum()[:-1])
    return {int(p): (u[i], v[i], projection[i]) for p, i in zip(planes, groups, strict=True)}


def _lines(section, axis, width):
    """Sort by line then position, retaining a bounded margin for matching only."""
    if section is None:
        return np.zeros(3 * width, int), np.empty(0), np.empty(0), 0
    u, v, normal = section
    row = 1 - axis
    lo = np.ceil(np.minimum(u[:, row], v[:, row])).astype(int)
    hi = np.ceil(np.maximum(u[:, row], v[:, row])).astype(int)
    total = int((hi - lo).sum())
    # Allow a full image width on either side to identify unchanged contours
    # at cropped edges. Count more distant lines without expanding them.
    i, rows = _expand(lo.clip(-width, 2 * width), hi.clip(-width, 2 * width))
    w = (rows - u[i, row]) / (v[i, row] - u[i, row])
    x = u[i, axis] + w * (v[i, axis] - u[i, axis])
    n = normal[i, axis]
    order = np.lexsort((n, x, rows))
    counts = np.bincount(rows + width, minlength=3 * width)
    return counts, x[order], n[order], total - len(i)


def _pairs(before, after, axis, width, pitch):
    """Pair by rank on lines of equal multiplicity, without looking at signal."""
    old, x, nx, outside_old = _lines(before, axis, width)
    new, y, ny, outside_new = _lines(after, axis, width)
    # A missing or extra interval makes the entire line ambiguous. Charge the
    # larger count and retain out-of-field uncertainty in the denominator.
    same = (old == new) & (old % 2 == 0)
    unmatched = int(np.maximum(old, new)[~same].sum()) + max(outside_old, outside_new)
    i, j = np.repeat(same, old), np.repeat(same, new)
    x, nx, y, ny = x[i], nx[i], y[j], ny[j]
    rows = np.repeat(np.arange(-width, 2 * width), old * same)
    motion = np.abs(x - y) * pitch
    changed = motion >= 1e-6
    inside = (rows >= 0) & (rows < width)
    paired = (
        changed & inside & (motion <= 2.0) & (np.minimum(abs(nx), abs(ny)) >= 0.5) & (nx * ny > 0)
    )
    total = unmatched + int(changed.sum())
    return total, total - int(paired.sum()), (rows[paired], x[paired], y[paired])


def _scores(image, pairs, pitch, scale):
    """Compare a central absolute difference with the stronger adjacent difference."""
    row, old, new = pairs
    step = _STEP / pitch
    # Both control profiles must fit at both positions even when reversing the
    # comparison. No extrapolation, padding or through-plane interpolation.
    margin = 2.5 * step
    keep = (np.minimum(old, new) >= margin) & (np.maximum(old, new) + margin <= len(image) - 1)
    a, b = old[keep], new[keep]
    centres = np.column_stack((a, b, b - step, b + step, a - step, a + step))
    x = centres[:, :, None] + step * np.array([-1.5, -0.5, 0.5, 1.5])
    x = x.clip(0, len(image) - 1)  # Roundoff at a retained endpoint.
    j = row[keep, None, None]
    i = np.floor(x).astype(int)
    f = x - i
    values = (1 - f) * image[i, j] + f * image[np.ceil(x).astype(int), j]
    left, centre, right = np.abs(np.diff(values, axis=2)).transpose(2, 0, 1)
    return np.clip((centre - np.maximum(left, right)) / scale, 0, 1)


def _metrics(values):
    if values is None:
        return dict.fromkeys((*_COLUMNS, "delta"))
    return dict(zip(_COLUMNS, values.tolist(), strict=True), delta=float(values[1] - values[0]))


def _plane(k, before, after, volume):
    changes = unmatched = 0
    pairs = []
    for axis in (0, 1):
        n, lost, pair = _pairs(before, after, axis, volume.shape[1 - axis], volume.spacing[axis])
        changes += n
        unmatched += lost
        pairs.append(pair)
    if not changes:
        return None

    scores = np.empty((0, len(_COLUMNS)))
    reason = "no_pairs"
    if changes > unmatched:
        image = np.asarray(volume.data[:, :, k], float)
        lo, hi = np.percentile(image, [1, 99]) if np.isfinite(image).all() else (0, 0)
        reason = "invalid_signal"
        if hi > lo:
            scores = np.vstack(
                [
                    _scores(data, pairs[axis], volume.spacing[axis], hi - lo)
                    for axis, data in enumerate((image, image.T))
                ]
            )
            reason = "insufficient_samples" if len(scores) < 4 else None
    coverage = len(scores) / changes
    if not reason and coverage < 0.5:
        reason = "insufficient_coverage"
    return dict(
        slice=k + 1,
        status="abstain" if reason else "ok",
        reason=reason,
        changed=changes,
        unmatched=unmatched,
        samples=len(scores),
        coverage=coverage,
        **_metrics(None if reason else scores.mean(axis=0)),
    )


def review_planes(
    parent: TriangleMesh, edited: TriangleMesh, volume: Volume, *, thickness: float | None = None
) -> dict:
    """Compare two closed meshes in the same physical frame on acquired axis-2 planes.

    A changed crossing moves at least 1e-6 mm or is unmatched. Unmatched counts
    include ambiguous lines, off-image lines, grazing or opposing normals and
    motion over 2 mm. Lines farther than a field width outside are conservatively
    unmatched. Coverage counts scored crossings, never surface area.
    Only eligible planes contribute samples to the aggregate. Each has equal
    weight. Controls shift each position along the sampled pixel axis. The
    unprefixed controls are centred on the edit, as in GOLD 07.

    delta_lower and delta_upper test sensitivity to missing support by assigning
    every unscored change the worst or best possible difference, respectively.
    They weight *all* changed planes equally, including abstentions. These are
    bounds on this sampling convention and have no statistical interpretation.
    """
    interval = 1 / np.linalg.norm(np.linalg.inv(volume.affine)[2, :3])
    if thickness is not None and not 0 < thickness <= interval + 1e-4:
        raise ValueError("Expected positive thickness and non-overlapping slabs")
    old, new = _sections(parent, volume), _sections(edited, volume)
    rows = []
    for k in sorted(old.keys() | new.keys()):
        row = _plane(k, old.get(k), new.get(k), volume)
        if row is not None:
            rows.append(row)
    usable = [r for r in rows if r["status"] == "ok"]
    changed = sum(r["changed"] for r in rows)
    samples = sum(r["samples"] for r in usable)
    coverage = samples / max(1, changed)
    means = np.array([[r[key] for key in _COLUMNS] for r in usable])
    reason = None
    if not old and not new:
        reason = "no_native_sections"
    elif not rows:
        reason = "unchanged"
    elif len(usable) < 2:
        reason = "insufficient_planes"
    elif coverage < 0.5:
        reason = "insufficient_coverage"
    elif means.max() <= _EPS:
        reason = "no_local_transition"

    gains = sum(r["delta"] > _EPS for r in usable)
    losses = sum(r["delta"] < -_EPS for r in usable)
    lower = upper = None
    if not reason:
        centre = sum(r["coverage"] * r["delta"] for r in usable) / len(rows)
        unknown = 1 - sum(r["coverage"] for r in usable) / len(rows)
        lower, upper = centre - unknown, centre + unknown
    return dict(
        status="abstain" if reason else "ok",
        reason=reason,
        planes=len(usable),
        gains=gains,
        losses=losses,
        ties=len(usable) - gains - losses,
        abstentions=len(rows) - len(usable),
        changed=changed,
        unmatched=sum(r["unmatched"] for r in rows),
        samples=samples,
        coverage=coverage,
        by_plane=rows,
        delta_lower=lower,
        delta_upper=upper,
        **_metrics(None if reason else means.mean(axis=0)),
    )
