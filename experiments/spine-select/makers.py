"""Every way of making a candidate surface. Each takes a ``Subject`` (whole or half) and gives meshes by name.

No maker sees the truth, and none sees a series that judges (T1, real T2, axial). ``coronal`` marks those that
use the coronal series.

``shift`` and ``neighbour`` are traps: worse on purpose, one by a push, one by following a real edge that
belongs to something else.
"""

from __future__ import annotations

import _paths  # noqa: F401
import bone_fit
import fairing
import fit as disc_fit
import fit9
import numpy as np
import reference as shape_fit
from modeler.reference import read as read_shape
from scipy import ndimage
from subject import MODEL_MM, Subject, group, refined, table
from surface import adjacency

from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes, mesh_stats
from trasluz.modeler.evidence import Evidence

TRAPS = ("shift", "neighbour")
CORONAL = ("fused", "v7-contour", "v7-residual", "v5")
SHIFT_MM = 1.0
FAIR = {"pairs": 10, "rate": 0.5, "back": -0.53}  # Taubin 1995


def plain(s: Subject):
    """(b) The model's outlines as they are, gaps filled by the slices alone."""
    labels, outline = _unmoved(s)
    return s.build(labels, outline, own_map=False)


def _unmoved(s: Subject):
    return refined(s.image, s.drawn, set(s.names))


def edges(s: Subject):
    """Outlines moved to the edge with nothing taken back, discs and canal too."""
    labels, outline = refined(s.image, s.drawn, (), balance=0.0)
    return s.build(labels, outline)


def fused(s: Subject):
    """What a run makes when the coronal series is in the study."""
    view = s.coronal_view()
    return {} if view is None else s.build(others=[view])


def own_map(s: Subject):
    """The spine model's 1 mm map drawn as it is."""
    if s.fine is None:
        return {}
    show = table(int(v) for v in np.unique(s.fine.data) if v)
    made = build_meshes(s.fine, show, DisplayParameters()).meshes
    return {k: made[f"s{v}"].display for k, v in s.wanted.items() if f"s{v}" in made}


def _views(s: Subject):
    """(source, cross) as v7 reads them. v7 takes a 1 mm map; here the labels are on the slices already."""

    def view(image, pose, labels):
        found = {s.names[i]: (i, b) for i, b in enumerate(ndimage.find_objects(labels.data.astype(int)), 1)
                 if b is not None and i in s.names}  # fmt: skip
        return bone_fit.View(image, pose, labels.data, found)

    out = [view(s.image, np.eye(4), s.drawn)]
    if s.cross is not None:
        out.append(view(s.cross[0], s.cross[4], s.cross[1]))
    return out


def v7(tag: str):
    def make(s: Subject):
        """(c) spine-lab v7 ``bone_fit`` (observe, solve) with v9's taper near neighbours in place of v7's."""
        bone_fit.MODEL_MM = 1.0 if s.start == "spine" else MODEL_MM
        views, ref, out = _views(s), s.reference, {}
        for key, mesh in ref.items():
            if group(key) != "vertebrae":
                continue
            normals = mesh.point_normals()
            traces = [bone_fit.observe(v, key, mesh, normals) for v in views]
            traces += [None] * (2 - len(traces))
            if not any(t is not None for t in traces):
                continue
            room = fit9.taper(fit9.clearance(key, ref))
            out[key], said = bone_fit.solve(mesh, normals, traces, room, tag)
            s.log.setdefault("v7", {})[key] = {k: said[k] for k in ("eligible", "moved", "max_mm")}
        return out

    return make


def v5(s: Subject):
    """(d) spine-lab v5: discs moved to a projected finite-slice edge, sagittal and coronal reconciled."""
    discs = {k: m for k, m in s.reference.items() if group(k) == "discs"}
    if s.cross is None or not discs:
        return {}
    views = [("source", s.image, np.eye(4)), ("cross", s.cross[0], s.cross[4])]
    slabs = {"source": {"thickness_mm": 4.0}, "cross": {"thickness_mm": 4.0}}
    rows, labels, source, _ = disc_fit.gather(discs, views, slabs)
    chosen = disc_fit.alternatives(rows, labels, source)[0]["consensus"]
    new, _ = disc_fit.deform(discs, chosen[chosen[:, 7] > 0], disc_fit.RECIPE, mode="strict")
    return new


def shape_maker(path):
    shape = read_shape(path)

    def make(s: Subject):
        """(e) The mean lumbar vertebra of other people, fitted to the slices (studio ``fit_reference``)."""
        out = {}
        for key, label in s.wanted.items():
            if not key.startswith("vertebrae_L"):
                continue
            # A half is taken with its own scan ends, so it needs no special treatment.
            e = Evidence.of(s.labels, label, 2)
            mesh, why = shape_fit.made(shape_fit.piece_of(e, shape=shape), "fit_reference")
            if mesh is None:
                s.log.setdefault("shape refused", {})[key] = why
            else:
                out[key] = mesh
        return out

    return make


def fair(s: Subject):
    """(f) Taubin smoothing of the reference. No image is read."""
    out = {}
    for key, mesh in s.reference.items():
        g, x = adjacency(mesh), mesh.points.copy()
        for _ in range(FAIR["pairs"]):
            for rate in (FAIR["rate"], FAIR["back"]):
                x = x + rate * (g @ x - x)
        out[key] = TriangleMesh(x, mesh.triangles)
    return out


def shift(s: Subject):
    """(g) Trap: the reference pushed 1 mm in a random direction."""
    out = {}
    for key, mesh in s.reference.items():
        way = np.random.default_rng([int(s.case), s.wanted[key]]).normal(size=3)
        out[key] = TriangleMesh(mesh.points + SHIFT_MM * way / np.linalg.norm(way), mesh.triangles)
    return out


REACH = (0.75, 4.0)  #: where the trap looks for the edge of something else, mm outside


def neighbour(s: Subject):
    """(g) Trap: the reference grown to the nearest stronger edge outside it, whatever that edge is.

    Along each normal the slope of the home image is read from 0.75 to 4 mm outside. The first local maximum
    that is steeper than anything within 0.5 mm of the reference is taken; the movement is then evened out
    over the surface, and places without such an edge follow their neighbours.
    """
    soft = ndimage.gaussian_filter(s.image.data, [0.6 / p for p in s.image.spacing[:2]] + [0])
    at = np.arange(-0.5, REACH[1] + 0.26, 0.25)
    out = {}
    for key, mesh in s.reference.items():
        normals = mesh.point_normals()
        value = np.stack(
            [ndimage.map_coordinates(soft, s.image.patient_to_index(mesh.points + t * normals).T, order=1,
                                     mode="nearest") for t in at], 1)  # fmt: skip
        slope, mid = np.abs(np.diff(value, axis=1)), (at[1:] + at[:-1]) / 2
        here = slope[:, mid <= 0.5].max(1)
        inner = slope[:, 1:-1]
        peak = (inner >= slope[:, :-2]) & (inner >= slope[:, 2:]) & (inner > here[:, None])
        peak &= (mid[1:-1] >= REACH[0])[None]
        found = peak.any(1)
        far = np.where(found, mid[1:-1][peak.argmax(1)], 0.0)
        g, weight = adjacency(mesh), found.astype(float)
        for _ in range(12):
            far, weight = 0.5 * (far + g @ far), 0.5 * (weight + g @ weight)
        out[key] = TriangleMesh(mesh.points + normals * (far / np.maximum(weight, 0.2))[:, None], mesh.triangles)
    return out


def makers(shape_file) -> dict:
    return {
        "plain": plain,
        "v7-contour": v7("contour"),
        "v7-residual": v7("residual"),
        "v5": v5,
        "shape": shape_maker(shape_file),
        "fair": fair,
        "edges": edges,
        "fused": fused,
        "map": own_map,
        "shift": shift,
        "neighbour": neighbour,
    }


#: Not measurable with hidden slices: the model's map saw them all.
NOT_HIDDEN = ("map",)


def roughness_pct(mesh: TriangleMesh, reference: TriangleMesh) -> float:
    """As v9 ``constrain`` reports it, for the 4 % rule of v10."""
    return float(100 * (fairing.normal_roughness(mesh) / max(fairing.normal_roughness(reference), 1e-12) - 1))


def closed(mesh: TriangleMesh) -> bool:
    stats = mesh_stats(mesh)
    return bool(stats.watertight and stats.signed_volume_mm3 > 0)
