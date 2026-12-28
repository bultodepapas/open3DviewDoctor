"""Bound, read-only input and coordinate contracts for the local reference lab."""

import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB / "v14"))
from canonical import copy_checked, document, put, save, sealed, surfaces
from contacts14 import audit, review_depths, seed

from trasluz.bench.case import View
from trasluz.core.volume import load_nifti
from trasluz.simulate.section import plane_of

__all__ = [
    "BONES",
    "CORE",
    "DISCS",
    "FIT",
    "LAB",
    "LEVELS",
    "TEST",
    "check",
    "document",
    "inventory",
    "load_views",
    "put",
    "save",
    "sealed",
    "stage",
    "surfaces",
]

LEVELS = ("T12_L1", "L1_L2", "L2_L3", "L3_L4", "L4_L5", "L5_S1")
DISCS = tuple("intervertebral_disc_" + v for v in LEVELS)
BONES = tuple("vertebrae_" + v.split("_")[0] for v in LEVELS) + ("sacrum",)
CORE = DISCS + BONES
FIT = ("source", "t1", "ax3", "ax4", "ax5")
TEST = ("stir", "cross", "fit3", "fit4", "fit5")


def original_files(base):
    need = {
        "guide.json",
        "assembly.npz",
        "registration.json",
        "volumes.json",
        "cards.json",
        "contacts.json",
        "structures.json",
        "labels.nii.gz",
        "lineage.json",
    }
    need.update(c["file"] for c in document(base / "cards.json"))
    need.update(c["file"] for c in document(base / "volumes.json").values())
    return need


def stage(base, out):
    out.mkdir(mode=0o700, exist_ok=True)
    if out.resolve() == base.resolve() or out.is_symlink():
        raise ValueError("Separate local directory required")
    rec = document(base / "manifest.json")
    if rec["edition"] != "V14" or not document(base / "contacts.json")["passed"]:
        raise ValueError("Require checked V14")
    need = original_files(base)
    if any(Path(n).name != n or sealed(base / n) != rec["files"][n] for n in need):
        raise ValueError("Stale or unsafe V14 package")
    for n in sorted(need):
        copy_checked(base / n, out / n)
    copy_checked(base / "manifest.json", out / "parent.json")
    check(out)


def check(out):
    rec = document(out / "parent.json")
    g = document(out / "guide.json")
    original = original_files(out)
    for n in original:
        h = rec["files"][n]
        if Path(n).name != n:
            raise ValueError("Invalid name")
        if sealed(out / n) != h:
            raise ValueError("Changed original")
    if not set(CORE) <= g["parts"].keys() or g["assembly"] != sealed(out / "assembly.npz"):
        raise ValueError("Incompatible inventory")
    return g


def load_views(out, volumes, keys):
    tables = document(out / "registration.json")["stacks"]
    cards = {(r["series"], r["slice"]): r for r in document(out / "cards.json") if r["accepted"]}
    result = {}
    for k in keys:
        info = tables[k]
        file = volumes / (k + ".nii.gz")
        if not info["accepted"] or sealed(file) != info["hash"]:
            raise ValueError("Unregistered source")
        vol = load_nifti(file)
        empty = vol.with_data(np.broadcast_to(np.uint8(0), vol.shape))
        view = View(k, vol, empty, info["seq"], info["thickness"])
        reg = np.array(info["matrix"])
        if (
            not np.allclose(reg[:3, :3].T @ reg[:3, :3], np.eye(3), atol=1e-5)
            or np.linalg.det(reg[:3, :3]) <= 0
        ):
            raise ValueError("Rigid poses only")
        if vol.shape[view.axis] != info["planes"]:
            raise ValueError("Plane count")
        for n in range(info["planes"]):
            if not np.allclose(
                reg @ cards[k, n + 1]["matrix"],
                plane_of(vol, view.axis, n).to_mm,
                atol=1e-5,
                rtol=0,
            ):
                raise ValueError("Plane mismatch")
        result[k] = (view, reg)
    return result


def inventory(out, parts):
    g = check(out)
    if g["parts"].keys() != parts.keys():
        raise ValueError("Lost part")
    seed(out / "contacts.json")
    raw = audit(parts, {k for k, v in g["parts"].items() if v["open"]})
    return review_depths(parts, raw)


if __name__ == "__main__":
    base, out, volumes = map(Path, sys.argv[1:])
    stage(base, out)
    print(len(load_views(out, volumes, FIT + TEST)), "stacks verified")
