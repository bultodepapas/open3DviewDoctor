"""Validate the two-pass record, native plane links, Blender outputs and checked GLBs."""

import os
import sys
from pathlib import Path

from decide_gold import SECOND_BASIS, frozen
from pack02 import reports
from reference import DISCS, document, original_files, put, sealed
from rescan import TARGETS
from seal_gold import check, score


def files(out):
    names = (
        original_files(out)
        | set(SECOND_BASIS)
        | {
            "parent.json",
            "prior.npz",
            "prior-check.json",
            "paired/gold.npz",
            "paired/choice.json",
            "paired/gold-audit.json",
            "gold.json",
            "gold.npz",
            "interfaces.json",
            "gold.blend",
            "gold-reopened.json",
            "gold-export.json",
            "gold.glb",
            "comparison.json",
            "gold.png",
            "neural.png",
            "index.html",
            "browser-data.json",
            "README.md",
        }
    )
    for k in TARGETS:
        names.update({k + ".npz", "train-" + k + ".json", "audit-" + k + ".json"})
    for k in DISCS:
        names.update({"margin-" + k + ".json", "margin-" + k + ".npz"})
    return {name: sealed(out / name) for name in sorted(names)}


def seal(old, pilot, out):
    first = check(old)
    info = frozen(out)
    choice = document(out / "choice.json")
    if (
        info["edition"] != "GOLD 02"
        or info["source"] != first["source"]
        or info["prior"] != first["assembly"]
        or sealed(old / "release.json") != sealed(out / "previous-release.json")
        or choice["pilot"] != sealed(pilot / "gold.npz")
        or choice["pilot_selection"] != sealed(pilot / "choice.json")
        or choice["paired"] != sealed(out / "paired/choice.json")
        or choice["check"] != sealed(out / "gold-audit.json")
        or choice["assembly"] != info["assembly"]
        or not choice["retrospective"]
        or set(choice["models"]) != set(TARGETS)
        or any(choice["training"][k] != sealed(out / ("train-" + k + ".json")) for k in TARGETS)
        or any(
            document(out / ("audit-" + k + ".json"))["assembly"] != info["assembly"]
            for k in TARGETS
        )
        or document(out / "interfaces.json")["assembly"] != info["assembly"]
    ):
        raise ValueError("Input or decision record changed")
    verify_display(old, out, info, choice)
    return put(
        out / "release.json",
        {
            "edition": info["edition"],
            "source": info["volume"],
            "parent": info["source"],
            "previous": sealed(old / "release.json"),
            "files": files(out),
        },
    )


def verify_display(old, out, info, choice):
    scene = document(out / "gold-reopened.json")
    export = document(out / "gold-export.json")
    metrics = document(out / "comparison.json")
    marks = document(out / "marks.json")
    guide = document(out / "guide.json")
    db = document(out / "browser-data.json")
    if (
        scene["hash"] != sealed(out / "gold.blend")
        or scene["hash"] != export["scene"]
        or not scene["visibility"]["passed"]
        or not scene["neural"]["passed"]
        or scene["neural"]["marks"] != len(marks["items"])
        or scene["planes"] != len(guide["cards"])
        or any(Path(k).name != k or sealed(out / k) != v for k, v in scene["inputs"].items())
        or export["gold"] != sealed(out / "gold.json")
        or export["glb"] != sealed(out / "gold.glb")
        or export["source"] != info["volume"]
        or export["errors_mm"].keys() != guide["parts"].keys()
        or metrics["candidate_sha256"] != sealed(old / "gold.glb")
        or metrics["reference_sha256"] != export["glb"]
        or metrics["missing"]
        or metrics["parts"].keys() != guide["parts"].keys()
        or metrics["source_sha256"] != info["volume"]
    ):
        raise ValueError("Export or comparison mismatch")
    expected = reports(out)
    for row in expected.values():
        if row["worst"]:
            row["worst"] = list(row["worst"])
    if (
        db["assembly"] != info["assembly"]
        or db["prior"] != info["prior"]
        or db["scores"] != expected
        or db["ref"].keys() != guide["parts"].keys()
        or db["selection"] != choice["models"]
        or marks["items"] != db["marks"]
        or db["review"] != info["marks"]
    ):
        raise ValueError("Stale review")
    for i, (record, card) in enumerate(zip(db["cards"], guide["cards"], strict=True), 1):
        if (
            record["i"] != i
            or record["s"] != card["slice"]
            or record["matrix"] != card["matrix"]
            or record["series"] != card["series"]
            or len(record["loops"]) != sum(item["card"] == i for item in marks["items"])
        ):
            raise ValueError("Mismatched plane")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "--compare":
        old, out = map(Path, sys.argv[2:])
        result = score(out, frozen(out), old, "all")
        put(out / "comparison.json", result)
    else:
        print("Verified source and sealed", seal(*map(Path, sys.argv[1:])))
