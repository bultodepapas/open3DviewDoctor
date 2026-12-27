"""Other rules for inferred parts, tried on the parts that ``inferred.py`` recorded.

python inferred_rules.py <out.jsonl> [<out.jsonl> ...] --kinds model t2 t1

Nothing is modelled again: every rule sees the same parts and the same numbers. Where a part lies, how
large it is and how well its basis fits are judged as in the tool; what changes is what is asked of the
other bases and of the images. A rule never sees the truth.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

WITHIN_MM = (0.0, 0.5, 1.0, 1.5, 2.0)
WITNESSES = {"other_bases_disagree", "looks_like_surroundings"}


def own_name(r):
    """Under which name the part's own basis stands among those that can agree."""
    if r["basis"] != "neighbour":
        return r["basis"]
    # Its own donor is the one that holds nearly all of it.
    return max(("above", "below"), key=lambda n: r["agrees"].get(n, -1))


def others(r, mm):
    """Per cent of the part that each other basis has within so many mm, the most first."""
    at, own = WITHIN_MM.index(mm), own_name(r)
    said = r.get("within") or {n: [v] for n, v in r["agrees"].items()}  # recorded without any room
    return sorted((v[at] for n, v in said.items() if n != own), reverse=True)


def other_kinds(r, mm):
    """The same by kind: the two neighbours count as one, and a neighbour's part is not backed by the other."""
    at, found = WITHIN_MM.index(mm), {}
    for name, v in r["within"].items():
        kind = "neighbour" if name in ("above", "below") else name
        if kind != r["basis"]:
            found[kind] = max(found.get(kind, 0), v[at])
    return sorted(found.values(), reverse=True)


def unlike(r):
    return r["numbers"].get("unlike") if r["numbers"].get("slices_cut") else None


def in_place(r):
    """Whether nothing but the witnesses speaks against it."""
    return r["decision"] == "inferred" or set(r["reasons"]) <= WITNESSES


def rule(mm=0.0, first=50, second=25, dark=0.8, alone=0.65, of=others):
    """``first``, ``second``: least per cent of the best and the second best other basis, within ``mm``,
    which may be a function of the part. ``dark``, ``alone``: how unlike the structure the images may
    look, and how much where no other basis can be asked."""

    def shown(r):
        said, looks = of(r, mm(r) if callable(mm) else mm), unlike(r)
        if looks is None and not said:
            return False
        if looks is not None and looks > (dark if said else alone):
            return False
        return (not said or said[0] >= first) and (len(said) < 2 or said[1] >= second)

    return shown


def by_quality(r):
    """Room by how far the bases lie from the measured outline beside the part: 0.5 to 1.5 mm."""
    off = sorted(r["bases_off_mm"].values())
    if not off:
        return 0.5
    return min((0.5, 1.0, 1.5), key=lambda mm: abs(mm - off[len(off) // 2]))


AS_IT_IS = rule()
#: Written down after the development cases and before the held-out ones were looked at.
RULES = {
    "as it is: 50 and 25 %, image 0.8": AS_IT_IS,
    "two of 25 %": rule(first=25, second=25),
    "two of 25 %, image 1.2": rule(first=25, second=25, dark=1.2),
    "50 and 25 % within 0.5 mm": rule(0.5),
    "50 and 25 % within 0.5 mm, image 1.2": rule(0.5, dark=1.2),
    "50 and 25 % within 1 mm": rule(1.0),
    "50 and 25 % within 1.5 mm": rule(1.5),
    "two of 50 % within 1 mm": rule(1.0, second=50),
    "two of 50 % within 1.5 mm": rule(1.5, second=50),
    "room by the outline nearby, 0.5 to 1.5 mm": rule(by_quality),
    "one of 50 %": rule(second=0),
    "one other kind of 50 %": rule(second=0, of=other_kinds),
    "one other kind of 50 % within 1 mm": rule(1.0, second=0, of=other_kinds),
    "images only, 0.8": rule(first=0, second=0),
    "second level: images not against, bases do not agree": lambda r: rule(first=0, second=0)(r) and not AS_IT_IS(r),
    "nothing could be checked": lambda r: unlike(r) is None and not AS_IT_IS(r),
    "the images speak against it": lambda r: unlike(r) is not None and unlike(r) > 0.8,
    "everything in place": lambda r: True,
}


def places(rows):
    """Parts that hold mostly the same cells are one place. Returns a number per row."""
    out, seen = [], []
    for r in rows:
        mine = set(r["cells"])
        where = (r["case"], r["kind"], r["v"])
        for n, (at, cells) in enumerate(seen):
            if at == where and len(mine & cells) > 0.5 * min(len(mine), len(cells)):
                out.append(n)
                break
        else:
            seen.append((where, mine))
            out.append(len(seen) - 1)
    return out


def table(rows, rules=RULES):
    # The stand-in for a drawing is the reference shape's piece once more, so it is left out here.
    made = [r for r in rows if "decision" in r and r["basis"] != "drawn"]
    offered = [r for r in made if isinstance(r["what"], int)]
    spoiled = [r for r in made if not isinstance(r["what"], int) and r["right"] < 0.25]
    size = {(r["case"], r["kind"], r["v"]): r["vertebra"] for r in rows if "vertebra" in r}
    where = places(offered)
    good_places = {n for n, r in zip(where, offered, strict=True) if r["right"] >= 0.5}
    print(f"{len(offered)} offered in {len(set(where))} places, {len(spoiled)} spoiled, {len(size)} vertebrae")
    print("\n| Rule | right shown | half shown | wrong shown | right refused | wrong of all shown | places right shown | of what was missed | spoiled let through |")
    print("|---|---|---|---|---|---|---|---|---|")
    for name, says in rules.items():
        ok = [r for r in offered if in_place(r) and says(r)]
        good, half, bad = (sum(lo <= r["right"] < hi for r in ok) for lo, hi in ((0.5, 1.1), (0.25, 0.5), (0, 0.25)))
        there = {n for n, r in zip(where, offered, strict=True) if in_place(r) and says(r) and r["right"] >= 0.5}
        found = {}
        for r in ok:
            found.setdefault((r["case"], r["kind"], r["v"]), set()).update(r["cells"])
        won = sum(len(cells & set(size[at]["missed_far"])) for at, cells in found.items())
        far = sum(len(s["missed_far"]) for s in size.values())
        through = sum(in_place(r) and says(r) for r in spoiled)
        n = sum(r["right"] >= 0.5 for r in offered)
        print(f"| {name} | {good} | {half} | {bad} | {n - good} | {100 * bad / max(len(ok), 1):.0f} % | {len(there)} of {len(good_places)} | {100 * won / max(far, 1):.0f} % | {through} |")


def interval(k, n, z=1.96):
    """Wilson's 95 % interval of a share, in per cent. Pieces of one person are not independent, so the
    true one is wider."""
    if not n:
        return 0, 100
    p, d = k / n, 1 + z * z / n
    middle, half = (p + z * z / 2 / n) / d, z * (p * (1 - p) / n + z * z / 4 / n**2) ** 0.5 / d
    return round(100 * (middle - half)), round(100 * (middle + half))


def shared(rows):
    """``inferred.py --offers``: up to six pieces of every basis, and pieces that several kinds of bases
    have in common. What is asked of the latter: to be in place, and the images."""
    made = [r for r in rows if "decision" in r]
    size = {(r["case"], r["kind"], r["v"]): r["vertebra"] for r in rows if "vertebra" in r}
    true, missed, far = (sum(s[n] for s in size.values()) for n in ("true_mm3", "missed_mm3", "missed_far_mm3"))
    lumps = sum(sum(s["missed_lumps_mm3"]) for s in size.values())
    print(f"{len(size)} vertebrae. Missed: {100 * missed / true:.0f} % of their volume; {100 * far / true:.0f} % further than 1.5 mm from the outline; of that in lumps of 60 mm3 or more: {100 * lumps / far:.0f} %")
    print("\n| Pieces and rule | right shown | between | wrong shown | right refused | wrong of all shown (95 %) | mm off, median | vertebrae with a part | of what was missed |")
    print("|---|---|---|---|---|---|---|---|---|")

    def line(name, of, says):
        ok = [r for r in of if in_place(r) and says(r)]
        good, half, bad = (sum(lo <= r["right"] < hi for r in ok) for lo, hi in ((0.5, 1.1), (0.25, 0.5), (0, 0.25)))
        won = {}
        for r in ok:
            won.setdefault((r["case"], r["kind"], r["v"]), set()).update(r["cells"])
        got = sum(len(c & set(size[at]["missed_far"])) for at, c in won.items())
        low, high = interval(bad, len(ok))
        off = sorted(r["off_mm"] for r in ok)
        no = sum(r["right"] >= 0.5 for r in of) - good
        print(f"| {name} | {good} | {half} | {bad} | {no} | {100 * bad / max(len(ok), 1):.0f} % ({low}–{high}) | {off[len(off) // 2] if off else 0:.2f} | {len(won)} of {len(size)} | {100 * got / max(sum(len(s['missed_far']) for s in size.values()), 1):.1f} % |")

    single = [r for r in made if r["basis"] in ("reference_shape", "symmetry", "neighbour")]
    for name in ("as it is: 50 and 25 %, image 0.8", "one other kind of 50 %", "everything in place"):
        line(f"One basis, {name}", single, RULES[name])
    for name in ("three", "three_one", "two", "two_half", "two_one"):
        for most in (9, 0.8, 0.5):
            line(f"Shared by {name}, image {'not asked' if most == 9 else most}", [r for r in made if r["basis"] == name],
                 lambda r, most=most: unlike(r) is None or unlike(r) <= most)  # fmt: skip


def why(rows):
    good = [r for r in rows if "decision" in r and r["basis"] != "drawn" and isinstance(r["what"], int) and r["right"] >= 0.5]
    no = [r for r in good if r["decision"] != "inferred"]
    print("\nrefused right parts, by all their reasons:", Counter(tuple(sorted(r["reasons"])) for r in no).most_common())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--kinds", nargs="+", default=["model", "t2", "t1"])
    args = parser.parse_args()
    rows = [json.loads(line) for f in args.files for line in f.read_text().splitlines()]
    for kinds in (args.kinds, *([k] for k in args.kinds if len(args.kinds) > 1)):
        print(f"\n## {', '.join(kinds)}\n")
        some = [r for r in rows if r["kind"] in kinds]
        if any(str(r.get("basis")).startswith("two") for r in some):
            shared(some)
        else:
            table(some)
            why(some)


if __name__ == "__main__":
    main()
