"""Bounded multiview changes to an indexed whole-disc candidate in patient millimetres."""

import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface import adjacency

from trasluz.mesh.distance import signed_distance_to_surface
from trasluz.mesh.surface import TriangleMesh, mesh_stats


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-10)


def smooth(graph, x, steps):
    for _ in range(steps):
        x = 0.54 * x + 0.46 * (graph @ x)
    return x


def ramp(x, a, b):
    y = np.clip((x - a) / (b - a), 0.0, 1.0)
    return y * y * (3 - 2 * y)


def slab(view, positions, thickness):
    q = view.patient_to_index(positions)
    ok = ((q >= 0) & (q <= np.asarray(view.shape) - 1)).all(axis=1)
    offset = np.abs(q[:, 2] - q[:, 2].round()) * view.spacing[2]
    return q, ok & (offset <= thickness / 2 + 1e-7)


def disc_votes(labels, positions, disc_id, thickness):
    q, ok = slab(labels, positions, thickness)
    return ok & (nd.map_coordinates(labels.data, q.T, order=0, cval=0) == disc_id)


def consensus(views, p):
    """Count original acquisitions only. Multiple input variants must not count as more views."""
    return sum(disc_votes(v, p, idx, thick).astype(int) for v, idx, thick in views)


def profile(view, thick, p, n):
    """Search for a corroborating outward dark-to-light edge, never a threshold on greyscale."""
    q, ok = slab(view, p, thick)
    local = n @ view.direction
    ok &= np.abs(local[:, 2]) < 0.69
    local[:, 2] = 0
    idx = np.flatnonzero(ok)
    distance = np.zeros(len(p))
    if not len(idx):
        return distance
    step = unit(local[idx]) / view.spacing
    q = q[idx]
    q[:, 2] = np.rint(q[:, 2])
    t = np.arange(-0.9, 3.01, 0.15)
    samples = q[:, None, :] + step[:, None, :] * t[None, :, None]
    raw = nd.map_coordinates(view.data, samples.transpose(2, 0, 1), order=1, mode="nearest")
    grad = nd.gaussian_filter1d(raw.astype(float), 2, axis=1, order=1) / 0.15
    norm = max(1e-5, np.percentile(view.data[::4, ::4, :], 98))
    score = grad / norm * np.exp(-0.5 * (t / 2.2) ** 2)
    score[:, (t < -0.35) | (t > 2.5)] = -1
    peak = score.argmax(axis=1)
    valid = (score.max(1) > 0.066) & (t[peak] > 0.30) & (t[peak] < 2.4)
    distance[idx] = np.where(valid, t[peak], 0)
    return distance


def rim_votes(profiles):
    """At least two neighbouring edge locations in separate acquisitions."""
    values = np.array(profiles)
    counts = (
        (np.abs(values[:, None] - values[None, :]) <= 0.6)
        & (values[:, None] > 0)
        & (values[None, :] > 0)
    ).sum(1)
    pick = values[counts.argmax(0), np.arange(values.shape[1])]
    use = (np.abs(values - pick) < 0.601) & (values > 0) & (counts.max(0) >= 2)
    return (use * values).sum(0) / np.maximum(use.sum(0), 1)


def wall(mesh, centre, frame, sign, uv, pitch=0.16):
    """Project the nearest facing bone triangles onto a local disc plane."""
    pos = (mesh.points - centre) @ frame
    pos[:, :2] /= pitch
    box = np.ceil(np.max(np.abs(uv), axis=0) / pitch).astype(int) + 6
    xy = pos.copy()
    xy[:, :2] += box
    tri = xy[mesh.triangles]
    lo = np.maximum(0, np.ceil(tri[:, :, :2].min(1)).astype(int))
    hi = np.minimum(2 * box, np.floor(tri[:, :, :2].max(1)).astype(int))
    sizes = (hi - lo + 1).clip(min=0)
    counts = sizes.prod(1)
    ids = np.repeat(np.arange(len(tri)), counts)
    j = np.arange(len(ids)) - (np.cumsum(counts) - counts)[ids]
    x = lo[ids, 0] + j // sizes[ids, 1]
    y = lo[ids, 1] + j % sizes[ids, 1]
    a, b, c = tri[ids].transpose(1, 0, 2)
    b = b - a
    c = c - a
    det = b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = ((x - a[:, 0]) * c[:, 1] - (y - a[:, 1]) * c[:, 0]) / det
        v = ((y - a[:, 1]) * b[:, 0] - (x - a[:, 0]) * b[:, 1]) / det
    accept = (u >= 0) & (v >= 0) & (u + v <= 1) & (np.abs(det) > 1e-9)
    lattice = np.full(2 * box + 1, np.inf)
    val = sign * (a[:, 2] + u * b[:, 2] + v * c[:, 2])
    np.minimum.at(lattice, (x[accept], y[accept]), val[accept])
    loc = np.rint(uv / pitch + box).astype(int)
    return lattice[tuple(loc.T)]


def proposals(mesh, neighbours, masks, views):
    """Return plate and rim proposals separately for a second-pass audit."""
    p = mesh.points
    centre = p.mean(0)
    z = np.linalg.eigh(np.cov(p.T))[1][:, 0]
    if z[2] < 0:
        z = -z
    y = unit(np.cross(z, [1.0, 0.0, 0.0]))
    frame = np.column_stack([np.cross(y, z), y, z])
    local = (p - centre) @ frame
    graph = adjacency(mesh)
    normals = unit(smooth(graph, mesh.point_normals(), 3))
    dot = normals @ z
    lift = np.zeros(len(p))
    log = {}
    for direction, bone in zip((1, -1), neighbours, strict=True):
        gap = wall(bone, centre, frame, direction, local[:, :2]) - direction * local[:, 2]
        eligible = (gap > 0.22) & (gap < 3.2) & (direction * dot > 0.30)
        width = np.where(eligible, gap, 0)
        # Probe several locations along the junction. Observe original labelled stacks only.
        votes = np.stack(
            [consensus(masks, p + direction * z * (f * width[:, None])) for f in (0.18, 0.45, 0.72)]
        )
        reliable = eligible & (votes[0] >= 2) & (votes[1] >= 2)
        fraction = np.where(votes[2] >= 2, 0.93, 0.68)
        step = np.minimum(2.35, np.maximum(0, width - 0.12)) * fraction
        raw = direction * step * ramp(direction * dot, 0.3, 0.8) * reliable
        lift += raw
        log[str(direction)] = [int(eligible.sum()), int(reliable.sum())]
    # Smooth the displacement, never the whole original mesh. Taper the edge of the vote.
    axial = smooth(graph, lift, 6)
    axial = np.sign(lift) * np.minimum(np.abs(lift), np.abs(axial))
    radial = unit(normals - dot[:, None] * z)
    peaks = [profile(v, t, p, radial) for v, t in views]
    edge = rim_votes(peaks)
    same = consensus(masks, p + 0.35 * radial)
    # Low signal alone is insufficient evidence. Prevent a distant strong edge from taking over.
    yes = (edge > 0) & (same >= 1) & (np.abs(dot) < 0.75)
    reach = np.minimum(edge * 0.72, 1.25) * yes * (1 - ramp(abs(dot), 0.27, 0.75))
    along = smooth(graph, reach, 4)
    rim = radial * np.minimum(along, reach)[:, None]
    log["rim"] = [int((abs(dot) < 0.75).sum()), int(yes.sum())]
    return axial[:, None] * z, rim, log


def guarded(mesh, motion, barriers):
    """Limit outward motion near protected anatomy. Locally attenuate flipped elements."""
    p, t = mesh.points, mesh.triangles
    graph = adjacency(mesh)
    # Distance to a closed neighbouring surface lower-bounds distance to any point on it.
    bound = np.full(len(p), np.inf)
    for other in barriers:
        if np.any(other.points.min(0) > p.max(0) + 3) or np.any(other.points.max(0) < p.min(0) - 3):
            continue
        bound = np.minimum(bound, signed_distance_to_surface(p, other))
    gain = np.clip((bound - 0.105) / np.maximum(np.linalg.norm(motion, axis=1), 1e-9), 0, 1)
    gain = np.minimum(gain, smooth(graph, gain, 2))
    original = mesh.area_vectors()
    area = (original**2).sum(1)
    for _ in range(28):
        m = TriangleMesh(p + gain[:, None] * motion, t)
        v = m.area_vectors()
        bad = ((v * original).sum(1) < 0.24 * area) | ((v**2).sum(1) > 7.0 * area)
        if not bad.any():
            break
        reduction = np.ones(len(p))
        reduction[t[bad].ravel()] = 0.60
        gain *= np.minimum(reduction, smooth(graph, reduction, 3))
    if bad.any() or not mesh_stats(m).watertight:
        raise ValueError("Invalid deformation")
    return m


def arc_support(image, thick, p, n, steps):
    """Test the shifted tangent plane on the closest acquired slab, without synthesising slices."""
    q, ok = slab(image, p, thick)
    normal = n @ image.direction
    slant = normal[:, 2].copy()
    normal[:, 2] = 0
    proj = np.linalg.norm(normal, axis=1)
    good = ok & (proj > 0.72)
    w = np.zeros((len(p), len(steps)))
    if not good.any():
        return w, np.zeros(len(p))
    # Local plane intersection corrects obliquity. Give peripheral slices less weight.
    delta = np.rint(q[:, 2]) - q[:, 2]
    q[:, 2] = np.rint(q[:, 2])
    loss = np.exp(-0.5 * (delta / 0.30) ** 2) * proj**2 * good
    offsets = (
        np.asarray(steps)[None, :] - (delta * image.spacing[2] * slant)[:, None]
    ) / np.maximum(0.01, proj[:, None])
    a = q[good, None, None, :]
    vec = (unit(normal[good]) / image.spacing)[:, None, None, :]
    samples = (
        a + (offsets[good, :, None, None] + np.linspace(-0.8, 0.8, 9)[None, None, :, None]) * vec
    )
    signal = nd.map_coordinates(image.data, samples.transpose(3, 0, 1, 2), order=1, mode="nearest")
    scale = max(1e-7, np.percentile(image.data[::5, ::5, :], 98))
    diff = (signal[:, :, 5:].mean(2) - signal[:, :, :4].mean(2)) / scale
    # Weight outer dark-to-light edges more than inward contrast changes.
    w[good] = np.tanh(np.abs(diff) / 0.15) * np.where(diff > 0, 1.0, 0.67)
    return w, loss


def second_pass(mesh, fields, views, masks):
    """Compare isolated rim evidence against a smooth contact envelope and an edge-limited fit."""
    p = mesh.points
    g = adjacency(mesh)
    z = np.linalg.eigh(np.cov(p.T))[1][:, 0]
    if z[2] < 0:
        z = -z
    n = unit(smooth(g, mesh.point_normals(), 4))
    dot = n @ z
    axis, rim = fields
    # Spatial support is assessed over a patch so isolated mask decisions do not create spikes.
    h = smooth(g, axis @ z, 9)
    coherent = ramp(smooth(g, (np.linalg.norm(axis, axis=1) > 0.03).astype(float), 8), 0.12, 0.55)
    h *= coherent * ramp(abs(dot), 0.07, 0.46)
    edge = np.arange(0, 2.51, 0.25)
    credit = np.zeros((len(p), len(edge)))
    mass = np.zeros(len(p))
    counts = np.zeros_like(credit)
    for view, thick in views:
        values, confidence = arc_support(view, thick, p, n, edge)
        mass += confidence
        credit += confidence[:, None] * values
        counts += (values - values[:, :1] > 0.09) & (confidence[:, None] > 0.16)
    scaled = smooth(g, credit, 5) / (0.22 + smooth(g, mass, 5)[:, None])
    benefit = scaled - scaled[:, :1]
    # Disc masks and consistent contrast constrain what can be proposed, never grey alone.
    corroborate = smooth(g, counts, 4)
    evidence = benefit - 0.025 * edge[None, :]
    cand = np.minimum(abs(h * dot), 2.35)
    radmask = consensus(masks, p + 0.25 * n)
    side = 1 - ramp(abs(dot), 0.36, 0.76)
    perimeter = (np.linalg.norm(rim, axis=1) > 0.01) | (radmask >= 1)
    # Dark annulus and dark neighbours can blend. Test an additional edge only with agreement.
    allow = (corroborate >= 1.3) & (edge <= 1.5) & (edge >= 0.5) & (benefit > 0.085)
    prefer = np.argmax(np.where(allow, evidence, 0), axis=1)
    reach = edge[prefer] * side * np.where(perimeter, 1.0, 0.55)
    reach = smooth(g, reach, 5) * side * ramp(smooth(g, (reach > 0).astype(float), 5), 0.16, 0.55)
    rad = unit(n - dot[:, None] * z) * reach[:, None]
    # Compare credible full-face motion and no motion. Allow unchanged boundary to win.
    score = benefit[np.arange(len(p)), np.rint(cand / 0.25).astype(int)]
    gain = smooth(g, ramp(score, -0.03, 0.10), 7)
    scale = ramp(gain, 0.24, 0.77)
    face = h[:, None] * z
    return {
        "regular": face + rad * 0.68,
        "local": face * scale[:, None] + rad * 0.65,
        "rim": rad * 0.75,
        "hybrid": face * (0.34 + 0.66 * scale[:, None]) + rad * 0.68,
    }
