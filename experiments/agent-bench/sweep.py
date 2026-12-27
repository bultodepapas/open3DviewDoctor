"""Do the witnesses of the bench follow the truth? One case, many recipes.

    python sweep.py <case folder> <out.jsonl> [between]
"""

from __future__ import annotations

import json
import sys
import time

from truth import error, load_case, truth_surfaces

from trasluz.bench.recipe import Recipe
from trasluz.bench.session import MEASURED, Bench

WAYS = {
    "trace": {},
    "trace-reach0.75": {"reach_mm": 0.75},
    "trace-reach2.5": {"reach_mm": 2.5},
    "trace-strong": {"image_weight": 8.0, "stay_weight": 1.0},
    "trace-blur2": {"blur_px": 2.0},
    "model+v2": {"outline": "model", "views": ["v2"]},
    "model+v2+v3": {"outline": "model", "views": ["v2", "v3"]},
    "trace+v2": {"views": ["v2"]},
    "trace+v3": {"views": ["v3"]},
    "trace+v2+v3": {"views": ["v2", "v3"]},
    "trace-strong+v2+v3": {"image_weight": 8.0, "stay_weight": 1.0, "views": ["v2", "v3"]},
}
#: The two ways of letting other series in, side by side.
BETWEEN = {
    "trace": {},
    "home-first+v2": {"views": ["v2"]},
    "home-first+v3": {"views": ["v3"]},
    "home-first+v2+v3": {"views": ["v2", "v3"]},
    "every+v2": {"views": ["v2"], "between": "every_series"},
    "every+v3": {"views": ["v3"], "between": "every_series"},
    "every+v2+v3": {"views": ["v2", "v3"], "between": "every_series"},
    "model-every+v2+v3": {"outline": "model", "views": ["v2", "v3"], "between": "every_series"},
}


def main() -> None:
    folder, out = sys.argv[1], sys.argv[2]
    ways = BETWEEN if sys.argv[3:] == ["between"] else WAYS
    case = load_case(folder)
    bench = Bench(case)
    truth = truth_surfaces(folder, case.home.image)
    keys = sorted(bench.variants)
    with open(out, "w") as f:
        for name, choice in {MEASURED: None, **ways}.items():
            clock = time.perf_counter()
            if choice is not None:
                bench.build(keys, name, Recipe(**choice))
            for key in keys:
                v = bench.variants[key][name]
                row = bench.row(key, v) | {"seconds": round(time.perf_counter() - clock, 1)}
                row |= error(v.mesh, truth[key], bench.variants[key][MEASURED].mesh)
                f.write(json.dumps(row) + "\n")
                f.flush()
                w = {x["view"]: round(x["on_edge"] - x["by_chance"], 3) for x in row["witnesses"]}
                print(f"{key[:10]:10} {name:22} truth {row['mean_mm']:.3f} {row['p95_mm']:.3f}  edges {w}  "
                      f"between {row['between_slices_mm']}  {row['counts_as']} {row['cannot_be_kept']}", flush=True)


if __name__ == "__main__":
    main()
