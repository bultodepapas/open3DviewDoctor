"""Freeze the human-readable decision before any audit-only sequence is scored."""

import os
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean

from panel import VIEWS, deck
from propose import OPTIONS, read_options
from reference import (
    CORE,
    DISCS,
    FIT,
    TEST,
    check,
    document,
    inventory,
    load_views,
    put,
    save,
    sealed,
    surfaces,
)

from trasluz.bench.judge import read_slices

EVIDENCE = (
    "decisions.json",
    "gold-audit.json",
    "fit-check.json",
    "fields.json",
    "disc-keys.json",
    *(k + "/result.json" for k in VIEWS),
)


def series(models, out, volumes, split):
    result = {}
    views = load_views(out, volumes, FIT if split == "fit" else TEST)
    for key, (view, pose) in views.items():
        rows = {}
        for i, part in enumerate(DISCS):
            if key.startswith(("ax", "fit")) and i != int(key[-1]):
                continue
            offsets = (0,) if split == "fit" else (-0.25, 0, 0.25)
            values = {
                str(h): {
                    name: {
                        s: 100 * r.net
                        for s, r in read_slices(
                            view, parts[part], pose, height=h * view.thickness / view.interval_mm
                        ).items()
                    }
                    for name, parts in models.items()
                }
                for h in offsets
            }
            common = sorted(set.intersection(*(set(row) for row in values["0"].values())))
            shared = sorted(
                set.intersection(*(set(r) for col in values.values() for r in col.values()))
            )

            def means(d, keys):
                return {k: fmean(row[s] for s in keys) for k, row in d.items()} if keys else {}

            rows[part] = {
                "scores": values,
                "common": common,
                "means": means(values["0"], common),
                "depth_common": shared,
                "sensitivity": {h: means(d, shared) for h, d in values.items()},
            }
        print(key, len(rows), flush=True)
        result[key] = rows
    return result


def choose(votes, scores):
    """Prefer multi-reader support, reject large paired regressions. Keep ties unchanged."""
    baseline = scores["original"]
    counts = Counter(v for v in votes if v is not None)
    if not counts:
        return "original", "Unresolved across panels"
    possible = [k for k in counts if scores[k] >= baseline - 2.0]
    if not possible:
        return "original", "Insufficient image support"
    best = max(possible, key=lambda k: (counts[k], scores[k]))
    if any(k != best and (counts[k], scores[k]) == (counts[best], scores[best]) for k in possible):
        return "original", "Unresolved difference"
    if counts[best] >= 2:
        return best, "At least two matching ballots and no material loss on the fit set"
    if scores[best] > baseline + 2 and counts[best] == 1:
        return best, "Split ballots, local fit advantage. Treat as uncertain"
    return "original", "Unresolved difference"


def decisions_for(out):
    fit = document(out / "fit-check.json")
    votes = {}
    for k in VIEWS:
        folder = out / k
        ballot = document(folder / "result.json")
        for f, digest in ballot["inputs"].items():
            if Path(f).name != f or sealed(folder / f) != digest:
                raise ValueError("Ballot changed")
        sheets = document(folder / "sheet.json")
        for f, digest in sheets["files"].items():
            if Path(f).name != f or sealed(folder / f) != digest:
                raise ValueError("Panel changed")
        for choice, digest in sheets["models"].items():
            if digest != sealed(out / (("assembly" if choice == "original" else choice) + ".npz")):
                raise ValueError("Ballot source changed")
        votes[k] = [deck(k, i).get(code) for i, code in enumerate(ballot["votes"])]
        if votes[k] != ballot["decoded"]:
            raise ValueError("Ballot mismatch")
    decisions = {}
    for i, key in enumerate(DISCS):
        ratings = [x[key]["means"] for x in fit.values() if x.get(key, {}).get("means")]
        if len(ratings) < 2:
            raise ValueError("Insufficient views")
        scores = {c: fmean(r[c] for r in ratings) for c in OPTIONS}
        ballot = [votes[k][i] for k in VIEWS]
        selected, reason = choose(ballot, scores)
        decisions[key] = {"votes": ballot, "scores": scores, "selected": selected, "reason": reason}
    return decisions


def freeze(out):
    guide = check(out)
    source = sealed(out / "parent.json")
    trials = read_options(out)
    decisions = decisions_for(out)
    final = trials["original"].copy()
    for key, decision in decisions.items():
        final[key] = trials[decision["selected"]][key]
        print(key, decision["votes"], decision["selected"], flush=True)
    put(out / "decisions.json", decisions)
    report = inventory(out, final)
    put(out / "gold-audit.json", report)
    if not report["passed"]:
        raise ValueError("Conflicting final")
    digest = save(out / "gold.npz", final)
    put(out / "disc-keys.json", list(DISCS))
    notes = {
        k: f"{d['selected'].title()} / {d['reason']}. Boundaries remain provisional."
        for k, d in decisions.items()
    }
    put(
        out / "gold.json",
        {
            "source": source,
            "assembly": digest,
            "volume": document(out / "registration.json")["stacks"]["source"]["hash"],
            "changed": [k for k, d in decisions.items() if d["selected"] != "original"],
            "core": list(CORE),
            "context": [k for k in guide["parts"] if k not in CORE],
            "review": notes,
            "ballots": list(VIEWS),
            "basis": {k: sealed(out / k) for k in EVIDENCE},
            "fit": FIT,
            "audit": TEST,
        },
    )


SECOND_BASIS = (
    "choice.json",
    "prior.json",
    "previous-release.json",
    "gold-audit.json",
    "marks.json",
    "disc-keys.json",
)


def frozen(out):
    guide = check(out)
    info = document(out / "gold.json")
    second = info.get("edition") in ("GOLD 02", "GOLD 03")
    if second:
        prev = document(out / "prior.json")
        release = document(out / "previous-release.json")
        if (
            info["prior"] != sealed(out / "prior.npz")
            or info["prior"] != prev["assembly"]
            or release["files"]["gold.json"] != sealed(out / "prior.json")
            or info["volume"] != prev["volume"]
            or info["source"] != prev["source"]
            or info["assembly"] != document(out / "choice.json")["assembly"]
            or info["marks"] != sealed(out / "marks.json")
            or document(out / "marks.json")["inputs"]["gold.npz"] != info["assembly"]
        ):
            raise ValueError("Stale comparison")
        if info["edition"] == "GOLD 03":
            c = document(out / "choice.json")
            if (
                prev.get("edition") != "GOLD 02"
                or release["files"]["gold.npz"] != info["prior"]
                or c["prior"] != info["prior"]
                or not c["retrospective"]
                or c["check"] != sealed(out / "gold-audit.json")
                or set(c["records"]) != set(DISCS)
                or set(info["changed"]) != {k for k, v in c["variants"].items() if v != "prior"}
                or any(c["records"][k] != sealed(out / ("band-" + k + ".json")) for k in DISCS)
            ):
                raise ValueError("Stale peripheral review")
    if (
        info["source"] != sealed(out / "parent.json")
        or info["assembly"] != sealed(out / "gold.npz")
        or info["core"] != list(CORE)
        or info["context"] != [k for k in guide["parts"] if k not in CORE]
        or set(info["basis"]) != set(SECOND_BASIS if second else EVIDENCE)
        or any(sealed(out / n) != v for n, v in info["basis"].items())
        or not document(out / "gold-audit.json")["passed"]
    ):
        raise ValueError("Changed reference")
    return info


if __name__ == "__main__":
    os.umask(0o077)
    out, volumes = map(Path, sys.argv[1:3])
    mode = sys.argv[3]
    if mode == "freeze":
        freeze(out)
    elif mode == "fit":
        check(out)
        put(out / "fit-check.json", series(read_options(out), out, volumes, mode))
    elif mode == "test":
        frozen(out)
        models = {k: surfaces(out / (k + ".npz")) for k in ("assembly", "gold")}
        put(out / "test-check.json", series(models, out, volumes, mode))
    else:
        raise ValueError("Unknown stage")
