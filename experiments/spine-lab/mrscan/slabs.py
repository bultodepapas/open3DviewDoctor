"""Build geometry-only slab fractions for all native planes, from Blender world coordinates."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.ndimage import affine_transform, distance_transform_edt, gaussian_filter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
from reference import DISCS, document, put, sealed, surfaces

# isort: split
from v4.forward import project

from trasluz.core.hashing import write_sidecar
from trasluz.core.volume import Volume

STEP = 0.42
DEPTHS = 9
BLUR = 0.39


def lattice(mesh, kind):
    """Voxelise once. All views sample the very same 3D compartments."""
    affine = np.diag([STEP, STEP, STEP, 1.0])
    affine[:3, 3] = mesh.points.min(0) - 3 * STEP
    size = np.ceil(np.ptp(mesh.points, axis=0) / STEP).astype(int) + 7
    if np.prod(size) > 60_000_000:
        raise ValueError("Unexpected volume size")
    grid = Volume(np.broadcast_to(np.uint8(0), size), affine)
    cover = project(mesh, grid, np.eye(4), STEP, sigma_mm=0, oversample=2)
    fields = [cover]
    if kind in ("disc", "bone"):
        inside = cover >= 0.5
        depth = distance_transform_edt(inside).astype("f") * STEP
        depth = gaussian_filter(depth, 0.85) - STEP / 2
        if kind == "disc":
            # Central weighting follows the thin axis and the in-plane footprint.
            pts = mesh.points - mesh.points.mean(0)
            axes = np.linalg.eigh(pts.T @ pts)[1][:, 1:]
            indices = np.column_stack(np.nonzero(cover))
            uv = (grid.index_to_patient(indices) - mesh.points.mean(0)) @ axes
            radius = np.sqrt(np.sum((uv / np.max(np.abs(pts @ axes), axis=0)) ** 2, axis=1))
            d = depth[tuple(indices.T)] / max(float(np.quantile(depth[inside], 0.995)), STEP)
            x = np.minimum((d - 0.04) / 0.60, (0.90 - radius) / 0.42).clip(0, 1)
            fraction = np.zeros_like(cover)
            fraction[tuple(indices.T)] = x * x * (3 - 2 * x)
        else:
            fraction = ((depth - 0.12) / 0.94).clip(0, 1)
        fields.append(cover * fraction)
    return affine, fields


def slabs(affine, fields, plane, shape, thickness, depths=DEPTHS, blur=BLUR):
    """Integrate trilinear fractions over a finite slab, then apply in-plane PSF."""
    spacing = np.linalg.norm(plane[:3, :3], axis=0)
    axes = plane[:3, :3] / spacing
    if not np.allclose(axes.T @ axes, np.eye(3), atol=2e-5) or thickness <= 0 or depths < 1:
        raise ValueError("Invalid plane or profile")
    transform = np.linalg.inv(affine) @ plane
    inv = np.linalg.inv(transform)
    corners = np.indices((2, 2, 2)).reshape(3, -1).T * (np.array(fields[0].shape) - 1)
    points = corners @ inv[:3, :3].T + inv[:3, 3]
    pad = np.array([4 * blur, 4 * blur, thickness / 2]) / spacing
    low = np.maximum(0, np.floor(points.min(0) - pad).astype(int))
    high = np.minimum(shape, np.ceil(points.max(0) + pad).astype(int) + 1)
    if (high <= low).any():
        return {}
    result = {}
    for j, data in enumerate(fields):
        sample = np.empty(tuple(high - low), "f")
        total = np.zeros_like(sample)
        for f in (np.arange(depths) + 0.5) / depths - 0.5:
            offset = (
                transform[:3, :3] @ (low + [0, 0, f * thickness / spacing[2]]) + transform[:3, 3]
            )
            affine_transform(
                data, transform[:3, :3], offset, output=sample, order=1, prefilter=False
            )
            total += sample
        total /= depths
        if blur:
            gaussian_filter(total, (*list(blur / spacing[:2]), 0), output=total, mode="constant")
        result[str(j)] = np.rint(total.clip(0, 1) * 65535).astype("<u2")
    if not result["0"].any():
        return {}
    result["start"] = low
    return result


def geometry(gold, out):
    scan = document(out / "scan.json")
    extraction = document(out / "extracted.json")
    if (
        sealed(gold / "release.json") != scan["release"]
        or sealed(gold / "gold.blend") != extraction["scene"]
        or sealed(out / "world.npz") != extraction["world"]
        or sealed(out / "guide.json") != scan["files"]["guide.json"]
    ):
        raise ValueError("Inconsistent source")
    guide = document(out / "guide.json")
    parts = surfaces(out / "world.npz")
    ref = surfaces(gold / "gold.npz")
    if parts.keys() != ref.keys() or parts.keys() != guide["parts"].keys():
        raise ValueError("Inventory mismatch")
    poses = {c["series"]: np.array(c["matrix"]) for c in guide["cards"] if c["slice"] == 1}
    record = {
        "plan": sealed(out / "scan.json"),
        "extraction": sealed(out / "extracted.json"),
        "step": STEP,
        "depths": DEPTHS,
        "blur": BLUR,
        "files": {},
        "errors": {},
        "excluded": [],
    }
    cache = out / "fractions"
    cache.mkdir(mode=0o700)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for k, m in parts.items():
            meta = guide["parts"][k]
            err = float(np.linalg.norm(m.points - ref[k].points, axis=1).max())
            if not err <= 0.0002 or not np.array_equal(m.triangles, ref[k].triangles):
                raise ValueError("Blender and sealed mesh disagree")
            record["errors"][k] = err
            if meta["open"]:
                record["excluded"].append(k)
                continue
            if (meta["kind"] == "disc") != (k in DISCS):
                raise ValueError("Unknown disc")
            affine, fields = lattice(m, meta["kind"])
            jobs = {
                key: pool.submit(
                    slabs, affine, fields, poses[key], row["shape"], row["thickness_mm"]
                )
                for key, row in scan["stacks"].items()
            }
            blocks = {
                key + "_" + suffix: a
                for key, job in jobs.items()
                for suffix, a in job.result().items()
            }
            path = cache / (k + ".npz")
            with path.open("xb") as f:
                np.savez_compressed(f, **blocks)
            record["files"][k] = write_sidecar(path)
            print("integrated", k, len(blocks), flush=True)
    put(out / "geometry.json", record)


if __name__ == "__main__":
    geometry(*map(Path, sys.argv[1:]))
