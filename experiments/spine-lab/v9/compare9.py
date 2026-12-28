"""Compare matched native sections. Selection uses sagittal T1 before the reserve is opened."""

import sys
from pathlib import Path

import numpy as np
from fit9 import METHODS, TARGETS, group, parent, read, save, verified, verify_sidecar, write
from refine import registered
from stress import POSES, contrasts
from stress import measure as discs
from trial import measure as vertebrae


def score(models, image, reg):
    """Adapt the older matched-plane contract. Its internal reference slot is called v5."""
    if "v8" not in models or "v5" in models:
        raise ValueError("Expected a frozen V8 reference")
    subjects = {"v5": models["v8"], **{k: v for k, v in models.items() if k != "v8"}}
    output = {}
    for family, engine in zip(TARGETS, (vertebrae, discs), strict=True):
        rows = engine(subjects, image, reg)
        stats = contrasts(rows)
        brief = {}
        for tag, q in stats.items():
            brief["v8" if tag == "v5" else tag] = {
                "edge_margin": q["advantage"],
                "change": q["delta_vs_v5"],
            }
        for row in rows.values():
            metrics = row["metrics"]
            metrics["v8"] = metrics.pop("v5")
        output[family] = {"summary": brief, "matched": rows}
    return output


def ranking(rows, stats, keys):
    """Equal weight for both families and nominal vs least favorable registration."""
    if not all(
        {k for k in keys if group(k) == family} == set(rows[family]["matched"])
        for family in TARGETS
    ):
        raise ValueError("Missing T1 coverage")
    scores = {}
    for tag, records in stats.items():
        if max(v["roughness_pct"] for v in records.values()) > 4 or set(records) != set(keys):
            continue
        changes = [rows[f]["summary"][tag]["change"] for f in TARGETS]
        scores[tag] = float(np.mean([(c["low"] + c["nominal"]) / 2 for c in changes])) * 100
    if not scores or not np.isfinite(list(scores.values())).all():
        raise ValueError("No eligible candidate")
    return scores


def select(data, out):
    earlier = parent(data)
    info = verified(out / "recipes.json")
    if info["baseline"] != verify_sidecar(earlier / "v7.npz") or set(info["models"]) != set(
        METHODS
    ):
        raise ValueError("Changed cohort")
    subjects = {"v8": read(earlier / "v7.npz")}
    for name, digest in info["models"].items():
        path = out / (name + ".npz")
        if verify_sidecar(path) != digest:
            raise ValueError("Stale alternative")
        subjects[name] = read(path)
    keys = [k for k in subjects["v8"] if group(k) in TARGETS]
    ((_, image, reg),) = registered(data / "base", ["t1"])
    scores = score(subjects, image, reg)
    rank = ranking(scores, info["stats"], keys)
    chosen = max(sorted(rank), key=rank.get)
    write(
        out / "selection.json",
        {
            "recipes": verify_sidecar(out / "recipes.json"),
            "t1": scores,
            "poses_lps_mm": POSES.tolist(),
            "ranking_pp": rank,
            "chosen": chosen,
            "frozen": info["models"][chosen],
        },
    )
    merged = read(earlier / "combined.npz")
    for k, mesh in subjects[chosen].items():
        ref = merged[k]
        if not np.array_equal(mesh.triangles, ref.triangles) or (
            k not in keys and not np.array_equal(mesh.points, ref.points)
        ):
            raise ValueError("Unexpected topology or change to protected object")
        merged[k] = mesh
    save(out / "combined.npz", merged)
    print(chosen, rank, flush=True)


def decision(results, required):
    if set(results) != set(required) or "stir" not in results or len(required) < 2:
        return "hold"
    for families in results.values():
        for family in TARGETS:
            row = families[family]["summary"].get("v9")
            if not row or not (row["change"]["low"] > 0 and row["edge_margin"]["low"] > 0):
                return "hold"
    return "review"


def frozen(out):
    chosen = verified(out / "selection.json")
    path = out / (chosen["chosen"] + ".npz")
    if chosen["recipes"] != verify_sidecar(out / "recipes.json") or chosen[
        "frozen"
    ] != verify_sidecar(path):
        raise ValueError("Previous selection changed")
    return read(path)


def evaluate(data, out):
    previous = parent(data)
    models = {"v8": read(previous / "v7.npz"), "v9": frozen(out)}
    required = {
        r["key"] for r in verified(previous / "planes.json") if r["key"].startswith("ax")
    } | {"stir"}
    scores = {}
    for name, image, reg in registered(data / "base", sorted(required)):
        scores[name] = score(models, image, reg)
        print(
            name,
            {
                g: round(v["summary"]["v9"]["change"]["nominal"] * 100, 4) if v["summary"] else None
                for g, v in scores[name].items()
            },
            flush=True,
        )
    write(
        out / "validation.json",
        {
            "selection": verify_sidecar(out / "selection.json"),
            "decision": decision(scores, required),
            "series": scores,
        },
    )


if __name__ == "__main__":
    {"select": select, "evaluate": evaluate}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
