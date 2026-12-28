"""After freezing, probe the sensitivity of the image score to section depth within the slab."""

import sys
from pathlib import Path

import numpy as np
from compare9 import frozen
from fit9 import TARGETS, group, parent, read, verified, verify_sidecar, write
from refine import registered
from round3_linecheck import MIN_LENGTH_MM, _gradient, _metrics, _profiles, _sample, _segments
from surface import transform

DEPTH = (-1 / 3, 0.0, 1 / 3)


def shared(rows):
    """Take exactly the same image indices across every tested depth and mesh."""
    planes = sorted(set.intersection(*(set(row) for row in rows)))
    if not planes:
        return None
    values = []
    for d in rows:
        m = _metrics(sum((d[k] for k in planes), start=np.zeros(5)))
        if m["profile_mm"] < MIN_LENGTH_MM:
            return None
        values.append(m["on_edge"] - m["displaced"])
    change = (np.array(values[3:]) - values[:3]) * 100
    return {"planes_zero_based": planes, "delta_pp": change.tolist()}


def probe(models, image, matrix, thickness):
    pitch = np.asarray(image.spacing[:2])
    cache = {}
    result = {}
    for family in TARGETS:
        parts = {}
        for k in models[0]:
            if group(k) != family:
                continue
            measured = []
            for model in models:
                mesh = model[k]
                xyz = image.patient_to_index(transform(matrix, mesh.points))
                lo, hi = xyz[:, 2].min(), xyz[:, 2].max()
                for frac in DEPTH:
                    row = {}
                    for idx in range(image.shape[2]):
                        z = idx + frac * thickness / image.spacing[2]
                        if not lo <= z <= hi:
                            continue
                        uv, n, w = _sample(*_segments(xyz, mesh.triangles, z), pitch)
                        if not len(w):
                            continue
                        if idx not in cache:
                            cache[idx] = _gradient(image.data[:, :, idx], pitch)
                        values = _profiles(*cache[idx], uv, n, w, pitch)
                        if values[0] > 0:
                            row[idx] = values
                    measured.append(row)
            paired = shared(measured)
            if paired is not None:
                parts[k] = paired
        scores = (
            np.mean([r["delta_pp"] for r in parts.values()], axis=0).tolist() if parts else None
        )
        result[family] = {"by_part": parts, "mean_pp": scores}
    return result


def run(data, out):
    old = parent(data)
    models = (read(old / "v7.npz"), frozen(out))
    rows = verified(data / "round8/signal.json")["frames"]
    validation = verified(out / "validation.json")
    summary = {}
    for name, image, reg in registered(data / "base", sorted(validation["series"])):
        (thickness,) = {r["thickness"] for r in rows if r["key"] == name}
        summary[name] = probe(models, image, reg, thickness)
        print(name, [r["mean_pp"] for r in summary[name].values()], flush=True)
    write(
        out / "slabs.json",
        {
            "fraction_of_thickness": DEPTH,
            "validation": verify_sidecar(out / "validation.json"),
            "series": summary,
            "note": "Same acquired pixels. Sensitivity to the section approximation only.",
        },
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
