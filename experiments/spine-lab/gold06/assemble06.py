"""Only allow a scoped, checked correction. Preserve explicit uncertainty on every surface."""

import sys
from pathlib import Path

import numpy as np
from evidence06 import (
    BITS,
    Limits,
    copy_checked,
    document,
    flags,
    put,
    registered,
    review,
    sealed,
    surfaces,
    verify,
    write_sidecar,
)

# isort: split
from assemble05 import update_planes
from refine04 import inventory, save, seed
from repair06 import differences, prefer

from trasluz.mesh.distance import signed_distance_to_surface


def safe_map(encoded, unstable):
    result = encoded.copy()
    # Do not call a signal edge repeated if it depends on an unstable second pose.
    if unstable:
        mask = (result[:, 6] == 3) & (BITS[result[:, 2] & 5] < 2)
        result[mask, 6] = 4
    return result


def validate_patch(current, version5, version4):
    if not np.array_equal(current.triangles, version5.triangles):
        raise ValueError("Unreviewed topology")
    delta = np.linalg.norm(version5.points - current.points, axis=1)
    if (
        not np.isfinite(delta).all()
        or delta.max() > 0.701
        or np.any(delta[~differences(version5.points, version4.points)])
    ):
        raise ValueError("Change outside original proposal")
    if np.any((current.area_vectors() * version5.area_vectors()).sum(1) <= 0):
        raise ValueError("Folded facet")
    return int((delta > 0).sum())


def run(root, prior, previous, volumes, base, out):
    release = verify(root, prior, previous)
    audit = document(out / "audit.json")
    fit = document(out / "fit.json")
    pose = document(out / "pose.json")
    if (
        release["files"]["gold.npz"] != sealed(out / "parent.npz")
        or sealed(out / "trials.npz") != fit["trials"]
        or fit["pose"] != sealed(out / "pose.json")
        or fit["gaps"] != sealed(out / "gaps.json")
        or audit["flags"] != sealed(out / "flags.npz")
        or audit["parent"] != sealed(previous / "release05.json")
    ):
        raise ValueError("Wrong sources")
    choice = prefer(
        fit["robust"], fit["scores"], pose["focus"]["available"] and not pose["focus"]["unstable"]
    )
    if choice != fit["choice"]:
        raise ValueError("Selection changed")
    parts = surfaces(out / "parent.npz")
    signals = surfaces(out / "local.npz")
    old = surfaces(previous / "parent.npz")["sacrum"]
    m = surfaces(out / "trials.npz")[choice]
    changed = validate_patch(m, parts["sacrum"], old)
    parts["sacrum"] = m
    print("local vertices", changed, flush=True)
    for region in signals.values():
        if signed_distance_to_surface(region.points, m).min() <= 0.2:
            raise ValueError("Conflicting signal")
    seed(previous / "inventory.json")
    report = inventory(root, parts)
    if not report["passed"]:
        raise ValueError(report["failures"])
    put(out / "inventory.json", report)
    print("inventory passed", flush=True)
    guide = document(out / "guide.json")
    views, masks, _ = registered(root, volumes, base, previous)
    limits = Limits(guide["cards"], {k: (g.points, g.triangles) for k, g in parts.items()})
    records = audit["results"]
    final = {}
    with np.load(out / "flags.npz", allow_pickle=False) as rows:
        for k, g in (parts | signals).items():
            data = rows[k]
            if k == "sacrum":
                data, records[k] = review(
                    k,
                    m,
                    views,
                    masks,
                    audit["label_ids"][k],
                    flags(k, m, guide["parts"], old, limits),
                )
            trial = pose["trials"].get(k)
            unstable = bool(trial and (not trial["available"] or trial["unstable"]))
            flags6 = safe_map(data, unstable)
            final[k] = flags6
            areas = np.linalg.norm(g.area_vectors(), axis=1)
            records[k]["display"] = (
                (np.bincount(flags6[:, 6], weights=areas, minlength=7) / areas.sum())
                .round(6)
                .tolist()
            )
            records[k]["pose_warning"] = unstable
    with (out / "map.npz").open("xb") as f:
        np.savez_compressed(f, **final)
    digest = save(out / "gold.npz", parts)
    for k in ("support.json", "marks.json"):
        if copy_checked(previous / k, out / k) != release["files"][k]:
            raise ValueError("Changed support")
    if (
        copy_checked(root / "gold.blend", out / "parent.blend")
        != document(root / "release.json")["files"]["gold.blend"]
    ):
        raise ValueError("Changed image template")
    update_planes(previous, out, m)
    put(
        out / "report.json",
        {
            "fit": sealed(out / "fit.json"),
            "results": records,
            "inventory": sealed(out / "inventory.json"),
            "changed_vertices": changed,
            "geometry": digest,
            "map": write_sidecar(out / "map.npz"),
            "planes": sealed(out / "planes.json"),
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
