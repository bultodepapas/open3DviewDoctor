"""Private experimental edition with a verified parent and no inherited review verdict."""

import sys
from pathlib import Path

import numpy as np
from local05 import document, put, sealed, surfaces
from local05 import verify as verify_parent

# isort: split

from assemble05 import outside
from check05 import choose

from trasluz.core.hashing import sha256_file

FILES = (
    "inputs.json",
    "proposal.npz",
    "merged.npz",
    "union.json",
    "finish.json",
    "candidates.npz",
    "scores.json",
    "revision.json",
    "inventory.json",
    "parent.npz",
    "gold.npz",
    "guide.json",
    "support.json",
    "marks.json",
    "signals.npz",
    "local.npz",
    "planes.json",
    "gold05.blend",
    "checked.json",
    "compare.json",
    "index.html",
    "posterior.png",
    "previous.png",
    "section.png",
    "baseline.png",
)


def identical(a, b):
    return np.array_equal(a.points, b.points) and np.array_equal(a.triangles, b.triangles)


def validate_scope(prior, current, patch, focus, radii):
    if (
        current.keys() != prior.keys()
        or "sacrum" not in current
        or not identical(patch, current["sacrum"])
        or identical(prior["sacrum"], patch)
        or any(not identical(prior[k], current[k]) for k in current if k != "sacrum")
        or not np.array_equal(outside(prior["sacrum"], focus, radii), outside(patch, focus, radii))
    ):
        raise ValueError("Changes beyond reviewed scope")


def manifest(root, parent, out):
    base = verify_parent(root, parent)
    hashes = {k: sealed(out / k) for k in FILES}
    for name in ("review.html", "README.md"):
        p = out / name
        if p.is_symlink() or not p.is_file():
            raise ValueError("Missing private report")
        hashes[name] = sha256_file(p)

    def read(name):
        return document(out / (name + ".json"))

    meta = read("inputs")
    rev = read("revision")
    pack = read("planes")
    report = read("checked")
    scores = read("scores")
    key = choose(scores["scores"])
    finish = read("finish")
    union = read("union")
    prior = base["files"]
    if not (
        key
        and scores["choice"] == rev["choice"] == key
        and read("inventory")["passed"]
        and report["verified"]
        and meta["parent"] == rev["parent"] == sealed(parent / "release04.json")
        and meta["request"]["scene"] == prior["gold04.blend"]
        and meta["staged"] == union["proposal"] == hashes["proposal.npz"]
        and union["result"] == hashes["merged.npz"]
        and finish["union"] == hashes["union.json"]
        and finish["meshes"] == hashes["candidates.npz"]
        and scores["finish"] == hashes["finish.json"]
        and rev["scores"] == hashes["scores.json"]
        and rev["inventory"] == hashes["inventory.json"]
        and report["hash"] == hashes["gold05.blend"]
        and report["pack"] == hashes["planes.json"]
        and report["planes"]
        == report["prior_checked"]
        == len(pack["sections"])
        == len(read("guide")["cards"])
        and pack["gold"] == rev["gold"] == hashes["gold.npz"]
        and pack["baseline"] == rev["prior"] == hashes["parent.npz"] == prior["gold.npz"]
        and pack["comparison"] == prior["planes.json"]
        and pack["parent"] == document(root / "release.json")["files"]["gold.blend"]
        and pack["local"] == hashes["local.npz"]
        and pack["guide"] == hashes["guide.json"]
        and pack["review"] == hashes["support.json"]
        and all(
            hashes[k] == prior[k]
            for k in ("local.npz", "signals.npz", "marks.json", "support.json", "guide.json")
        )
        and read("compare")["scene"] == report["hash"]
    ):
        raise ValueError("Inconsistent local revision")
    validate_scope(
        surfaces(out / "parent.npz"),
        surfaces(out / "gold.npz"),
        surfaces(out / "candidates.npz")[key],
        np.array(meta["focus"]),
        np.array(meta["request"]["radii"]),
    )
    return {
        "edition": "GOLD 05",
        "parent": meta["parent"],
        "volume": base["volume"],
        "status": "experimental",
        "files": hashes,
    }


def verify(root, parent, out):
    release = document(out / "release05.json")
    if release != manifest(root, parent, out):
        raise ValueError("Changed GOLD 05 release")
    return release


if __name__ == "__main__":
    root, parent, out = map(Path, sys.argv[2:])
    if sys.argv[1] == "seal":
        put(out / "release05.json", manifest(root, parent, out))
    elif sys.argv[1] != "verify":
        raise ValueError("Use seal or verify")
    print(verify(root, parent, out)["edition"], "verified")
