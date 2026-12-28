"""Replay the slab fractions as a native MR grid, preserving acquisition coordinates."""

import sys
from pathlib import Path

import numpy as np
from contrast import PHANTOM, calibrate, constants
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
from reference import DISCS, LEVELS, document, put, sealed

from trasluz.core.hashing import write_sidecar
from trasluz.core.volume import load_nifti, save_nifti

NAMES = (*tuple(PHANTOM)[:-1], *LEVELS)
MODES = ("phantom", "shared", "local")
SUPPORT = 0.90


def inputs(out):
    plan = document(out / "scan.json")
    geom = document(out / "geometry.json")
    if (
        geom["plan"] != sealed(out / "scan.json")
        or geom["extraction"] != sealed(out / "extracted.json")
        or plan["files"]["guide.json"] != sealed(out / "guide.json")
    ):
        raise ValueError("Mixed stages")
    guide = document(out / "guide.json")
    if {k for k, v in guide["parts"].items() if not v["open"]} != geom["files"].keys():
        raise ValueError("Incomplete compartments")
    for name, digest in geom["files"].items():
        if Path(name).name != name or sealed(out / "fractions" / (name + ".npz")) != digest:
            raise ValueError("Altered material")
    return plan, guide, geom


def fractions(out, guide, geom, key, shape):
    # One matrix row per covered sample. Entries are signed-signal mixing weights.
    columns = {k: np.zeros(shape, "f") for k in NAMES}
    owner = np.zeros(shape, np.uint8)
    disc = np.zeros(shape, "f")
    for name in geom["files"]:
        with np.load(out / "fractions" / (name + ".npz"), allow_pickle=False) as z:
            if key + "_start" not in z:
                continue
            p = z[key + "_0"].astype("f") / 65535
            low = z[key + "_start"]
            box = tuple(map(slice, low, low + p.shape))
            kind = guide["parts"][name]["kind"]
            if kind in ("disc", "bone"):
                inside = z[key + "_1"].astype("f") / 65535
                if kind == "disc":
                    i = DISCS.index(name)
                    owner[box][p > disc[box]] = i + 1
                    np.maximum(disc[box], p, out=disc[box])
                    columns[LEVELS[i]][box] += inside
                    columns["rim"][box] += p - inside
                else:
                    columns["marrow"][box] += inside
                    columns["cortex"][box] += p - inside
            else:
                material = {"spinal_cord": "cord", "spinal_canal": "fluid"}.get(name, kind)
                if material in ("vein", "artery"):
                    material = "vessel"
                columns[material][box] += p
    np.maximum(0, columns["fluid"] - columns["cord"], out=columns["fluid"])
    total = sum(columns.values())
    idx = np.nonzero(total > 0.005)
    x = np.empty((len(idx[0]), len(columns)), "f")
    for j, k in enumerate(NAMES):
        x[:, j] = columns.pop(k)[idx]
    coverage = total[idx]
    x /= np.maximum(coverage[:, None], 1)
    valid = (coverage >= SUPPORT) & (coverage <= 1.05)
    return idx, x, valid, owner[idx], disc[idx]


def metrics(y, pred, mask):
    if not mask.any():
        return None
    diff = pred[mask] - y[mask, None]
    return {
        "n": int(mask.sum()),
        "mae": np.mean(np.abs(diff), axis=0, dtype=float).tolist(),
        "bias": np.mean(diff, axis=0, dtype=float).tolist(),
        "rmse": np.sqrt(np.mean(diff.astype(float) ** 2, axis=0)).tolist(),
    }


def png(file, plane):
    with file.open("xb") as f:
        Image.fromarray(plane.swapaxes(0, 1)).save(f, format="PNG", compress_level=2)
    return write_sidecar(file)


def byte(data):
    return np.rint(np.clip(data, 0, 1) * 255).astype("u1")


def nifti(folder, name, vol):
    path = folder / (name + ".nii.gz")
    if path.exists() or path.is_symlink():
        raise ValueError("Refusing to overwrite volume")
    save_nifti(vol, path)
    saved = load_nifti(path)
    if not np.allclose(vol.affine, saved.affine, atol=1e-5, rtol=0) or not np.array_equal(
        vol.data, saved.data
    ):
        raise ValueError("Grid round trip")
    return write_sidecar(path)


def scan(out, volumes, key, row, guide, geom, control=None):
    original = volumes / (key + ".nii.gz")
    if sealed(original) != row["hash"]:
        raise ValueError("Unexpected image")
    vol = load_nifti(original)
    idx, x, valid, owner, disc = fractions(out, guide, geom, key, vol.shape)
    generic = constants(row, LEVELS)
    train = idx[2] % 2 == 0
    window = float(np.quantile(vol.data[:, :, ::2], 0.997))
    if not 0 < window < np.inf:
        raise ValueError("Invalid calibration scale")
    signal = vol.data[idx] / window
    if control is None:
        coeff = np.stack((generic, *calibrate(x, signal, valid & train, generic, len(LEVELS))))
    else:
        x, coeff = control(key, vol.shape, idx, x, window)
    values = x @ coeff.T
    pred = np.abs(values)
    if not np.all(np.isfinite(pred)):
        raise ValueError("Nonfinite prediction")
    test = valid & ~train
    regions = {
        "all": test,
        "discs": test & (disc >= 0.65),
        "canal": test & (x[:, 2] >= 0.65),
        "bone": test & (x[:, :2].sum(1) >= 0.65),
    }
    for i, k in enumerate(LEVELS, 1):
        regions[k] = regions["discs"] & (owner == i)
    scores = {k: metrics(signal, pred, m) for k, m in regions.items()}
    plane = np.zeros(vol.shape, pred.dtype)
    plane[idx] = pred[:, 2]
    mask = np.zeros(vol.shape, "u1")
    mask[idx] = valid
    files = {}
    for label, arr in (("synthetic", plane), ("support", mask)):
        name = key + "-" + label
        files[name + ".nii.gz"] = nifti(out / "grids", name, vol.with_data(arr))
    frames = {}
    for i in range(vol.shape[2]):
        take = idx[2] == i
        xy = (idx[0][take], idx[1][take])
        img = np.zeros((*vol.shape[:2], 3), "u1")
        img[xy] = byte(pred[take])
        marks = np.zeros_like(img)
        # Red is a categorical mask. Green packs disc number and whole-disc fraction.
        # Blue is the additive contribution of a unit central signal.
        marks[xy] = np.column_stack(
            (
                np.where(valid[take], 255, 100),
                owner[take] * 32 + np.rint(31 * disc[take]),
                byte(x[take, -len(LEVELS) :].sum(1)),
            )
        )
        base = f"{key}-{i + 1}"
        packed = {}
        for part, data in (
            ("mr", byte(vol.data[:, :, i] / window)),
            ("sim", img),
            ("mask", marks),
            ("local", img[:, :, 2]),
        ):
            name = base + "-" + part + ".png"
            packed[name] = png(out / "images" / name, data)
        frames[str(i + 1)] = {"files": packed}
    return {
        "window": window,
        "weights": coeff.tolist(),
        "scores": scores,
        "grids": files,
        "frames": frames,
    }


def run(out, volumes, control=None):
    plan, guide, geom = inputs(out)
    for folder in ("grids", "images"):
        (out / folder).mkdir(mode=0o700)
    result = {}
    for key, row in plan["stacks"].items():
        result[key] = scan(out, volumes, key, row, guide, geom, control)
        print(key, result[key]["scores"]["discs"], flush=True)
    put(
        out / "results.json",
        {
            "geometry": sealed(out / "geometry.json"),
            "modes": MODES,
            "columns": NAMES,
            "phantom": PHANTOM,
            "support": SUPPORT,
            "series": result,
            **({"control": control.provenance} if control else {}),
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
