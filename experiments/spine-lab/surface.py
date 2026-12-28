"""Isotropic implicit surfaces, bounded two-view fusion and gradient-guided deformation."""

import json
from pathlib import Path

import numpy as np
from scipy import ndimage as nd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.mesh.store import read_vtp
from trasluz.mesh.surface import TriangleMesh, mesh_stats, signed_volume_mm3
from trasluz.segment.spine import names_of
from trasluz.verify.image_edges import blur


def transform(matrix, points):
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def group(key):
    if key.startswith("vertebrae_"):
        return "vertebrae"
    if key.startswith("intervertebral_disc_"):
        return "discs"
    return "sacrum" if key == "sacrum" else "spinal"


def support(source, points):
    """Sampling geometry only. No assertion that the segmentation is correct."""
    q = source.patient_to_index(points)
    axis = int(np.argmax(source.spacing))
    delta = np.abs(q[:, axis] - np.rint(q[:, axis]))
    result = (delta * source.spacing[axis] > 0.5).astype(np.uint8)
    result[np.any((q < 0) | (q > np.array(source.shape) - 1), axis=1)] = 2
    return result


def save(path: Path, meshes, source):
    items = {}
    for key, mesh in meshes.items():
        items[key + "__v"] = mesh.points.astype("<f4")
        items[key + "__f"] = mesh.triangles.astype("<i4")
        items[key + "__s"] = support(source, mesh.points)
    np.savez_compressed(path, **items)
    write_sidecar(path)


def read(path):
    with np.load(path, allow_pickle=False) as z:
        return {k[:-3]: TriangleMesh(z[k], z[k[:-3] + "__f"]) for k in z if k.endswith("__v")}


def adjacency(m):
    t = m.triangles
    n = len(m.points)
    a = csr_matrix((np.ones(t.size), (t.ravel(), np.roll(t, 1, axis=1).ravel())), shape=(n, n))
    return a.multiply(1 / np.maximum(a.sum(axis=1), 1)).tocsr()


def iso(field, grid, origin, passes=2):
    """Zero level of a continuous occupancy field with positive interior."""
    image = vtkImageData()
    image.SetDimensions(field.shape)
    image.GetPointData().SetScalars(numpy_to_vtk(field.ravel(order="F"), deep=True))
    mc = vtkFlyingEdges3D()
    mc.SetInputData(image)
    mc.SetValue(0, 0)
    mc.ComputeNormalsOff()
    mc.Update()
    result = mc.GetOutput()
    if result.GetNumberOfPolys() == 0:
        raise ValueError("No closed surface could be extracted")
    points = grid.index_to_patient(vtk_to_numpy(result.GetPoints().GetData()) + origin)
    faces = vtk_to_numpy(result.GetPolys().GetConnectivityArray()).reshape(-1, 3).copy()
    if signed_volume_mm3(TriangleMesh(points, faces)) < 0:
        faces = faces[:, ::-1]
    geo = TriangleMesh(points, faces)
    graph = adjacency(geo)
    # Remove only minute isolated fragments. Do not bridge or discard large islands.
    _, ids = connected_components(graph, directed=False)
    keep = np.bincount(ids)[ids] >= min(80, np.bincount(ids).max())
    if not keep.all():
        faces = (np.cumsum(keep) - 1)[faces[keep[faces[:, 0]]]]
        points = points[keep]
        graph = adjacency(TriangleMesh(points, faces))
    # Redistribute vertices, then a Taubin pair to avoid shrinkage.
    original = points.copy()
    for _ in range(passes):
        for rate in (0.48, -0.50):
            points += rate * (graph @ points - points)
    delta = points - original
    return TriangleMesh(
        original + delta / np.maximum(1, np.linalg.norm(delta, axis=1)[:, None] / 0.32), faces
    )


def gradient_vote(mesh, image, matrix):
    """Signed in-slice steps. Ignore tangential, low-contrast and off-slice profiles."""
    normals = mesh.point_normals() @ matrix[:3, :3].T
    index = image.patient_to_index(transform(matrix, mesh.points))
    direction = normals @ image.direction
    axis = int(np.argmax(image.spacing))
    slice_id = index[:, axis]
    slant = np.abs(direction[:, axis])
    strength = np.exp(-0.5 * ((slice_id - np.rint(slice_id)) / 0.22) ** 2)
    strength *= np.clip((0.86 - slant) / 0.45, 0, 1)
    strength[np.any((index < 0) | (index > np.array(image.shape) - 1), axis=1)] = 0
    direction[:, axis] = 0
    direction /= np.maximum(np.linalg.norm(direction, axis=1)[:, None], 1e-6)
    direction /= np.array(image.spacing)
    index[:, axis] = np.rint(slice_id)
    offsets = np.linspace(-1.5, 1.5, 16)
    profiles = np.array(
        [
            nd.map_coordinates(image.data, (index + d * direction).T, order=1, mode="nearest")
            for d in offsets
        ]
    )
    grad = np.diff(profiles, axis=0)
    where = (offsets[1:] + offsets[:-1]) / 2
    # Centre-biased peak. A double edge with opposite polarity gets a low vote.
    response = np.abs(grad) * np.exp(-0.5 * (where[:, None] / 0.9) ** 2)
    peak = response.argmax(axis=0)
    confidence = np.abs(grad.sum(0)) / np.maximum(np.abs(grad).sum(0), 1e-5)
    confidence *= np.clip(response.max(0) / max(np.percentile(response.max(0), 60), 1e-5), 0, 1)
    weight = strength * confidence * (np.abs(where[peak]) < 1.25)
    return where[peak] * weight, weight


def anchor(mesh, views, gain):
    """Smooth the vote along the surface, centring it to avoid net inflation."""
    g = adjacency(mesh)
    vote, weight = np.sum([gradient_vote(mesh, im, mat) for im, mat in views], axis=0)
    for _ in range(6):
        vote = 0.5 * (vote + g @ vote)
        weight = 0.5 * (weight + g @ weight)
    offset = (vote - weight * vote.sum() / max(weight.sum(), 1e-9)) / (weight + 0.09)
    step = np.clip(gain * offset, -0.42, 0.42)
    return TriangleMesh(mesh.points + mesh.point_normals() * step[:, None], mesh.triangles)


def dice(a, b):
    return 2 * int(np.count_nonzero(a & b)) / max(1, int(a.sum() + b.sum()))


def build_field(native, other, matrix, label, sigma, weight):
    """Blend only agreeing parts. Extend clipped flanks only where a second mask exists."""
    idx = np.argwhere(native.data == label)
    lo, hi = idx.min(0), idx.max(0) + 1
    # A flank touching the lateral boundary can be covered by an orthogonal view.
    lateral = int(np.argmax(np.abs(native.direction[0])))
    width = native.shape[lateral]
    pad = np.zeros(3, dtype=int)
    if weight and (lo[lateral] == 0 or hi[lateral] == width):
        pad[lateral] = int(np.ceil(0.55 * width))
    lo, hi = lo - pad - 6, hi + pad + 6
    shape = tuple(hi - lo)
    source = nd.affine_transform(native.data, np.eye(3), lo, output_shape=shape, order=0)
    edge = np.arange(lo[lateral], hi[lateral])
    margin = np.minimum(edge, width - 1 - edge).reshape(
        tuple(-1 if i == lateral else 1 for i in range(3))
    )
    own, rest = (source == label).astype("f"), ((source != 0) & (source != label)).astype("f")
    meta = {"blended": False, "extra_voxels": 0}
    if weight and other is not None:
        change = np.linalg.inv(other.affine) @ matrix @ native.affine
        change[:3, 3] += change[:3, :3] @ lo
        # Local crop in the companion's grid avoids allocating one scan per label.
        corners = np.indices((2, 2, 2)).reshape(3, -1).T * (np.array(shape) - 1)
        space = transform(change, corners)
        a = np.maximum(0, np.floor(space.min(0)).astype(int) - 2)
        b = np.minimum(other.shape, np.ceil(space.max(0)).astype(int) + 3)
        if np.all(b > a):
            block = other.data[tuple(map(slice, a, b))]
            change[:3, 3] -= a

            def sample(x):
                return nd.affine_transform(
                    x.astype("f"), change, output_shape=shape, order=1, mode="constant", cval=-1
                )

            cross = sample(block == label)
            within = (cross >= 0) & (margin >= 0)
            agreement = dice((own > 0) & within, (cross >= 0.5) & within)
            meta["overlap_dice"] = agreement
            if agreement >= 0.75 and np.count_nonzero(within & (own > 0)) >= 0.55 * len(idx):
                rest_b = sample((block != label) & (block != 0))
                # Taper the handoff over the last few voxel centres, not over an entire bone.
                transition = np.clip((3 - margin) / 4, 0, 1) if pad.any() else 0
                w = np.where(cross >= 0, weight + (1 - weight) * transition, 0).astype("f")
                own += w * (cross - own)
                rest += w * (rest_b - rest)
                meta.update(
                    blended=True, extra_voxels=int(np.count_nonzero((own > 0.5) & (margin < 0)))
                )
    s = sigma / np.array(native.spacing)
    # A small outward compensation for curvature is suppressed next to other parts.
    field = nd.gaussian_filter(own, s) - 0.45 - 0.21 * nd.gaussian_filter(rest, s)
    for axis in range(3):
        for end in (0, -1):
            face = [slice(None)] * 3
            face[axis] = end
            field[tuple(face)] = -0.5
    return field, lo, meta


def make_trials(base, out, plan):
    reg = json.loads((base / "registration.json").read_text())
    for key, digest in reg["inputs"].items():
        if sha256_file(base / key) != digest:
            raise ValueError("Input changed after registration")
    (out / "sources.json").write_text(json.dumps(reg["inputs"], indent=2))
    main = load_nifti(base / "source.nii.gz")
    native = load_nifti(base / "native.nii.gz")
    if not np.allclose(native.spacing, 1, atol=0.03):
        raise ValueError("Expected native isotropic TotalSpineSeg labels")
    keys = names_of({int(v) for v in np.unique(native.data)})
    cross = reg["series"]["cross"]
    other = load_nifti(base / "other.nii.gz") if cross["accepted"] else None
    matrix = np.array(cross.get("matrix", np.eye(4)))
    views = [(blur(main), np.eye(4))]
    if other is not None:
        views.append((blur(load_nifti(base / "cross.nii.gz")), matrix))
    baseline, candidates, log = {}, {k: {} for k in ("native", "fusion", "anchored")}, {}
    for value, key in keys.items():
        old = base / "mesh/display" / f"{key}.vtp"
        if old.is_file():
            baseline[key] = read_vtp(old)
        log[key] = {}
        for method in ("native", "fusion"):
            sigma = plan[method + "_sigma"] * (0.86 if group(key) in ("discs", "spinal") else 1)
            weight = plan["cross_weight"] if method == "fusion" else 0
            field, lo, info = build_field(native, other, matrix, value, sigma, weight)
            m = iso(field, native, lo, plan["relax_passes"])
            candidates[method][key] = m
            log[key][method] = info
        if group(key) == "spinal":
            fitted = m
        else:
            fitted = anchor(m, views, plan["edge_gain"] * (0.6 if group(key) == "discs" else 1))
        candidates["anchored"][key] = fitted
        print(key, len(m.points), info, flush=True)
    for name, parts in {"reference": baseline, **candidates}.items():
        if not parts:
            continue
        for m in parts.values():
            stats = mesh_stats(m)
            if not stats.watertight or stats.signed_volume_mm3 <= 0:
                raise ValueError(f"Invalid mesh in {name}")
        save(out / (name + ".npz"), parts, main)
    (out / "fusion.json").write_text(json.dumps(log, indent=2))


if __name__ == "__main__":
    import sys

    from jsonschema import validate
    from operator_api import SCULPT

    folder, run = map(Path, sys.argv[1:])
    settings = json.loads((run / "sculpt.json").read_text())["arguments"]
    validate(settings, SCULPT)
    make_trials(folder, run, settings)
