"""Paired synthetic trial with a known scene. Writes claude-results/trial.json.

Every method sees the same simulated stacks. Two questions are scored apart.
`withheld` hides every third reference plane and compares its prediction with
the noise-free simulated plane. `lattice` uses every plane and compares the
estimated lattice with the scene, away from the border.
"""

import json
import platform
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import ortho_core as oc
import ortho_cross as ox
import ortho_phantom as ph
import scipy

HERE = Path(__file__).resolve().parent
SEEDS = tuple(range(2101, 2113))
PRIOR = {"scale": 0.08, "inner": 200, "tol": 1e-6}
KEEP = (0.1, 0.1, 1.0)
CONDITIONS = {
    "blobs": {},
    "blobs, conflict": {"conflict": 0.8},
    "sheets": {"sheets": 14},
    "sheets, conflict": {"sheets": 14, "conflict": 0.8},
}
METHODS = (
    "linear",
    "reference, isotropic",
    "reference, anisotropic",
    "fused, thermal noise",
    "fused, robust residuals",
    "fused, bars",
    "fused, bars, isotropic",
)


def blocks_for(small, grid, bars):
    reference = oc.observe(small[0], grid, degree=0)
    others = [oc.observe(s, grid) for s in small[1:]]
    if bars:
        for b, stack in zip(others, small[1:], strict=True):
            pairs = ox.bars(small[0], stack)
            b.coefficient, at_bars = ox.shading(pairs, stack)
            b.gain = np.clip(b.basis @ b.coefficient, 0.2, 5).astype("f")
            b.frozen = True
            world = b.index @ stack.affine[:3, :3].T + stack.affine[:3, 3]
            local = ox.disagreement(pairs, at_bars)(world) * b.gain
            b.sigma = np.sqrt(b.sigma**2 + local**2).astype("f")
    return [reference, *others]


def estimates(small, grid):
    start = oc.linear_start(small[0], grid)
    yield "linear", start
    alone = blocks_for(small[:1], grid, False)
    yield "reference, isotropic", oc.solve(alone, grid, start=start, **PRIOR).x
    yield "reference, anisotropic", oc.solve(alone, grid, start=start, axes=KEEP, **PRIOR).x
    options = {**PRIOR, "passes": 2, "start": start}
    yield (
        "fused, thermal noise",
        oc.reconstruct(blocks_for(small, grid, False), grid, axes=KEEP, **options).x,
    )
    yield (
        "fused, robust residuals",
        oc.reconstruct(
            blocks_for(small, grid, False), grid, axes=KEEP, robust=2.0, rounds=4, **options
        ).x,
    )
    yield "fused, bars", oc.reconstruct(blocks_for(small, grid, True), grid, axes=KEEP, **options).x
    yield "fused, bars, isotropic", oc.reconstruct(blocks_for(small, grid, True), grid, **options).x


def one(job):
    condition, seed = job
    truth, stacks = ph.session(seed, **CONDITIONS[condition])
    small = [oc.deinterpolate(s) for s in stacks]
    whole = oc.grid_on(small[0], (0, 0), np.array(small[0].data.shape[:2]) - 1, 5)
    index = np.stack(np.meshgrid(*[np.arange(s) for s in whole.shape], indexing="ij"), -1)
    exact = truth(index.reshape(-1, 3) @ whole.affine[:3, :3].T + whole.affine[:3, 3]).reshape(
        whole.shape
    )
    inner = (slice(4, -4), slice(4, -4), slice(7, -7))
    rows = {m: {} for m in METHODS}
    for method, x in estimates(small, whole):
        rows[method]["lattice"] = float(np.abs(x - exact)[inner].mean())
    # The same reference without noise is the target for withheld planes.
    clean = oc.deinterpolate(ph.acquire(truth, "sagittal", sigma=0.0, seed=seed, name="sag")[0])
    hide = list(range(1, small[0].data.shape[2] - 1, 3))
    masked = small[0].data.copy()
    masked[:, :, hide] = np.nan
    kept = [oc.Stack("sag", masked, small[0].affine, small[0].thickness), *small[1:]]
    target = oc.observe(
        oc.Stack("sag", clean.data, small[0].affine, small[0].thickness), whole, degree=0
    )
    rows_hidden = np.isin(target.index[:, 2], hide)
    for method, x in estimates(kept, whole):
        predicted = target.a[rows_hidden] @ x.ravel()
        rows[method]["withheld"] = float(np.abs(predicted - target.y[rows_hidden]).mean())
    return [{"condition": condition, "seed": seed, "method": m, **v} for m, v in rows.items()]


def interval(new, old, draws=20000):
    """Percent reduction of the mean with a percentile bootstrap over whole seeds."""
    new, old = np.asarray(new), np.asarray(old)
    pick = np.random.default_rng(0).integers(0, len(new), (draws, len(new)))
    ratio = 100 * (1 - new[pick].mean(axis=1) / old[pick].mean(axis=1))
    return [
        float(100 * (1 - new.mean() / old.mean())),
        *map(float, np.percentile(ratio, [2.5, 97.5])),
    ]


def main(out, workers=4):
    jobs = [(c, s) for c in CONDITIONS for s in SEEDS]
    rows = []
    with Pool(workers) as pool:
        for part in pool.imap(one, jobs):
            rows += part
            print(
                part[0]["condition"],
                part[0]["seed"],
                {r["method"]: round(r["withheld"], 5) for r in part},
                flush=True,
            )
    summary = {}
    pairs = (
        ("reference, anisotropic", "reference, isotropic"),
        ("fused, bars", "linear"),
        ("fused, bars", "fused, thermal noise"),
        ("fused, bars", "fused, robust residuals"),
        ("fused, bars", "fused, bars, isotropic"),
    )
    for condition in CONDITIONS:
        table = {
            m: [r for r in rows if r["condition"] == condition and r["method"] == m]
            for m in METHODS
        }
        summary[condition] = {
            score: {
                "mean": {m: float(np.mean([r[score] for r in table[m]])) for m in METHODS},
                "reduction_percent": {
                    f"{new} vs {old}": interval(
                        [r[score] for r in table[new]], [r[score] for r in table[old]]
                    )
                    for new, old in pairs
                },
            }
            for score in ("withheld", "lattice")
        }
    record = {
        "seeds": list(SEEDS),
        "units": "fraction of the simulated contrast range",
        "environment": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "summary": summary,
        "rows": rows,
        "clinical_validation": False,
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else HERE / "claude-results" / "trial.json")
