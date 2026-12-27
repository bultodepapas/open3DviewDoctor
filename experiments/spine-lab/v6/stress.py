"""Distinguish agreement at one pose from agreement under small physical registration changes."""

import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4")]
from refine import registered
from round3_linecheck import MIN_LENGTH_MM, _gradient, _metrics, _profiles, _sample, _segments
from stage6 import verify_sidecar, write
from surface import group, read, transform

STRESS_MM = 0.5
POSES = np.vstack([np.zeros(3), np.eye(3), -np.eye(3)]) * STRESS_MM


def measure(models, image, matrix):
    # Use the same gradient field and scoring rule across models, with no slice mixing.
    cache = {}
    pitches = np.asarray(image.spacing[:2])
    samples = {}
    for tag, model in models.items():
        samples[tag] = {}
        for key, m in model.items():
            if group(key) != "discs":
                continue
            grids = image.patient_to_index(transform(matrix, m.points))
            # An LPS translation of the mesh before the registered rigid transform.
            delta = np.linalg.solve(image.affine[:3, :3], matrix[:3, :3] @ POSES.T).T
            rows = []
            for shift in delta:
                xyz = grids + shift
                results = {}
                for k in range(
                    max(0, int(np.ceil(xyz[:, 2].min()))),
                    min(image.shape[2], int(np.floor(xyz[:, 2].max())) + 1),
                ):
                    uv, n, w = _sample(*_segments(xyz, m.triangles, k), pitches)
                    if not len(w):
                        continue
                    if k not in cache:
                        cache[k] = _gradient(image.data[:, :, k], pitches)
                    s = _profiles(*cache[k], uv, n, w, pitches)
                    if s[0] > 0:
                        results[k] = s
                rows.append(results)
            samples[tag][key] = rows
    return compare(samples)


def compare(samples):
    output = {}
    for key in samples["v5"]:
        rows = [r for m in samples.values() for r in m[key]]
        matched = sorted(set.intersection(*(set(r) for r in rows)))
        if not matched:
            continue
        by_tag = {}
        for tag, model in samples.items():
            metrics = [
                _metrics(sum((r[k] for k in matched), start=np.zeros(5))) for r in model[key]
            ]
            if any(s["profile_mm"] < MIN_LENGTH_MM for s in metrics):
                break
            by_tag[tag] = metrics
        if len(by_tag) == len(samples):
            output[key] = {"planes_zero_based": matched, "metrics": by_tag}
    return output


def stability(values):
    values = np.array(values, float)
    if not len(values) or not np.isfinite(values).all():
        raise ValueError("No common valid profiles")
    return {
        "nominal": float(values[0]),
        "low": float(values.min()),
        "high": float(values.max()),
        "positive": int((values > 0).sum()),
        "negative": int((values < 0).sum()),
        "sign_change": bool(values.min() < 0 < values.max()),
    }


def contrasts(rows):
    if not rows:
        return {}
    summary = {}
    for tag in next(iter(rows.values()))["metrics"]:
        values = np.array(
            [
                [s["on_edge"] - s["displaced"] for s in part["metrics"][tag]]
                for part in rows.values()
            ]
        )
        base = np.array(
            [
                [s["on_edge"] - s["displaced"] for s in part["metrics"]["v5"]]
                for part in rows.values()
            ]
        )
        summary[tag] = {
            "advantage": stability(values.mean(0)),
            "delta_vs_v5": stability((values - base).mean(0)),
        }
    return summary


def run(base, out, tags):
    import json

    reg = json.loads((base / "registration.json").read_text())
    hashes = {t: verify_sidecar(out / (t + ".npz")) for t in tags}
    if "v5" not in tags:
        raise ValueError("Missing reference")
    models = {t: read(out / (t + ".npz")) for t in tags}
    results = {}
    for name, image, matrix in registered(
        base, ["t1", "stir", *[n for n in reg["series"] if n.startswith("ax") and n[2:].isdigit()]]
    ):
        rows = measure(models, image, matrix)
        summary = contrasts(rows)
        results[name] = {"parts": rows, "summary": summary}
        print(
            name,
            len(rows),
            {
                t: [round(x["delta_vs_v5"][k] * 100, 3) for k in ("nominal", "low", "high")]
                for t, x in summary.items()
            },
            flush=True,
        )
    write(
        out / "stress.json", {"poses_lps_mm": POSES.tolist(), "inputs": hashes, "series": results}
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
