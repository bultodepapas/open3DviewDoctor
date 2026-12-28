"""What the judges chose against what was truly closer.

    python report.py <folder of run_subjects.py> --cases ... [--starts spine ts] [--sweep] [--out tables.json]

A person is the unit. ``gain`` is the reference's mean distance to the truth minus the candidate's, in mm:
positive is closer. Counts are of structures; the last columns are of persons.
"""

from __future__ import annotations

import argparse
import itertools
import json
from dataclasses import replace
from pathlib import Path

import _paths  # noqa: F401
import numpy as np
from choose10 import differences
from makers import TRAPS
from measures import REFERENCE, SHELLS_MM
from rules import JUDGES, Frozen, Person
from scipy.stats import binomtest, spearmanr

CLASSES = ("vertebrae", "discs", "canal")
WORSE_MM = 0.05


def gains(person: Person, key: str) -> dict[str, float]:
    tags = person.structures[key]["tags"]
    base = tags[REFERENCE]["truth"]["mean"]
    return {t: base - r["truth"]["mean"] for t, r in tags.items()}


def noise(people: list[Person], klass: str) -> float:
    """Twice the standard error of a gain, from four separate sets of points per structure (RMS over all)."""
    square = []
    for p in people:
        for row in p.structures.values():
            if row["group"] != klass or "truth" not in row["tags"][REFERENCE]:
                continue
            base = np.array(row["tags"][REFERENCE]["truth"]["parts"])
            square += [np.var(base - r["truth"]["parts"], ddof=1) / len(base)
                       for t, r in row["tags"].items() if t != REFERENCE]  # fmt: skip
    return 2 * float(np.sqrt(np.mean(square))) if square else float("nan")


def judged(person: Person, klass: str):
    return [k for k, r in person.structures.items() if r["group"] == klass and "truth" in r["tags"][REFERENCE]]


def without(margin_and_choice, dropped):
    return margin_and_choice if margin_and_choice[0] not in dropped else (REFERENCE, margin_and_choice[1])


def interval(values, seed=0) -> tuple[float, float]:
    values = np.array(values)
    means = values[np.random.default_rng(seed).integers(0, len(values), (5000, len(values)))].mean(1)
    return tuple(np.percentile(means, [2.5, 97.5]).round(4).tolist())


def table(people: list[Person], klass: str, noises: float, judge) -> dict:
    """``judge``: a function of rules.JUDGES, or "oracle"."""
    rows, persons, ranks, traps = [], [], [], 0
    for p in people:
        mine, pairs = [], []
        for key in judged(p, klass):
            gain = gains(p, key)
            if judge == "oracle":
                chosen, margin = max((t for t in gain if t not in TRAPS), key=gain.get), {}
            else:
                chosen, margin = judge(p, key)
            traps += chosen in TRAPS
            mine.append((key, chosen, gain[chosen]))
            pairs += [(m, gain[t]) for t, m in margin.items() if m is not None and np.isfinite(m)]
        if not mine:
            continue
        rows += [(p.said["case"], *r) for r in mine]
        persons.append(float(np.mean([r[2] for r in mine])))
        if len(pairs) >= 5 and len({a for a, _ in pairs}) > 1:
            ranks.append(float(spearmanr(*zip(*pairs, strict=True))[0]))
    changed = [r for r in rows if r[2] != REFERENCE]
    g = np.array([r[3] for r in changed])
    up, down = sum(x > 1e-9 for x in persons), sum(x < -1e-9 for x in persons)
    chosen = {}
    for r in changed:
        chosen[r[2]] = chosen.get(r[2], 0) + 1
    return {
        "structures": len(rows), "changed": len(changed), "better": int((g > noises).sum()),
        "within noise": int((abs(g) <= noises).sum()), "slightly worse": int(((g < -noises) & (g >= -WORSE_MM)).sum()),
        "worse": int((g < -WORSE_MM).sum()), "mean of changed": float(g.mean()) if len(g) else 0.0,
        "worst": float(g.min()) if len(g) else 0.0, "mean of all": float(np.mean([r[3] for r in rows])) if rows else 0.0,
        "traps": traps, "chosen": chosen, "persons": len(persons), "persons better": up, "persons worse": down,
        "sign p": float(binomtest(up, up + down).pvalue) if up + down else 1.0,
        "persons mean": float(np.mean(persons)) if persons else 0.0,
        "interval": interval(persons) if persons else (0, 0),
        "rank": float(np.median(ranks)) if ranks else None, "ranks": [round(r, 2) for r in ranks],
        "by person": [round(x, 3) for x in persons],
    }  # fmt: skip


def line(name: str, r: dict) -> str:
    rank = "  -  " if r["rank"] is None else f"{r['rank']:5.2f}"
    return (
        f"{name:10s} {r['changed']:3d}/{r['structures']:<3d} {r['better']:4d} {r['within noise']:4d} "
        f"{r['slightly worse']:4d} {r['worse']:4d}  {r['mean of changed']:+.3f} {r['worst']:+.3f} {r['mean of all']:+.3f} "
        f"trap {r['traps']:2d} rank {rank} persons +{r['persons better']}/-{r['persons worse']} p {r['sign p']:.2f} "
        f"[{r['interval'][0]:+.3f} {r['interval'][1]:+.3f}] {r['chosen']}"
    )


HEAD = "judge      changed  better noise slight worse  mean/changed worst mean/all"


def candidates(people: list[Person], klass: str) -> None:
    """Each candidate by itself, had it been taken everywhere."""
    tags = dict.fromkeys(t for p in people for k in judged(p, klass) for t in p.structures[k]["tags"])
    for t in tags:
        rows = [(p, k) for p in people for k in judged(p, klass) if t in p.structures[k]["tags"]]
        facts = [p.structures[k]["tags"][t] for p, k in rows]
        base = [p.structures[k]["tags"][REFERENCE] for p, k in rows]
        g = np.array([b["truth"]["mean"] - f["truth"]["mean"] for b, f in zip(base, facts, strict=True)])
        by = [np.mean([gains(p, k)[t] for q, k in rows if q is p]) for p in people if any(q is p for q, _ in rows)]

        def mean(name, facts=facts):
            return np.mean([f["truth"][name] for f in facts])

        hidden = [1 - f["hidden"][0] / b["hidden"][0] for f, b in zip(facts, base, strict=True)
                  if f.get("hidden") and b.get("hidden")]  # fmt: skip
        print(f"  {t:12s} n {len(g):3d} mean {mean('mean'):.3f} p95 {mean('p95'):.3f} max {mean('max'):.2f} "
              f"outward {mean('outward'):+.3f} covered {mean('covered'):.3f} whole {mean('whole'):.3f} gain {g.mean():+.3f} "
              f"[{g.min():+.3f} {g.max():+.3f}] better {np.mean(g > 0):.2f} persons {sum(x > 0 for x in by)}/{len(by)} "
              f"moved {np.mean([f['moved_mean'] for f in facts]):.3f} rough {np.mean([f['roughness_pct'] for f in facts]):+.0f}% "
              f"hidden {np.mean(hidden) if hidden else np.nan:+.2f} "
              f"overlap {np.sum([f['overlap']['corners'] for f in facts])} "
              f"deepest {max(f['overlap']['deepest_mm'] for f in facts):.2f}")  # fmt: skip


def single(people: list[Person], klass: str, noises: float) -> dict:
    """Each measure on each series by itself, even slices and odd together: rank correlation with the true gain
    within a person (median), and how often its sign is right for candidates that differ from the reference by
    more than noise. Traps are left out: any measure finds a surface that is 1 mm off."""
    seen: dict[str, tuple[list, list]] = {}
    for p in people:
        rows: dict[str, list] = {}
        for key in judged(p, klass):
            gain = {t: g for t, g in gains(p, key).items() if t not in TRAPS and t != REFERENCE}

            def add(name, tag, value, gain=gain, rows=rows):
                if tag in gain and value is not None and np.isfinite(value):
                    rows.setdefault(name, []).append((value, gain[tag]))

            for slot in ("t1", "stir", "ax1"):
                for name, series in (("v10", p.v10_series), ("owned", p.owned_series)):
                    both = [series(i).get(slot, {}).get(key) for i in (0, 1)]
                    if None in both:
                        continue
                    for t in gain:
                        if all(t in b["values"] for b in both):
                            add(f"{name} {slot}", t, np.mean([differences({"x": {key: b}}, key, t)["x"][0] for b in both]))
                one = Person({**p.said, "raw": {**p.said["raw"], "signed": {slot: p.said["raw"]["signed"].get(slot, {})}}}, p.rule)
                halves = [one.region_rise(key, i, 1) for i in (0, 1)]
                for t in gain:
                    if t in halves[0] and t in halves[1]:
                        add(f"region {slot}", t, (halves[0][t] + halves[1][t]) / 2)
            for slot in ("home", "t1", "stir", "ax1"):
                for t, v in p.edge(key, slot)[1].items():
                    add(f"edge {slot}", t, v)
            for t, v in p.j4(key)[1].items():
                add("hidden", t, v)
        for name, pairs in rows.items():
            ranks, signs = seen.setdefault(name, ([], []))
            if len(pairs) >= 5 and len({a for a, _ in pairs}) > 1:
                ranks.append(float(spearmanr(*zip(*pairs, strict=True))[0]))
            signs += [(v > 0) == (g > 0) for v, g in pairs if abs(g) > noises and v != 0]
    return {n: {"rank": float(np.median(r)) if r else None, "persons": len(r), "positive": sum(x > 0 for x in r),
                "sign right": float(np.mean(s)) if s else None, "pairs": len(s)} for n, (r, s) in sorted(seen.items())}  # fmt: skip


def audits(people: list[Person], noises: dict[str, float], dropped=()) -> None:
    """How often the second half of the slices agrees with a selection that the truth calls wrong."""
    for name, choose, series in (
        ("J1", Person.j1, Person.v10_series), ("J2", Person.j2, Person.v10_series), ("J7", Person.j7, Person.owned_series),
    ):  # fmt: skip
        for klass in CLASSES:
            seen = {"better": [], "worse": [], "noise": []}
            for p in people:
                other = series(p, 1)
                for key in judged(p, klass):
                    chosen, _ = choose(p, key)
                    if chosen == REFERENCE or chosen in dropped:
                        continue
                    agrees = p.audit(key, chosen, other)
                    gain = gains(p, key)[chosen]
                    kind = "better" if gain > noises[klass] else "worse" if gain < -noises[klass] else "noise"
                    if agrees is not None:
                        seen[kind].append(agrees)
            print(f"  audit {name} {klass:9s} " + "  ".join(f"{k}: agrees {sum(v)} of {len(v)}" for k, v in seen.items()))
        held = []
        for p in people:
            chosen = {k: choose(p, k)[0] for k in p.structures}
            chosen = {k: REFERENCE if c in dropped else c for k, c in chosen.items()}
            if p.said["start"] == "spine":
                g = np.mean([gains(p, k)[chosen[k]] for k in p.structures if "truth" in p.structures[k]["tags"][REFERENCE]
                             and p.structures[k]["group"] != "canal"])  # fmt: skip
                held.append((p.said["case"], "hold" if p.hold(chosen, series(p, 1)) else "review", round(float(g), 3)))
        print(f"  whole-assembly audit {name} as coded (case, decision, true gain):", held)


def sweep(groups: dict[str, list[Person]], noises) -> None:
    """Development only: what each threshold would do."""
    def show(name, rule, method):
        for start, people in groups.items():
            for klass in CLASSES:
                if start == "ts" and klass != "vertebrae":
                    continue
                people = [replace(p, rule=rule) for p in people]
                print(f"{start:5s} {klass:9s} {line(name, table(people, klass, noises[klass], method))}")

    for k in (0.0, 0.25, 0.5, 1.0, 1.5):
        show(f"J7 k{k}", replace(Frozen(), kappa=k), Person.j7)
    for d, m, k in itertools.product(SHELLS_MM, (0.0, 0.002, 0.005, 0.01, 0.02), (0.0, 0.5, 1.0)):
        show(f"J8 {d} {m} {k}", replace(Frozen(), shell=d, region_margin=m, kappa=k), Person.j8)
    for v in (0.025, 1, 2, 3, 5, 8, 12):
        show(f"J2 {v}", replace(Frozen(), j2_pp=v), Person.j2)
    for v in (0.0, 0.02, 0.05, 0.1):
        show(f"J3 {v}", replace(Frozen(), edge_margin=v), Person.j3)
        show(f"J5 {v}", replace(Frozen(), edge_margin=v), Person.j5)
    for v in (0.0, 0.05, 0.1, 0.2):
        show(f"J4 {v}", replace(Frozen(), hidden_margin=v), Person.j4)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("runs", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--starts", nargs="+", default=["spine", "ts"])
    p.add_argument("--sweep", action="store_true")
    p.add_argument("--no-traps", action="store_true", help="a judge that takes a trap keeps the reference instead")
    p.add_argument("--noise", type=float, nargs=3, help="mm, for vertebrae, discs, canal; else measured here")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    groups = {}
    for s in a.starts:
        files = [a.runs / f"{c}-{s}.json" for c in a.cases]
        groups[s] = [Person(json.loads(f.read_text())) for f in files if f.exists()]
    everyone = [x for v in groups.values() for x in v]
    noises = dict(zip(CLASSES, a.noise, strict=True)) if a.noise else {k: noise(everyone, k) for k in CLASSES}
    print("noise (mm)", {k: round(v, 4) for k, v in noises.items()})
    if a.sweep:
        sweep(groups, noises)
        return
    result = {"noise": noises}
    for start, people in groups.items():
        for klass in CLASSES:
            if not any(judged(q, klass) for q in people):
                continue
            print(f"\n== start {start}, {klass}, {len(people)} persons\ncandidates")
            candidates(people, klass)
            print(HEAD)
            for name, judge in [*JUDGES.items(), ("oracle", "oracle")]:
                if a.no_traps and judge != "oracle":
                    judge = lambda q, k, f=judge: without(f(q, k), TRAPS)
                result[f"{start}/{klass}/{name}"] = r = table(people, klass, noises[klass], judge)
                print(line(name, r))
            result[f"{start}/{klass}/single"] = found = single(people, klass, noises[klass])
            for name, r in found.items():
                rank, right = (float("nan") if r[k] is None else r[k] for k in ("rank", "sign right"))
                print(f"  {name:12s} rank {rank:+.2f}, positive in {r['positive']} of {r['persons']}; "
                      f"sign right {right:.2f} of {r['pairs']}")  # fmt: skip
        print()
        audits(people, noises)
        print("  without the traps:")
        audits(people, noises, TRAPS)
    if a.out:
        a.out.write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
