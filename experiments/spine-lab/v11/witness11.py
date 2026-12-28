"""Check whether moved samples actually reach an image before describing a score as informative."""

import sys

import numpy as np
from first11 import check, folder, put, read, verified, verify_sidecar, volume

# isort: split
from support_map import geometry, observe, surface_data

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.mesh.surface import mesh_stats


def common_profile(before, after):
    valid = np.isfinite(before) & np.isfinite(after)
    if not valid.any():
        return {"pairs": 0, "before_mm": None, "after_mm": None}
    return {
        "pairs": int(valid.sum()),
        "before_mm": float(abs(before[valid]).mean()),
        "after_mm": float(abs(after[valid]).mean()),
    }


def footprints(v, matrix, p, n, q, phase):
    # Evaluate at the same normal. A nearest-slice switch disqualifies the pair.
    i, k, *_ = geometry(v, matrix, p, n)
    j, l, *_ = geometry(v, matrix, q, n)
    match, ia, ib = np.intersect1d(i, j, assume_unique=True, return_indices=True)
    keep = (k[ia] == l[ib]) & ((k[ia] % 2) == phase)
    ids = match[keep]
    a = np.full(len(p), np.nan)
    b = a.copy()
    if len(ids):
        a[ids] = observe(v, matrix, p[ids], n[ids])[0]
        b[ids] = observe(v, matrix, q[ids], n[ids])[0]
    return ids, a, b


def local(out, req, source, first, final):
    audit = verified(out / "audit.json")
    guide = verified(out / "guide.json")
    reg = verified(out / "registration.json")
    sets = []
    spans = {}
    start = 0
    for key, m in first.items():
        moved = np.linalg.norm(m.points - final[key].points, axis=1) > 1e-5
        if not moved.any():
            continue
        if not guide["parts"][key]["target"]:
            raise ValueError("Context moved")
        sets.append((m.points[moved], surface_data(m)[0][moved], final[key].points[moved]))
        spans[key] = slice(start, start + int(moved.sum()))
        start = spans[key].stop
        if audit["parts"][key]["moved"] != moved.sum():
            raise ValueError("Motion accounting error")
    result = {}
    if sets:
        p, n, q = (np.vstack(x) for x in zip(*sets, strict=True))
        for name, phase, groups in [
            ("development", 0, req["policy"]["review"]),
            ("audit", 1, list(audit["validation"])),
        ]:
            eligible = np.zeros(len(p), bool)
            pairs = eligible.copy()
            fields = []
            by = {k: {} for k in spans}
            for s in groups:
                v = volume(source, s, phase)
                matrix = np.array(reg["stacks"][s]["matrix"])
                ids, a, b = footprints(v, matrix, p, n, q, phase)
                eligible[ids] = True
                pairs |= np.isfinite(a) & np.isfinite(b)
                fields.append((a, b))
                for k, span in spans.items():
                    by[k][s] = common_profile(a[span], b[span])
            result[name] = {}
            for k, span in spans.items():
                rows = np.stack([np.stack([a[span], b[span]]) for a, b in fields])
                result[name][k] = {
                    "moved": span.stop - span.start,
                    "eligible_vertices": int(eligible[span].sum()),
                    "paired_vertices": int(pairs[span].sum()),
                    "profile": common_profile(rows[:, 0], rows[:, 1]),
                    "views": by[k],
                }
    put(out / "witness.json", {"parent": verify_sidecar(out / "audit.json"), "sets": result})
    print(
        "Matched vertices",
        [(k, r["paired_vertices"], r["moved"]) for k, r in result.get("audit", {}).items()],
    )


def export(out, first, final):
    scene = verified(out / "reopened.json")
    guide = verified(out / "guide.json")["parts"]
    if (
        scene["has_collisions"]
        or not scene["motion_map_verified"]
        or scene["hash"] != verify_sidecar(out / "anatomia.blend")
    ):
        raise ValueError("Scene checks failed")
    summary = {}
    for meshset, filename, title in [
        (first, "base.glb", "Pass 1"),
        (final, "anatomia.glb", "Pass 2"),
    ]:
        items = []
        for i, (k, m) in enumerate(meshset.items()):
            stats = mesh_stats(m)
            if not stats.watertight or stats.signed_volume_mm3 <= 0:
                raise ValueError("Invalid solid")
            d = guide[k]
            st = Structure(
                label=10000 + i,
                key=k,
                clinical_name=k,
                name_en=d["label"],
                name_es=d["label"],
                side=None,
                group="cartilage" if d["kind"] == "disc" else d["kind"],
                colour=tuple(round(x * 255) for x in d["color"]),
                model="V11 " + title,
            )
            items.append(
                GlbStructure(
                    st,
                    m,
                    Tier.C,
                    State.CARE,
                    partial=d["clipped"],
                    mesh_facts={
                        "origin": "modelled",
                        "experimental": True,
                        "partial": d["clipped"],
                    },
                )
            )
        path = out / filename
        if path.exists() or path.is_symlink():
            raise FileExistsError(path.name)
        write_glb(
            items,
            path,
            asset_extras={
                "experimental": True,
                "variant": title,
                "use": "Model comparison only. Partial coverage. No clinical validation.",
            },
        )
        restored, _ = read_glb(path)
        if restored.keys() != meshset.keys():
            raise ValueError("Changed inventory")
        worst = 0.0
        for k, m in meshset.items():
            delta = np.linalg.norm(gltf_m_to_lps_mm(restored[k].points) - m.points, axis=1)
            if not np.array_equal(restored[k].triangles, m.triangles) or not np.all(delta < 0.0001):
                raise ValueError("GLB round trip failed")
            worst = max(worst, float(delta.max()))
        summary[filename] = {
            "hash": write_sidecar(path),
            "max_error_mm": worst,
            "faces": sum(len(m.triangles) for m in meshset.values()),
            "parts": len(items),
        }
    put(out / "exports.json", summary)
    print("GLB checked", len(first))


def main(out, mode):
    req, source = check(out)
    frozen = verified(out / "pass2.json")
    if verified(out / "audit.json")["parent"] != verify_sidecar(out / "pass2.json") or frozen[
        "second"
    ] != verify_sidecar(out / "candidate.npz"):
        raise ValueError("Archive mismatch")
    a, b = read(out / "baseline.npz"), read(out / "candidate.npz")
    if mode == "local":
        local(out, req, source, a, b)
    elif mode == "export":
        export(out, a, b)
    else:
        raise ValueError("Expected local or export")


if __name__ == "__main__":
    for tag in sys.argv[2:]:
        main(folder(tag), sys.argv[1])
