"""Select per surface with common acquisition support. Freeze before checking alternate slices."""

import sys
from pathlib import Path

import numpy as np
from fusion10 import group, parent, read, save, verified, verify_sidecar, write
from refine import registered
from round3_linecheck import MIN_LENGTH_MM, _gradient, _metrics, _profiles, _sample, _segments
from surface import transform

DEPTH = (0, -0.25, 0.25)


def planned(data):
    signal = verified(data / "round8/signal.json")
    if signal["parent"] != verify_sidecar(data / "round7/manifest.json"):
        raise ValueError("Unexpected image set")
    stacks = {}
    for row in signal["frames"]:
        key = row["key"]
        if key not in {"t1", "stir"} and not key.startswith("ax"):
            continue
        thickness = row["thickness"]
        if (
            not np.isfinite(thickness)
            or thickness <= 0
            or stacks.setdefault(key, thickness) != thickness
        ):
            raise ValueError("Inconsistent slice thickness")
    if not {"t1", "stir"}.issubset(stacks) or not any(k.startswith("ax") for k in stacks):
        raise ValueError("Incomplete image set")
    return stacks


def pool(data, out):
    previous = parent(data)
    meta = verified(out / "pool.json")
    if meta["parent"] != verify_sidecar(data / "round9/manifest.json"):
        raise ValueError("New parent")
    models = {}
    for tag, digest in meta["candidates"].items():
        file = out / ("candidate_" + tag + ".npz")
        if verify_sidecar(file) != digest:
            raise ValueError("Modified proposal")
        models[tag] = read(file)
    return previous, meta, models


def slices(n, phase):
    if phase not in (0, 1):
        raise ValueError("Choose selection or audit")
    return range(phase, n, 2)


def measured(views, image, reg, t, phase):
    """Same plane footprint, derivative and control offsets for each alternative."""
    cache = {}
    pitch = np.array(image.spacing[:2])
    results = {}
    for k in views["v8"]:
        raw = {}
        for tag, model in views.items():
            if k not in model:
                continue
            mesh = model[k]
            xyz = image.patient_to_index(transform(reg, mesh.points))
            lo, hi = xyz[:, 2].min(), xyz[:, 2].max()
            for j, frac in enumerate(DEPTH):
                rows = {}
                for i in slices(image.shape[2], phase):
                    plane = i + frac * t / image.spacing[2]
                    if not lo <= plane <= hi:
                        continue
                    uv, n, w = _sample(*_segments(xyz, mesh.triangles, plane), pitch)
                    if not len(w):
                        continue
                    if i not in cache:
                        cache[i] = _gradient(image.data[:, :, i], pitch)
                    fields = _profiles(*cache[i], uv, n, w, pitch)
                    if fields[0] > 0:
                        rows[i] = fields
                raw[tag, j] = rows
        matched = sorted(set.intersection(*(set(r) for r in raw.values())))
        if not matched:
            continue
        scores = {}
        for (tag, j), rows in raw.items():
            m = _metrics(sum((rows[i] for i in matched), start=np.zeros(5)))
            if m["profile_mm"] < MIN_LENGTH_MM:
                break
            scores.setdefault(tag, []).append(
                [100 * (m["on_edge"] - m["displaced"]), m["profile_mm"]]
            )
        else:
            results[k] = {"slices": [i + 1 for i in matched], "values": scores}
    return results


def differences(by_series, k, tag, reference="v8"):
    result = {}
    for name, parts in by_series.items():
        if k not in parts:
            continue
        row = parts[k]["values"]
        a, b = np.array(row[tag]), np.array(row[reference])
        result[name] = (a[:, 0] - b[:, 0]).tolist()
    return result


def summarize(changes):
    # Multiple oblique stacks remain one axial family.
    grouped = {}
    for key, value in changes.items():
        grouped.setdefault("axial" if key.startswith("ax") else key, []).append(value)
    if not {"t1", "stir"}.issubset(grouped):
        return None
    q = np.stack([np.mean(z, axis=0) for z in grouped.values()])
    if not np.isfinite(q).all() or q.shape[1] != 3:
        raise ValueError("Invalid edge measurements")
    combined = 0.6 * q[:, 0] + 0.2 * (q[:, 1] + q[:, 2])
    return {
        "center_pp": float(q[:, 0].mean()),
        "depth_pp": float(q.mean()),
        "worst_pp": float(combined.min()),
        "votes": int((combined > 0).sum()),
        "score_pp": float(0.75 * combined.mean() + 0.25 * combined.min()),
    }


def select_one(details, series, key):
    rank = {}
    eligible = {"v8": 0.0}
    for tag, trial in details["trials"].items():
        r = summarize(differences(series, key, tag))
        rank[tag] = r
        if r is None or tag == "v8" or trial["roughness_pct"] > 4:
            continue
        # Discourage unstable gains and large movements when fit differences are small.
        value = r["score_pp"] - 0.20 * trial["mean_mm"]
        if r["center_pp"] > 0 and r["depth_pp"] > 0 and r["votes"] >= 2 and value > 0.025:
            eligible[tag] = value
    winner = max(sorted(eligible), key=eligible.get)
    return {"source": winner, "eligible_pp": eligible, "ranking": rank}


def choose(data, out):
    old, meta, models = pool(data, out)
    guide = planned(data)
    measured_rows = {}
    for name, image, reg in registered(data / "base", list(guide)):
        measured_rows[name] = measured(models, image, reg, guide[name], 0)
        print("Selection", name, len(measured_rows[name]), flush=True)
    if set(measured_rows) != set(guide):
        raise ValueError("Incomplete development input")
    choices = {k: select_one(detail, measured_rows, k) for k, detail in meta["details"].items()}
    core = read(old / "v7.npz")
    for key, row in choices.items():
        core[key] = models[row["source"]][key]
    # The V9 tools accept a signed, frozen recipe, so use the same envelope here.
    signature = save(out / "fusion.npz", core)
    write(
        out / "recipes.json",
        {"pool": verify_sidecar(out / "pool.json"), "models": {"fusion": signature}},
    )
    write(
        out / "selection.json",
        {
            "chosen": "fusion",
            "frozen": signature,
            "recipes": verify_sidecar(out / "recipes.json"),
            "choices": choices,
            "training": measured_rows,
            "slice_numbers": "odd, one-based",
            "depth_fractions": DEPTH,
        },
    )
    print({k: r["source"] for k, r in choices.items()}, flush=True)
    merged = read(old / "combined.npz")
    merged.update(core)
    save(out / "combined.npz", merged)


def validate(data, out):
    from compare9 import frozen

    previous = parent(data)
    selected = verified(out / "selection.json")
    subjects = {
        "v8": read(previous / "v7.npz"),
        "v9": read(data / "round9/hybrid.npz"),
        "v5": read(previous / "v5.npz"),
        "fusion": frozen(out),
    }
    for tag, path in [("v9", data / "round9/hybrid.npz"), ("v5", previous / "v5.npz")]:
        if verify_sidecar(path) != verified(out / "pool.json")["source_sha256"][tag]:
            raise ValueError("Comparison source changed")
    reserve = {}
    guide = planned(data)
    for name, image, reg in registered(data / "base", list(guide)):
        reserve[name] = measured(subjects, image, reg, guide[name], 1)
        for k, row in reserve[name].items():
            used = selected["training"][name].get(k, {}).get("slices", [])
            if set(used).intersection(row["slices"]):
                raise ValueError("Selection and validation overlap")
        print("Audit", name, len(reserve[name]), flush=True)
    if set(reserve) != set(guide):
        raise ValueError("Missing acquisition")
    summary = {}
    for tag in ("v8", "v9", "v5"):
        summary[tag] = {}
        for name, rows in reserve.items():
            summary[tag][name] = {}
            for family in ("vertebrae", "discs"):
                q = [
                    differences(reserve, k, "fusion", tag)[name] for k in rows if group(k) == family
                ]
                if q:
                    summary[tag][name][family] = {
                        "parts": len(q),
                        "pp": np.mean(q, axis=0).tolist(),
                    }
    policy = all(
        len(row) == 2 and all(min(d["pp"]) > 0 for d in row.values())
        for row in summary["v8"].values()
    )
    write(
        out / "validation.json",
        {
            "selection": verify_sidecar(out / "selection.json"),
            "series": reserve,
            "comparison": summary,
            "slice_numbers": "even, one-based",
            "decision": "review" if policy else "hold",
        },
    )
    print("Changes vs V8", summary["v8"], flush=True)


if __name__ == "__main__":
    {"select": choose, "audit": validate}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
