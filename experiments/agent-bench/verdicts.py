"""Does ``keep`` keep the better surface? One case, many recipes, each before the held-back slices.

    python verdicts.py <case folder> <out.jsonl>

Per recipe and structure: what the shown and the held-back slices say, what is kept, whether the
kept shape is the judged one, and the truth error of both. A gain in truth is a smaller error.
"""

from __future__ import annotations

import json
import sys
import time

from sweep import BETWEEN, WAYS
from truth import error, load_case, truth_surfaces

from trasluz.bench.recipe import Recipe
from trasluz.bench.session import MEASURED, Bench, Refused

EVERY = {k: v for k, v in BETWEEN.items() if v.get("between") == "every_series"}


def main() -> None:
    folder, out = sys.argv[1], sys.argv[2]
    case = load_case(folder)
    truth, bench = truth_surfaces(folder, case.home.image), Bench(case)
    first = {key: v[MEASURED].mesh for key, v in bench.variants.items()}
    off = {key: error(first[key], truth[key], first[key])["mean_mm"] for key in first}
    print("measured", {k: round(x, 3) for k, x in off.items()}, flush=True)
    for x in case.views[1:]:
        m = case.moved(x.id)
        print(x.id, f"registered: halves {m.disagreement_mm:.2f} mm apart, moved {m.shift_mm:.2f} mm", flush=True)
    with open(out, "w") as f:
        for name, choice in {**WAYS, **EVERY}.items():
            bench.build(sorted(first), name, Recipe(**choice))
            for key in sorted(first):
                v, clock = bench.variants[key][name], time.perf_counter()
                row = bench.row(key, v) | {"truth_mm": error(v.mesh, truth[key], first[key])["mean_mm"], "truth_measured_mm": off[key]}
                try:
                    said = bench.keep(key, name)
                    row |= {"keep": said, "seconds_to_keep": round(time.perf_counter() - clock, 1)}
                    row["truth_kept_mm"] = error(bench.result()[key], truth[key], first[key])["mean_mm"]
                    word = f"{said['on_held_back_slices']['counts_as']}, kept {said['kept']} {row['truth_kept_mm']:.3f}"
                except Refused as e:
                    row |= {"refused": e.said}
                    word = f"refused {e.said.get('reasons')}"
                f.write(json.dumps(row) + "\n")
                f.flush()
                print(f"{key[:10]:10} {name:20} truth {row['truth_mm']:.3f}  shown: {row['counts_as']}  held back: {word}", flush=True)
                # A sitting holds twelve variants of a structure; this list is longer.
                del bench.variants[key][name]


if __name__ == "__main__":
    main()
