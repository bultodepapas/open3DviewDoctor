"""Paired replay with and without the transverse moment veto on unseen seeds."""

import hashlib
import json
import platform
from collections import Counter
from functools import partial
from pathlib import Path

import nerve_path
import nerve_phantom as phantom
import numpy as np
import scipy

SEEDS = range(95101, 95165)


def benchmark():
    result = {}
    for case in phantom.CASES + phantom.CHALLENGE:
        result[case] = {}
        for method in ("previous", "profile", "combined"):
            solver = partial(
                nerve_path.refine, profile=method != "previous", direction=method == "combined"
            )
            rows = [phantom.score(seed, case, solver) for seed in SEEDS]
            error = np.array([r["refined"] for r in rows])
            prior = np.array([r["prior"] for r in rows])
            result[case][method] = {
                "prior": float(prior.mean()),
                "refined": float(error.mean()),
                "better": int(np.sum(error < prior - 1e-9)),
                "worse": int(np.sum(error > prior + 1e-9)),
                "unchanged": sum(r["max_move"] <= 1e-9 for r in rows),
                "band_moved": sum(r["band_max_move"] > 1e-9 for r in rows),
                "rejected": sum(r["rejected"] is not None for r in rows),
                "reasons": dict(Counter(r["reason"] for r in rows)),
            }
    return {
        "scope": "Synthetic mean point error in mm at fixed indices. Abstentions keep the prior.",
        "seeds": [SEEDS.start, SEEDS.stop - 1],
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(nerve_path.__file__), Path(phantom.__file__))
        },
        "environment": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "cases": result,
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), allow_nan=False, indent=2))
