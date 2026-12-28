"""Match slice intersections to local image features with one shared displacement field."""

import itertools
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from jsonschema import validate
from round3_agent import RECIPES, SELECTION, SETTINGS
from scipy import ndimage as nd
from scipy.sparse import csr_matrix, eye, vstack
from scipy.sparse.linalg import LinearOperator, cg
from surface import group, read, save, transform
from witness import evaluate

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.mesh.surface import TriangleMesh, signed_volume_mm3
from trasluz.verify.image_edges import blur


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def sections(mesh, image, matrix):
    """Return exact midpoints in image index and LPS normals in the original frame."""
    q = image.patient_to_index(transform(matrix, mesh.points))
    faces = mesh.triangles
    z = q[:, 2][faces]
    low, high = z.min(1), z.max(1)
    normals = mesh.area_vectors()
    normals /= np.maximum(1e-12, np.linalg.norm(normals, axis=1, keepdims=True))
    for k in range(image.shape[2]):
        active = np.flatnonzero((low <= k) & (high > k))
        if not len(active):
            continue
        tri = q[faces[active]]
        above = tri[:, :, 2] > k
        row, col = np.nonzero(above != np.roll(above, -1, axis=1))
        a, b = tri[row, col], tri[row, (col + 1) % 3]
        hit = a + (b - a) * ((k - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None]
        u, v = hit[::2], hit[1::2]
        xy = (u + v) / 2
        xy[:, 2] = k
        length = np.linalg.norm((u - v) * image.spacing, axis=1)
        n = normals[active]
        local = (n @ matrix[:3, :3].T @ image.direction)[:, :2]
        projection = np.linalg.norm(local, axis=1)
        keep = (projection >= 0.65) & (length > 1e-7)
        if keep.any():
            yield (
                xy[keep],
                n[keep],
                local[keep] / projection[keep, None],
                projection[keep],
                length[keep],
            )


def profiles(image, xy, direction, settings):
    """Read only acquired planes. Reject end peaks, sign changes and weak lateral agreement."""
    radius = settings["search_mm"]
    steps = np.linspace(-radius, radius, 17)
    tangent = direction[:, ::-1] * [-1, 1]
    samples = []
    for side in (0.0, -0.6, 0.6) if settings["support"] == "parallel_profiles" else (0.0,):
        coords = (
            xy[:, None, :2]
            + (steps[None, :, None] * direction[:, None, :] + side * tangent[:, None, :])
            / image.spacing[:2]
        )
        z = np.broadcast_to(xy[:, None, 2], coords.shape[:2])
        values = nd.map_coordinates(
            image.data, (*coords.transpose(2, 0, 1), z), order=1, cval=np.nan
        )
        samples.append(np.diff(values, axis=1))
    g = np.stack(samples)
    valid = np.isfinite(g).all(axis=(0, 2))
    g[:, ~valid] = 0
    avg = g.mean(0)
    offsets = (steps[:-1] + steps[1:]) / 2
    response = np.abs(avg) * np.exp(-0.5 * (offsets / 1.12) ** 2)
    ix = np.arange(len(xy))
    top = response.argmax(axis=1)
    valid &= (top > 0) & (top < len(offsets) - 1)
    p = top.clip(1, len(offsets) - 2)
    a, b, c = [response[ix, p + d] for d in (-1, 0, 1)]
    fraction = np.clip(0.5 * (c - a) / np.maximum(2 * b - a - c, 1e-12), -0.5, 0.5)
    # A flat or double-sided peak supplies little net evidence.
    coherent = np.abs(avg.sum(1)) / np.maximum(1e-9, np.abs(g).mean(0).sum(1))
    weight = coherent**2 * np.clip(b / max(np.percentile(b, 65), 1e-8), 0, 1)
    return offsets[p] + fraction * (steps[1] - steps[0]), weight * valid


def anchors(meshes, views, settings):
    rows = []
    stats = {}
    for name, image, matrix, scale in views:
        if np.argmax(image.spacing) != 2 or max(image.spacing[:2]) * 1.5 >= image.spacing[2]:
            raise ValueError("Requires a thick stack with the slice axis last")
        r = matrix[:3, :3]
        if (
            not np.allclose(matrix[3], [0, 0, 0, 1])
            or not np.allclose(r.T @ r, np.eye(3), atol=1e-6)
            or np.linalg.det(r) < 0
            or not np.isfinite(matrix).all()
        ):
            raise ValueError("Requires a rigid registration")
        img = blur(image)
        inverse = np.linalg.inv(matrix)
        stats[name] = {}
        for key, mesh in meshes.items():
            segments = list(sections(mesh, img, matrix))
            if not segments:
                continue
            xy, n, normal, projection, span = map(np.concatenate, zip(*segments, strict=True))
            d, w = profiles(img, xy, normal, settings)
            ok = w > 0.05
            stats[name][key] = {
                "segments": len(d),
                "used": int(ok.sum()),
                "length_mm": float(span[ok].sum()),
            }
            if not ok.any():
                continue
            factor = scale * (settings["disc_weight"] if group(key) == "discs" else 1.0)
            coords = transform(inverse, img.index_to_patient(xy[ok]))
            rows.append(
                np.column_stack([coords, n[ok], d[ok] * projection[ok], w[ok] * span[ok] * factor])
            )
    return np.vstack(rows) if rows else np.empty((0, 8)), stats


def basis(points, origin, grid, dims):
    q = (points - origin) / grid
    a = np.floor(q).astype(int)
    t = q - a
    corners = np.array(list(itertools.product([0, 1], repeat=3)))
    ids = np.ravel_multi_index((a[:, None, :] + corners).transpose(2, 0, 1), dims)
    weights = np.prod(np.where(corners, t[:, None, :], 1 - t[:, None, :]), axis=2)
    return csr_matrix(
        (weights.ravel(), ids.ravel(), np.arange(len(points) + 1) * 8),
        shape=(len(points), int(np.prod(dims))),
    )


def volume_projector(meshes, v):
    """First variation of enclosed volume per region, expressed at the lattice nodes."""
    derivatives = []
    start = 0
    for mesh in meshes.values():
        # A face moves by the mean displacement of its three corners.
        area = mesh.area_vectors() / 3
        derivative = np.stack(
            [
                np.bincount(
                    mesh.triangles.ravel(), weights=np.repeat(col, 3), minlength=len(mesh.points)
                )
                for col in area.T
            ],
            axis=1,
        )
        end = start + len(mesh.points)
        derivatives.append(csr_matrix((v[start:end].T @ derivative).ravel()[None, :]))
        start = end
    g = vstack(derivatives, format="csr")
    gt = g.T.tocsr()
    inverse = np.linalg.pinv((g @ gt).toarray(), hermitian=True)
    return lambda x: x - gt @ (inverse @ (g @ x))


def limit_field(u, limit, project, mode):
    """Clip locally by default. In strict mode restore linear tangency after clipping."""
    if mode not in ("free", "tangent", "strict"):
        raise ValueError("Unknown volume mode")

    def clip(u):
        return u / np.maximum(1, np.linalg.norm(u, axis=1, keepdims=True) / limit)

    u = clip(u)
    if mode == "strict":
        # Alternating projections. Both sets contain the zero vector.
        for _ in range(40):
            u = project(u.ravel()).reshape(-1, 3)
            if np.max(np.linalg.norm(u, axis=1)) <= limit + 1e-10:
                break
            u = clip(u)
        # Global scaling commutes with the linear volume projection.
        u = project(u.ravel()).reshape(-1, 3)
        u /= max(1.0, np.max(np.linalg.norm(u, axis=1)) / limit)
    return u


def solve(points, rows, grid, spring, tether, limit, meshes=None, mode="tangent"):
    """Trilinear grid. Penalise differences across lattice edges and tether to zero."""
    if not len(rows):
        return np.zeros_like(points), np.zeros(len(points))
    origin = points.min(0) - 2 * grid
    dims = np.ceil((points.max(0) - origin) / grid).astype(int) + 3
    basis_full = basis(rows[:, :3], origin, grid, dims)
    active = np.unique(basis_full.indices)
    b = basis_full[:, active].tocsr()
    bt = b.T.tocsr()
    # Padded lattice. Inactive neighbours have zero displacement.
    offsets = np.array([1, dims[2], dims[1] * dims[2]])
    adj = (active[:, None] + np.r_[offsets, -offsets]).ravel()
    idx = np.searchsorted(active, adj)
    ok = active[idx.clip(max=len(active) - 1)] == adj
    j = np.repeat(np.arange(len(active)), 6)[ok]
    graph = csr_matrix((np.ones(len(j)), (j, idx[ok])), shape=(len(active),) * 2)
    damping = (eye(len(active)) * (6 * spring + tether) - graph * spring).tocsr()
    n = rows[:, 3:6]
    d, w = rows[:, 6:8].T
    v = basis(points, origin, grid, dims)[:, active]
    project = volume_projector(meshes, v) if meshes and mode != "free" else lambda x: x

    def apply(vector):
        tangent = project(vector)
        u = tangent.reshape(-1, 3)
        motion = np.einsum("ij,ij->i", b @ u, n)
        return project((bt @ ((w * motion)[:, None] * n) + damping @ u).ravel()) + (
            vector - tangent
        )

    rhs = project((bt @ ((w * d)[:, None] * n)).ravel())
    diag = (b.power(2).T @ (w[:, None] * n * n) + 6 * spring + tether).ravel()
    shape = (len(rhs),) * 2
    u, status = cg(
        LinearOperator(shape, matvec=apply),
        rhs,
        rtol=1e-6,
        maxiter=150,
        M=LinearOperator(shape, matvec=lambda x: x / diag),
    )
    if status or not np.isfinite(u).all():
        raise RuntimeError("Failed grid solve")
    u = project(u).reshape(-1, 3)
    u = limit_field(u, limit, project, mode)
    return v @ u, v @ (bt @ w)


def deform(meshes, rows, recipe, mode="tangent"):
    points = np.concatenate([m.points for m in meshes.values()]).astype(float)
    delta, density = solve(points, rows, meshes=meshes, mode=mode, **recipe)
    out, weights = {}, {}
    pos = 0
    for k, m in meshes.items():
        section = slice(pos, pos + len(m.points))
        out[k] = TriangleMesh((points[section] + delta[section]).astype("f"), m.triangles)
        weights[k] = density[section].astype("f")
        pos = section.stop
    return out, weights


def geometry(original, model):
    dist = np.linalg.norm(
        np.concatenate([m.points - original[k].points for k, m in model.items()]), axis=1
    )
    change = max(
        abs(signed_volume_mm3(m) / signed_volume_mm3(original[k]) - 1) for k, m in model.items()
    )
    flips = sum(
        int(((m.area_vectors() * original[k].area_vectors()).sum(1) <= 0).sum())
        for k, m in model.items()
    )
    return {
        "max_mm": float(dist.max()),
        "p95_mm": float(np.percentile(dist, 95)),
        "mean_mm": float(np.mean(dist)),
        "largest_relative_volume_change": float(change),
        "flips": flips,
        "passed": bool(flips == 0 and change < 0.04),
    }


def input_view(base, reg, name):
    step = reg["series"][name] if name != "source" else {"accepted": True, "matrix": np.eye(4)}
    path = base / (name + ".nii.gz")
    if not step["accepted"] or sha256_file(path) != reg["inputs"][path.name]:
        raise ValueError("Untrusted or rejected image")
    return load_nifti(path), np.array(step["matrix"])


def clone(src, dst):
    digest = verify_sidecar(src)
    if dst.exists() or dst.is_symlink():
        raise FileExistsError(dst)
    shutil.copyfile(src, dst)
    if write_sidecar(dst) != digest:
        raise ValueError("Copy failed")


def run(base, axial, previous, out, public, mode="tangent"):
    from round3_control import benchmark

    if (out / "previous.npz").exists():
        raise FileExistsError("Separate output folder required")
    settings = json.loads((out / "plan.json").read_text())["arguments"]
    validate(settings, SETTINGS)
    reg, other = [
        json.loads((folder / "registration.json").read_text()) for folder in (base, axial)
    ]
    for fname in ("source.nii.gz", "native.nii.gz"):
        if not (
            reg["inputs"][fname]
            == other["inputs"][fname]
            == sha256_file(base / fname)
            == sha256_file(axial / fname)
        ):
            raise ValueError("Mismatched input")
    for src, dst in [("reference", "reference"), ("final", "previous")]:
        if json.loads((previous / (src + ".metrics.json")).read_text())["digest"] != verify_sidecar(
            previous / (src + ".npz")
        ):
            raise ValueError("Unscored inputs")
        clone(previous / (src + ".npz"), out / (dst + ".npz"))
    shutil.copyfile(previous / "finish.json", out / "finish.json")
    meshes = read(out / "previous.npz")
    source, matrix = input_view(base, reg, "source")
    views = [("source", source, matrix, 1.0)]
    if reg["series"]["cross"]["accepted"]:
        views.append(("cross", *input_view(base, reg, "cross"), settings["cross_weight"]))
    for name, step in other["series"].items():
        if name.startswith("fit") and step["accepted"]:
            views.append((name, *input_view(axial, other, name), settings["axial_weight"]))
    rows, stats = anchors(meshes, views, settings)
    if not len(rows):
        raise ValueError("No observations")
    print("Constraints", len(rows), flush=True)
    dump(out / "observations.json", stats)
    dump(out / "recipes.json", RECIPES)
    dump(out / "fit_mode.json", {"mode": mode})
    check, regmatrix = input_view(base, reg, "t1")
    dev, detail = {}, {}
    for tag in ["unchanged", *RECIPES]:
        if tag == "unchanged":
            model = meshes
        else:
            model, weights = deform(meshes, rows, RECIPES[tag], mode)
            save(out / (tag + ".npz"), model, source)
            path = out / (tag + "-density.npz")
            np.savez_compressed(path, **weights)
            write_sidecar(path)
        dev[tag] = geometry(meshes, model)
        if tag != "unchanged" and dev[tag]["max_mm"] > RECIPES[tag]["limit"] + 0.0001:
            raise ValueError("Movement over limit")
        detail[tag] = [evaluate(model, check, regmatrix, seed) for seed in [321, 719, 1123]]
        print(tag, dev[tag], flush=True)
    dump(out / "t1.json", detail)
    common = sorted(
        set.intersection(
            *[{k for k, v in row.items() if v} for case in detail.values() for row in case]
        )
    )
    if not common:
        raise ValueError("Insufficient T1 coverage")
    control = benchmark(public, settings, mode)
    dump(out / "public.json", control)
    for tag, scores in dev.items():
        scores["synthetic_dice"] = control["mean"][tag]
        for field in ["on_edge", "displaced"]:
            scores[field] = float(
                np.mean([row[key][field] for row in detail[tag] for key in common])
            )
        scores["difference"] = scores["on_edge"] - scores["displaced"]
    dump(out / "development.json", dev)
    print(dev, flush=True)


def choose(out):
    choice = json.loads((out / "select.json").read_text())["arguments"]
    validate(choice, SELECTION)
    name = choice["method"]
    if not json.loads((out / "development.json").read_text())[name]["passed"]:
        raise ValueError("Unsafe choice")
    src = "previous" if name == "unchanged" else name
    clone(out / (src + ".npz"), out / "final.npz")
    if name != "unchanged":
        clone(out / (name + "-density.npz"), out / "density.npz")
    else:
        np.savez_compressed(
            out / "density.npz",
            **{k: np.zeros(len(m.points), "f") for k, m in read(out / "previous.npz").items()},
        )
        write_sidecar(out / "density.npz")


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "choose":
        choose(*map(Path, args))
    else:
        mode = {"fit": "tangent", "fit-strict": "strict", "fit-free": "free"}[action]
        run(*map(Path, args), mode=mode)
