"""Bind the private comparison to the verified parent and the actual Blender readback."""

import base64
import gzip
import sys
from pathlib import Path

import numpy as np
from evidence06 import document, put, sealed, surfaces
from evidence06 import verify as verify_parent

# isort: split

from assemble06 import safe_map, validate_patch
from release05 import identical
from repair06 import prefer

from trasluz.core.hashing import sha256_file

FILES = (
    "audit.json",
    "flags.npz",
    "inputs.json",
    "guide.json",
    "parent.npz",
    "local.npz",
    "gaps.json",
    "pose.json",
    "trials.npz",
    "fit.json",
    "report.json",
    "map.npz",
    "inventory.json",
    "support.json",
    "marks.json",
    "planes.json",
    "gold.npz",
    "markers.json",
    "checked.json",
    "gold06.blend",
    "posterior.png",
    "previous.png",
    "section.png",
    "spine.png",
    "payload.json",
    "index.html",
    "parent.blend",
)


def unpack(data):
    return gzip.decompress(base64.b64decode(data, validate=True))


def check_payload(root, out, payload, meshes, prior, report, audit):
    cards = document(root / "cards.json")
    if len(cards) != len(payload["cards"]) or meshes.keys() != payload["parts"].keys():
        raise ValueError("Wrong viewer inventory")
    n = 0
    for c, raw in zip(payload["cards"], cards, strict=True):
        n += int(raw["accepted"])
        if (
            c["s"] != raw["series"]
            or c["n"] != raw["slice"]
            or c["size"] != raw["size"]
            or base64.b64decode(c["img"], validate=True) != (root / raw["file"]).read_bytes()
            or c["i"] != (n if raw["accepted"] else 0)
            or (not c["i"] and ("m" in c or "labels" in c))
            or (
                c["i"]
                and (
                    c["m"] != raw["matrix"]
                    or len(c["labels"]) != 2
                    or any(len(unpack(x)) != np.prod(raw["size"]) for x in c["labels"])
                )
            )
        ):
            raise ValueError("Changed native image or registration")
    if unpack(payload["prior"]) != prior.points.astype("<f4").tobytes():
        raise ValueError("Changed prior")
    with (
        np.load(out / "map.npz", allow_pickle=False) as flags,
        np.load(out / "flags.npz", allow_pickle=False) as old,
    ):
        if set(flags.files) != set(old.files) or set(flags.files) != meshes.keys():
            raise ValueError("Lost audit fields")
        for k, m in meshes.items():
            row = payload["parts"][k]
            a = flags[k]
            expected = report["results"][k]
            if (
                len(m.points) != row["nv"]
                or len(m.triangles) != row["nf"]
                or a.shape != (row["nf"], 7)
                or a.dtype != np.uint8
                or row["record"] != expected
                or audit["label_ids"].get(k) != row["id"]
                or np.any(a[:, 6] > 6)
                or np.any(a[:, 1] & ~a[:, 0])
                or np.any(a[:, 2] & ~a[:, 1])
                or (
                    k != "sacrum"
                    and not np.array_equal(a, safe_map(old[k], expected["pose_warning"]))
                )
                or unpack(row["blob"])
                != m.points.astype("<f4").tobytes()
                + m.triangles.astype("<u4").tobytes()
                + a.tobytes()
            ):
                raise ValueError("Viewer geometry or face flags differ")
    if (out / "payload.json").read_bytes() not in (out / "index.html").read_bytes():
        raise ValueError("Detached viewer")


def manifest(root, prior, previous, out):
    parent = verify_parent(root, prior, previous)
    inherited = parent["files"]
    hashes = {k: sealed(out / k) for k in FILES}
    for name in ("README.md", "review.html"):
        p = out / name
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError("Missing private report")
        hashes[name] = sha256_file(p)

    def read(name):
        return document(out / (name + ".json"))

    audit, fit, pose, report, checked, planes, markers, payload = map(
        read, ("audit", "fit", "pose", "report", "checked", "planes", "markers", "payload")
    )
    choice = prefer(
        fit["robust"], fit["scores"], pose["focus"]["available"] and not pose["focus"]["unstable"]
    )
    if not (
        all(
            hashes[k] == inherited[k]
            for k in ("guide.json", "inputs.json", "marks.json", "support.json", "local.npz")
        )
        and inherited["gold.npz"] == hashes["parent.npz"] == planes["baseline"] == audit["geometry"]
        and inherited["planes.json"] == planes["comparison"]
        and audit["parent"] == sealed(previous / "release05.json")
        and audit["signals"] == planes["local"] == hashes["local.npz"]
        and audit["flags"] == hashes["flags.npz"]
        and markers["audit"] == pose["audit"] == read("gaps")["audit"] == hashes["audit.json"]
        and fit["trials"] == hashes["trials.npz"]
        and fit["gaps"] == hashes["gaps.json"]
        and fit["pose"] == hashes["pose.json"]
        and fit["choice"] == choice
        and report["fit"] == hashes["fit.json"]
        and report["map"] == hashes["map.npz"]
        and report["inventory"] == hashes["inventory.json"]
        and read("inventory")["passed"]
        and report["planes"] == hashes["planes.json"] == checked["pack"]
        and report["geometry"] == hashes["gold.npz"] == planes["gold"] == markers["geometry"]
        and planes["parent"]
        == hashes["parent.blend"]
        == document(root / "release.json")["files"]["gold.blend"]
        and planes["guide"] == hashes["guide.json"]
        and planes["review"] == hashes["support.json"]
        and checked["verified"]
        and checked["hash"] == hashes["gold06.blend"] == payload["scene"]
        and checked["audit"] == hashes["report.json"]
        and checked["planes"]
        == checked["prior_checked"]
        == len(planes["sections"])
        == len(read("guide")["cards"])
        and checked["maps"] == checked["parts"] + checked["signals"] == len(report["results"])
        and checked["markers"] == len(markers["markers"])
        and payload["markers"] == markers["markers"]
        and payload["series"] == audit["series"]
        and payload["palette"] == audit["palette"]
        and payload["focus"] == read("inputs")["focus"]
        and audit["label_ids"].keys() == markers["reports"].keys() == pose["trials"].keys()
    ):
        raise ValueError("Inconsistent comparison")
    current = surfaces(out / "gold.npz")
    before = surfaces(out / "parent.npz")
    old = surfaces(previous / "parent.npz")["sacrum"]
    if (
        current.keys() != before.keys()
        or len(current) != checked["parts"]
        or any(not identical(m, before[k]) for k, m in current.items() if k != "sacrum")
        or not identical(current["sacrum"], surfaces(out / "trials.npz")[choice])
        or validate_patch(current["sacrum"], before["sacrum"], old) != report["changed_vertices"]
    ):
        raise ValueError("Geometry outside approved scope")
    check_payload(
        root, out, payload, current | surfaces(out / "local.npz"), before["sacrum"], report, audit
    )
    return {
        "edition": "GOLD 06",
        "parent": audit["parent"],
        "volume": parent["volume"],
        "status": "experimental",
        "files": hashes,
    }


def verify(root, prior, previous, out):
    release = document(out / "release06.json")
    if release != manifest(root, prior, previous, out):
        raise ValueError("Changed GOLD 06 release")
    return release


if __name__ == "__main__":
    root, prior, previous, out = map(Path, sys.argv[2:])
    if sys.argv[1] == "seal":
        put(out / "release06.json", manifest(root, prior, previous, out))
    elif sys.argv[1] != "verify":
        raise ValueError("Use seal or verify")
    print(verify(root, prior, previous, out)["edition"], "verified")
