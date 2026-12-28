"""Bind reopened Blender geometry, controls, native intersections and HTML to one parent."""

import sys
from pathlib import Path

import numpy as np
from bundles import paired
from compare import page
from field import check, document, put, sealed

from trasluz.core.hashing import write_sidecar

OUTPUTS = (
    "basis.json",
    "grid.npz",
    "trials.json",
    "guides.npz",
    "guides.json",
    "audit.json",
    "shifts.json",
    "checked.json",
    "neural.blend",
    "paths.png",
    "exits.png",
    "detail.png",
    "viewer.json",
    "index.html",
    "README.md",
)


def check_sites(key, row, cards):
    if row["pairs"] != paired(row):
        raise ValueError("Stale evidence")
    if len({h["card"] for h in row["hits"]}) != len(row["hits"]):
        raise ValueError("Multiple possible foci on a plane")
    for h in row["hits"]:
        card = cards[h["card"] - 1]
        point = np.array(card["matrix"]) @ np.r_[h["uv"], 0.0, 1.0]
        if (
            card["i"] != h["card"]
            or card["series"] != h["series"]
            or card["s"] != h["slice"]
            or not np.allclose(point[:3], h["xyz"], atol=1e-5, rtol=0)
        ):
            raise ValueError("Focus disagrees with acquired plane")
    for pair in row["pairs"]:
        if any(not cards[i - 1]["cuts"].get(key) for i in pair):
            raise ValueError("Missing mesh section")


def manifest(old, out):
    if check(old)["edition"] != "GOLD 03":
        raise ValueError("Parent edition")
    files = {name: sealed(out / name) for name in OUTPUTS}
    basis = document(out / "basis.json")
    for name, digest in basis["files"].items():
        if Path(name).name != name or sealed(out / name) != digest or sealed(old / name) != digest:
            raise ValueError("Changed input")
    curves = document(out / "guides.json")
    info = document(out / "checked.json")
    audit = document(out / "audit.json")
    sensitivity = document(out / "shifts.json")
    data = document(out / "viewer.json")
    if (
        basis["grid"] != files["grid.npz"]
        or curves["basis"] != files["basis.json"]
        or document(out / "trials.json")["basis"] != files["basis.json"]
        or curves["geometry"] != files["guides.npz"]
        or curves["trials"] != files["trials.json"]
        or audit["guides"] != files["guides.json"]
        or sensitivity["audit"] != files["audit.json"]
        or not info["verified"]
        or info["parent"] != basis["files"]["gold.blend"]
        or info["audit"] != files["audit.json"]
        or info["hash"] != files["neural.blend"]
        or info["cards"] != len(data["cards"])
        or info["guides"] != len(audit["records"])
        or data["scene"] != info["hash"]
        or data["records"].keys() != audit["records"].keys()
        or page(old, out) != (out / "index.html").read_text()
    ):
        raise ValueError("Changed inputs")
    for key, row in audit["records"].items():
        check_sites(key, row, data["cards"])
        displayed = data["records"][key]
        if any(displayed[k] != v for k, v in row.items()):
            raise ValueError("Browser record changed")
        if row["level"] < 6 and sensitivity["records"][key][0]["retained"] != row["pairs"]:
            raise ValueError("Offsets are stale")
    return {
        "edition": "GOLD 03 Neural",
        "parent": basis["files"]["release.json"],
        "files": files,
        "scope": "Illustrative paths only. No tissue identification or clinical claims.",
    }


def main(action, old, out):
    path = out / "neural-release.json"
    if action == "seal":
        if path.exists() or path.is_symlink():
            raise ValueError("Already sealed")
        write_sidecar(out / "README.md")
        put(path, manifest(old, out))
    elif action != "check" or document(path) != manifest(old, out):
        raise ValueError("Package mismatch")
    print("Verified", sealed(path))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
