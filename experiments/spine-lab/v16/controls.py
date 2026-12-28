"""Control-space combinations with no vertex splicing or inherited labels."""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v15"))
from evaluate import BONES, KEYS
from loft import stack
from produce import read, world
from session import CODES as PRIOR

from trasluz.core.hashing import verify_sidecar

CODES = "FGH"
SOURCES = PRIOR + "X"
ALIASES = "IJKLMN"
N = len(KEYS)
# A different permutation per level hides both the identity and ordering of contributors.
DECK = [
    dict(
        zip(
            ALIASES, np.random.default_rng(300 + i).permutation(list(SOURCES)).tolist(), strict=True
        )
    )
    for i in range(N)
]


def library(previous):
    out = {}
    for code in SOURCES:
        root = previous / ("D" if code == "X" else code)
        name = "step-5.json" if code == "X" else "design.json"
        verify_sidecar(root / "checked.json")
        record = read(root / "checked.json")
        if not record["checks"]["passed"] or verify_sidecar(root / name) != record["inputs"][name]:
            raise ValueError("Unbound candidate")
        out[code] = read(root / name)
        if set(stack(out[code])) != set(BONES) | set(KEYS):
            raise ValueError("Different level scheme")
    return out


def flat(row):
    return np.asarray([*row[:2], *row[2], *row[3], *row[4:]], dtype=float)


def unflat(vec):
    v = vec.tolist()
    return [*v[:2], v[2:7], v[7:12], *v[12:]]


def median(library):
    # X is a second state of D. Giving it a second vote would skew the median.
    rows = np.median([[flat(b) for b in library[c]["bands"]] for c in PRIOR], axis=0)
    waists = np.median([library[c]["waists"] for c in PRIOR], axis=0)
    return {
        "bands": [unflat(v) for v in rows],
        "waists": waists.tolist(),
        "review": "Median controls",
    }


def fields(d, names):
    if not isinstance(d, dict) or set(d) != {*names, "review"} or not isinstance(d["review"], str):
        raise ValueError("Expected the requested keys and an English review")


def combine(code, choice, lib):
    if code == "F":
        fields(choice, ["bands", "waists"])
        result = choice
    elif code == "G":
        fields(choice, ["profiles", "depths", "walls"])
        for name, n in (("profiles", N), ("depths", N), ("walls", N - 1)):
            values = choice[name]
            if not isinstance(values, str) or len(values) != n or not set(values) <= set(SOURCES):
                raise ValueError(f"Expected {n} uppercase choices for {name}")
        rows = []
        for i, (a, b) in enumerate(zip(choice["profiles"], choice["depths"], strict=True)):
            profile = lib[a]["bands"][i]
            depth = lib[b]["bands"][i]
            # The rim taper belongs to the end-face drawing.
            rows.append([*profile[:4], *depth[4:10], profile[10], depth[11]])
        result = {
            "bands": rows,
            "waists": [lib[c]["waists"][i] for i, c in enumerate(choice["walls"])],
            "review": choice["review"],
        }
    elif code == "H":
        fields(choice, ["votes", "weights"])
        votes, weights = choice["votes"], choice["weights"]
        if (
            not isinstance(votes, str)
            or len(votes) != N
            or not set(votes) <= set(ALIASES + "Z")
            or not isinstance(weights, list)
            or len(weights) != N
        ):
            raise ValueError("One anonymous candidate and one weight per band")
        result = median(lib)
        for i, (k, w) in enumerate(zip(votes, weights, strict=True)):
            if (
                type(w) not in (int, float)
                or w not in (0, 0.25, 0.5, 0.75, 1)
                or (k == "Z") != (w == 0)
            ):
                raise ValueError("Z requires weight zero, otherwise use .25, .5, .75 or 1")
            if w:
                donor = lib[DECK[i][k]]["bands"][i]
                result["bands"][i] = unflat(flat(donor) * w + (1 - w) * flat(result["bands"][i]))
        result["review"] = choice["review"]
    else:
        raise ValueError("Unknown recipe")
    if set(stack(result)) != set(BONES) | set(KEYS):
        raise ValueError("Wrong number of bands")
    return result


def affine_of(cards):
    n = sum(k == "source" for k, i in cards)
    mat = np.asarray(cards["source", 1 + n // 2]["matrix"]).copy()
    mat[:3, 3] += mat[:3, 0] * 200
    return mat


def previous_context(base, previous):
    verify_sidecar(previous / "scores.json")
    record = read(previous / "scores.json")
    if verify_sidecar(base / "manifest.json") != record["reference"]:
        raise ValueError("Different reference")
    for c in PRIOR:
        if verify_sidecar(previous / c / "checked.json") != record["checks"][c]:
            raise ValueError("Different input")
    return library(previous)


def matching(doc, matrix):
    return {k: m for k, m in world(doc, matrix).items() if k in KEYS}
