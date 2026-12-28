"""Freeze a reference, a reviewed disc selection and an explicitly illustrative envelope."""

import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v12"))
from stage12 import document, folder, put, sealed, surfaces

from trasluz.core.hashing import write_sidecar
from trasluz.mesh.surface import mesh_stats


def save(p, parts):
    raw = {}
    for k, m in parts.items():
        raw[k + "__v"] = m.points
        raw[k + "__f"] = m.triangles.astype("<i4")
    with p.open("xb") as f:
        np.savez_compressed(f, **raw)
    return write_sidecar(p)


def consistent(old, new):
    if old.keys() != new.keys():
        raise ValueError("Disc inventory changed")
    for key, m in new.items():
        ref = old[key]
        if ref.points.shape != m.points.shape or not np.array_equal(m.triangles, ref.triangles):
            raise ValueError("Indexed disc mismatch")
        q = mesh_stats(m)
        if (
            not np.isfinite(m.points).all()
            or not q.watertight
            or q.signed_volume_mm3 <= 0
            or np.any(np.sum(m.area_vectors() * ref.area_vectors(), 1) <= 0)
        ):
            raise ValueError("Check disc winding and topology")


def build(base, fine, out, plan):
    def read(p):
        g = document(p / "guide.json")
        if g["assembly"] != sealed(p / "assembly.npz"):
            raise ValueError("Stale geometry")
        return g, surfaces(p / "assembly.npz")

    g, whole = read(base)
    gf, detail = read(fine)
    if not g["retired"] or gf["reference"] != g["reference"]:
        raise ValueError("Reference mismatch")
    for key in whole.keys() & detail.keys():
        if not np.array_equal(whole[key].points, detail[key].points) or not np.array_equal(
            whole[key].triangles, detail[key].triangles
        ):
            raise ValueError("Divergent shared part")
    labels = {k: v for k, v in g["parts"].items() if v["kind"] != "interface"}
    old = {k: whole[k] for k, v in labels.items() if v["kind"] == "disc"}
    run = folder(plan["run"])
    if plan["base"] != g["assembly"]:
        raise ValueError("Unbound review")
    ends = []
    for key in ("selected", "envelope"):
        name = plan[key]
        if not name.isidentifier() or plan[key + "_sha256"] != sealed(run / (name + ".npz")):
            raise ValueError("Invalid input")
        candidate = surfaces(run / (name + ".npz"))
        consistent(old, candidate)
        ends.append(candidate)
    reviewed, envelope = ends
    if set(plan["decisions"]) != old.keys() or set(plan["decisions"].values()) - {"keep", "stable"}:
        raise ValueError("Missing or invalid decisions")
    for key, reference in old.items():
        keep = plan["decisions"][key] == "keep"
        if keep != np.array_equal(reviewed[key].points, reference.points):
            raise ValueError("Review mismatch")
        labels[key].update(
            scope="Retained after review" if keep else "Local contour estimate",
            origin="retained" if keep else "reviewed",
            target=True,
        )
        labels[key]["related"] = [
            x["source_bone"]
            for x in document(base / "contacts/metrics.json")["interfaces"].values()
            if x["source_disc"] == key
        ]
        if len(labels[key]["related"]) != 2:
            raise ValueError("Pairing mismatch")
    extra = {k: detail[k] for k in g["retired"]}
    alt = {k: gf["parts"][k] for k in extra}
    broad = list(whole.keys() - detail.keys())
    if any(r["kind"] != "muscle" for r in [*alt.values(), *(labels[k] for k in broad)]):
        raise ValueError("Only muscle contexts may differ")
    out.mkdir(mode=0o700)
    for name in ["registration.json", "cards.json", "volumes.json"] + [
        c["file"]
        for c in document(base / "cards.json") + list(document(base / "volumes.json").values())
    ]:
        if Path(name).name != name:
            raise ValueError("Card name")
        digest = sealed(base / name)
        shutil.copyfile(base / name, out / name)
        if write_sidecar(out / name) != digest:
            raise ValueError("Image changed")
    additional = {"reference.npz": old, "envelope.npz": envelope, "detail.npz": extra}
    objects = {k: reviewed.get(k, whole[k]) for k in labels}
    put(out / "review.json", plan)
    put(
        out / "guide.json",
        {
            "parts": labels,
            "detail": alt,
            "broad": sorted(broad),
            "home": g["home"],
            "cards": g["cards"],
            "assembly": save(out / "assembly.npz", objects),
            "inputs": {k: save(out / k, m) for k, m in additional.items()},
            "review": sealed(out / "review.json"),
        },
    )
    print("Visible surfaces", len(objects), "alternate set", len(objects) - len(broad) + len(extra))


if __name__ == "__main__":
    build(*[folder(s) for s in sys.argv[1:4]], document(Path(sys.argv[4])))
