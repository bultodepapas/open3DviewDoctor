"""Retrospective agreement across two parity groups and two contrast families."""

import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from outlines import METHODS
from rim_pairs import candidates

# isort: split
from interfaces import caps
from reference import BONES, CORE, DISCS, check, document, inventory, put, save, sealed
from rescan import TARGETS, previous

# isort: split
from contacts14 import seed


def choose(groups, series):
    """Require improvement in both edge groups, and in the T2 and T1/STIR bands."""
    choices = {"prior": 0.0}
    for t in METHODS:
        if t == "prior":
            continue
        if len(groups) != 2 or not all(r.get("mean") and r["pairs"] >= 5 for r in groups):
            continue
        edge = [r["mean"][t] - r["mean"]["prior"] for r in groups]
        gains = []
        for names in (
            ("source", "cross", "ax3", "ax4", "ax5"),
            ("t1", "stir", "fit3", "fit4", "fit5"),
        ):
            part = [r["mean"]["prior"] - r["mean"][t] for k, r in series.items() if k in names]
            if len(part) >= 2:
                gains.append(fmean(part))
        if min(edge) > 0.1 and len(gains) == 2 and min(gains) > 0:
            choices[t] = fmean(edge)
    return max(choices, key=choices.get)


def decision(out, k):
    path = out / ("band-" + k + ".json")
    band = document(path)
    edge = out / ("edges-" + k + ".json")
    if band["trials"] != sealed(out / (k + "-trials.json")) or band["edges"] != sealed(edge):
        raise ValueError("Trials or edge scores changed")
    return choose(document(edge), band["series"]), sealed(path)


def assemble(out):
    original = previous(out)
    final = original.copy()
    chosen = {}
    records = {}
    changes = {}
    actions = dict.fromkeys(TARGETS, "prior")
    for i, k in enumerate(DISCS):
        chosen[k], records[k] = decision(out, k)
        final[k] = candidates(out, k, original[k])[chosen[k]]
        if chosen[k] != "prior":
            actions[k] = "rim"
        changes[k] = caps(original[k], final[k], tuple(original[x] for x in BONES[i : i + 2]))
        print(k, chosen[k], flush=True)
    seed(out / "prior-check.json")
    report = inventory(out, final)
    if not report["passed"]:
        raise ValueError(report["failures"])
    digest = save(out / "gold.npz", final)
    put(out / "disc-keys.json", list(DISCS))
    put(out / "interfaces.json", {"parts": changes, "assembly": digest})
    put(
        out / "choice.json",
        {
            "models": actions,
            "variants": chosen,
            "records": records,
            "retrospective": True,
            "assembly": digest,
            "check": put(out / "gold-audit.json", report),
            "prior": sealed(out / "prior.npz"),
        },
    )


def manifest(out):
    from decide_gold import SECOND_BASIS

    guide = check(out)
    base = document(out / "prior.json")
    c = document(out / "choice.json")
    if c["assembly"] != sealed(out / "gold.npz") or c["check"] != sealed(out / "gold-audit.json"):
        raise ValueError("Changed assembly")
    for k in DISCS:
        if decision(out, k) != (c["variants"][k], c["records"][k]):
            raise ValueError("Stale decisions")
    put(
        out / "gold.json",
        {
            "edition": "GOLD 03",
            "source": base["source"],
            "volume": base["volume"],
            "assembly": c["assembly"],
            "prior": c["prior"],
            "marks": sealed(out / "marks.json"),
            "changed": [k for k, v in c["models"].items() if v != "prior"],
            "core": list(CORE),
            "context": [k for k in guide["parts"] if k not in CORE],
            "review": {
                k: (
                    "Local peripheral adjustment. Outer boundary uncertain."
                    if v == "rim"
                    else "Retained from GOLD 02."
                )
                for k, v in c["models"].items()
            },
            "basis": {n: sealed(out / n) for n in SECOND_BASIS},
        },
    )


def release(old, out):
    from edition3 import seal
    from reference import surfaces

    prior = previous(out)
    final = surfaces(out / "gold.npz")
    choice = document(out / "choice.json")
    for k, m in final.items():
        expected = prior[k]
        if k in DISCS:
            selection, record = decision(out, k)
            if selection != choice["variants"][k] or record != choice["records"][k]:
                raise ValueError("Stale decision")
            expected = candidates(out, k, expected)[selection]
        if not np.array_equal(m.points, expected.points) or not np.array_equal(
            m.triangles, expected.triangles
        ):
            raise ValueError("Unreviewed change")
    print(seal(old, out))


if __name__ == "__main__":
    {"assemble": assemble, "manifest": manifest, "release": release}[sys.argv[1]](
        *map(Path, sys.argv[2:])
    )
