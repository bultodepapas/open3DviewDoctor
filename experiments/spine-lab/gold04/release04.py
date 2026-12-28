"""Seal private model outputs and blind reviews. Requires a trusted local producer."""

import csv
import json
import re
import sys
from pathlib import Path

from refine04 import document, put, sealed

from trasluz.core.hashing import sha256_file

CORE = (
    "gold04.blend",
    "checked.json",
    "gold.npz",
    "local.npz",
    "inventory.json",
    "revision.json",
    "guide.json",
    "planes.json",
    "support.json",
    "signals.npz",
    "marks.json",
    "rims.npz",
    "compare.json",
    "index.html",
    "paths.png",
    "detail.png",
    "exits.png",
)
OPTIONAL = ("trials.npz", "unassigned.npz")
PROOF = ("gold04.blend", "gold.npz", "local.npz")


def coverage(folder, expected):
    files = [p for p in folder.iterdir() if p.name.lower() == "coverage.csv"]
    if len(files) != 1:
        raise ValueError("Require one coverage table")
    with files[0].open(newline="", encoding="utf-8-sig") as stream:
        actual = [(row["series"], int(row["slice"])) for row in csv.DictReader(stream)]
    if len(actual) != len(expected) or set(actual) != expected:
        raise ValueError("Incomplete or duplicate review")


def reviews(out, expected):
    found = {}
    for folder in sorted(out.glob("audit-*")):
        if folder.is_symlink() or not re.fullmatch(r"audit-[0-9]{2}", folder.name):
            raise ValueError("Unexpected audit directory")
        coverage(folder, expected)
        evidence = {}
        for p in sorted(folder.iterdir()):
            if p.is_symlink() or not p.is_file() or not p.stat().st_size:
                raise ValueError("Invalid evidence")
            evidence[p.name] = sha256_file(p)
        if not {"AUDIT.md", "input.json"} <= evidence.keys():
            raise ValueError("Missing review")
        original = json.loads((folder / "input.json").read_bytes())
        found[folder.name] = {"inputs": {k: original[k] for k in PROOF}, "evidence": evidence}
    if len(found) < 2:
        raise ValueError("Independent review cycle incomplete")
    return found


def manifest(old, out):
    files = {k: sealed(out / k) for k in (*CORE, *OPTIONAL) if k in CORE or (out / k).exists()}
    parent = document(old / "release.json")
    report = document(out / "checked.json")
    revision = document(out / "revision.json")
    if not report["verified"] or not document(out / "inventory.json")["passed"]:
        raise ValueError("Failed checks")
    root = sealed(old / "release.json")
    if (
        root != revision["parent"]
        or files["inventory.json"] != revision["inventory"]
        or files["gold.npz"] != revision["gold"]
        or report["hash"] != files["gold04.blend"]
        or report["pack"] != files["planes.json"]
        or parent["files"]["guide.json"] != files["guide.json"]
        or parent["files"]["cards.json"] != sealed(old / "cards.json")
    ):
        raise ValueError("Unbound scene or parent")
    with (out / "planes.json").open("rb") as stream:
        planes = json.load(stream)
    if (
        planes["gold"] != files["gold.npz"]
        or planes["local"] != files["local.npz"]
        or planes["guide"] != files["guide.json"]
        or planes["review"] != files["support.json"]
        or planes["parent"] != parent["files"]["gold.blend"]
        or len(planes["sections"]) != report["planes"]
    ):
        raise ValueError("Different geometry")
    del planes
    if document(out / "support.json")["geometry"] != files["signals.npz"]:
        raise ValueError("Different local signal archive")
    cards = {(c["series"], c["slice"]) for c in document(old / "cards.json")}
    audit = reviews(out, cards)
    if list(audit.values())[-1]["inputs"] != {k: files[k] for k in PROOF}:
        raise ValueError("Final model was not reviewed")
    for name in ("README.md", "review.html"):
        if (out / name).exists():
            files[name] = sha256_file(out / name)
    return {
        "edition": "GOLD 04",
        "parent": root,
        "volume": parent["source"],
        "files": files,
        "reviews": audit,
    }


def verify(old, out):
    release = document(out / "release04.json")
    if release != manifest(old, out):
        raise ValueError("Changed private release")
    return release


if __name__ == "__main__":
    mode = sys.argv[1]
    old, out = map(Path, sys.argv[2:])
    if mode == "seal":
        put(out / "release04.json", manifest(old, out))
    elif mode != "verify":
        raise ValueError("Use seal or verify")
    print(verify(old, out)["edition"], "verified")
