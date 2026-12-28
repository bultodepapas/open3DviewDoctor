"""Local signal intersections. A rendering of contrast without anatomical labels."""

import sys
from pathlib import Path

import numpy as np
from refine04 import (
    DISCS,
    TriangleMesh,
    document,
    load_views,
    local_views,
    mesh_stats,
    put,
    save,
    sealed,
)
from scipy import ndimage as nd
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D

# isort: split
from field import Grid, axes

from trasluz.mesh.contact import self_crossings


def patch(field, threshold, origin, pitch):
    v = vtkImageData()
    v.SetDimensions(field.shape)
    v.GetPointData().SetScalars(numpy_to_vtk(field.astype("f").ravel(order="F"), deep=True))
    mc = vtkFlyingEdges3D()
    mc.SetInputData(v)
    mc.SetValue(0, threshold)
    mc.Update()
    m = mc.GetOutput()
    pts = vtk_to_numpy(m.GetPoints().GetData()).astype(float) * pitch + origin
    f = vtk_to_numpy(m.GetPolys().GetConnectivityArray()).copy().reshape(-1, 3)
    return TriangleMesh(pts, f)


def fields(im):
    a = im.data.astype("f") / max(1.0, float(np.percentile(im.data[::3, ::3], 99)))

    def smooth(s):
        return nd.gaussian_filter(a, (*list(s / np.asarray(im.spacing[:2])), 0))

    centre = smooth(0.5)
    mid = smooth(1.65)
    return centre, np.minimum(smooth(3.2) - centre, 1.55 * (mid - centre))


def query(view, features, p):
    im, t = view
    inv = np.linalg.inv(im.affine)
    q = p @ inv[:3, :3].T + inv[:3, 3]
    h = q[:, 2].copy()
    q[:, 2] = np.rint(h)
    ok = (abs(h - q[:, 2]) * im.spacing[2] <= 0.49 * t) & (q[:, 2] >= 0) & (q[:, 2] < im.shape[2])
    a, b = [nd.map_coordinates(im0, q.T, order=1, output=float) for im0 in features]
    return a, b, ok, q[:, 2].astype(int) + 1


def components(x, threshold, minimum):
    label, _count = nd.label(x > threshold)
    sizes = np.bincount(label.ravel())
    for j, box in enumerate(nd.find_objects(label), 1):
        if sizes[j] >= minimum:
            yield j, label == j, box


def run(old, baseline, out, volumes):
    g = Grid(baseline)
    if sealed(old / "gold.npz") != sealed(baseline / "gold.npz"):
        raise ValueError("Base mismatch")
    names = ["source", "t1", *[s + str(n) for n in (3, 4, 5) for s in ("ax", "fit")]]
    views = dict(zip(names, local_views(load_views(old, volumes, names)), strict=True))
    features = {k: fields(v[0]) for k, v in views.items()}
    marks = document(old / "marks.json")["items"]
    pitch = 0.38
    meshes = {}
    rows = {}
    for n in (3, 4, 5):
        center, frame = axes(g.meshes[DISCS[n]])
        local = np.stack(
            np.meshgrid(
                np.arange(-30, 30, pitch),
                np.arange(6, 32, pitch),
                np.arange(-5, 22, pitch),
                indexing="ij",
            ),
            axis=-1,
        )
        p = local.reshape(-1, 3) @ frame + center
        clear = g.sample("dist", p)
        d = g.sample("inside", p)
        ss = ["source", "t1", "ax" + str(n), "fit" + str(n)]
        tests = [query(views[k], features[k], p) for k in ss]
        a, b, ok, ix = map(np.array, zip(*tests, strict=True))
        x, y, z = local.reshape(-1, 3).T
        # Restrict the search, do not draw a path from the geometric prior.
        window = (
            (abs(x) > 8) & (abs(x) < 26) & (y > 9) & (y < 27) & (abs(z - (15 - 0.45 * abs(x))) < 7)
        )
        mask = window & (clear > 1.05) & (d < 0.45) & ok.all(0)
        # Reject dark sheets and single-view dark streaks. All four centres
        # must have intermediate signal. Each orientation needs local contrast.
        high = (a.min(0) > 0.105) & (a.max(0) < 0.76)
        score = np.minimum(b[:2].mean(0), b[2:].mean(0))
        mask &= high & (b.min(0) > -0.015)
        field = np.where(mask, np.maximum(score, 0), 0).reshape(local.shape[:3])
        sm = nd.gaussian_filter(field, 0.67)
        sm[~mask.reshape(sm.shape)] = 0
        cutoff = 0.036
        num = 0
        for _, group, box in components(sm, cutoff, 14):
            loc = np.flatnonzero(group)
            best = loc[np.argmax(sm.ravel()[loc])]
            # At least one acquired mid-plane in each orientation must cut the patch.
            aa = tuple(
                slice(max(s.start - 2, 0), min(s.stop + 2, sm.shape[i])) for i, s in enumerate(box)
            )
            m = patch(
                np.where(group[aa], sm[aa], 0), cutoff, local[tuple(s.start for s in aa)], pitch
            )
            m = TriangleMesh(m.points @ frame + center, m.triangles)
            hits = {}
            for k in ss:
                q = np.linalg.inv(views[k][0].affine)
                w = m.points @ q[2, :3] + q[2, 3]
                hits[k] = list(range(int(np.ceil(w.min())) + 1, int(np.floor(w.max())) + 2))
            if not (any(hits[s] for s in ss[:2]) and any(hits[s] for s in ss[2:])):
                continue
            if (
                not mesh_stats(m).watertight
                or mesh_stats(m).signed_volume_mm3 <= 0
                or len(self_crossings(m, tolerance_mm=1e-6))
            ):
                continue
            num += 1
            key = f"window_{n}_{num:02d}"
            meshes[key] = m
            rows[key] = {
                "level": n,
                "hits": hits,
                "peak": p[best].tolist(),
                "slices": dict(zip(ss, ix[:, best].tolist(), strict=True)),
                "contrast": b[:, best].tolist(),
                "signal": a[:, best].tolist(),
            }
            print(key, hits, np.round(a[:, best], 2), len(loc), flush=True)
    if not meshes:
        raise ValueError("No local patches")
    put(
        out / "support.json",
        {
            "base": sealed(old / "release.json"),
            "marks": sealed(old / "marks.json"),
            "geometry": save(out / "signals.npz", meshes),
            "patches": rows,
            "native_loops": len(marks),
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
