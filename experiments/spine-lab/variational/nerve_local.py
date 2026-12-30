"""Build a separate local illustration of exit hypotheses from a checked Synthesis 20."""

import argparse
import os
import sys
from pathlib import Path

import nerve_context
import nerve_path
import numpy as np
import reconstruct
import synthesis_local
import synthesis_surface
import ten_core
from assess import frozen, private_output
from inputs import LAB, exported_precision, registered
from reference import BONES, DISCS, check, document, put, sealed, surfaces
from scipy import ndimage as ndi
from weave_build import crop

sys.path.insert(0, str(LAB))
sys.path.insert(0, str(LAB / "neural03"))
import bundles
import field
import routes
from contacts14 import seed

from trasluz.core.hashing import sha256_file
from trasluz.core.structures import State, Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import mesh_stats
from trasluz.mesh.contact import self_crossings
from trasluz.mesh.distance import signed_distance_to_surface
from trasluz.mesh.voxelise import revoxelise

HERE = Path(__file__).resolve().parent
RADIUS = 0.54  # Constant line weight in the display. Never fitted.
SIDES = 12


class Current(field.Grid):
    """Rebuild the search field from the locked surfaces in the registered frame."""

    def __init__(self, meshes):
        self.meshes = meshes
        pitch = field.PITCH
        points = np.vstack([m.points for m in meshes.values()])
        self.affine = np.diag([pitch, pitch, pitch, 1.0])
        self.affine[:3, 3] = np.floor(points.min(0)) - 8
        shape = np.ceil((points.max(0) + 8 - self.affine[:3, 3]) / pitch).astype(int) + 1
        space = Volume(np.broadcast_to(np.uint8(0), shape), self.affine)
        labels = np.zeros(shape, "u1")
        for i, key in enumerate((*BONES, *DISCS), 1):
            labels[revoxelise(meshes[key], space)] = i
        canal = revoxelise(meshes["spinal_canal"], space)
        cord = revoxelise(meshes["spinal_cord"], space)
        self.fields = {
            "labels": labels,
            "dist": ndi.distance_transform_edt((labels == 0) & ~cord).astype("f") * pitch,
            "inside": ndi.distance_transform_edt(canal).astype("f") * pitch,
        }


def inputs(manifest, volumes, base, parent, surface, gold, synthesis):
    run = synthesis_local.check(synthesis)
    verified = synthesis_surface.verify(manifest, volumes, base, parent, surface, gold)
    if run["geometry"] != verified or run["surface_run"] != surface.name:
        raise ValueError("Unmatched surface")
    data, table, (_, core) = frozen(manifest, base, surface)
    guide = check(gold)
    if (
        sealed(gold / "parent.json") != sealed(manifest)
        or not document(gold / "contacts.json")["passed"]
    ):
        raise ValueError("Unmatched V14 context")
    src = surfaces(gold / "assembly.npz")
    meshes = dict(core)
    for k in ("spinal_canal", "spinal_cord"):
        part = guide["parts"][k]
        if part["open"] or State(part["state"]) == State.NOT_RELIABLE:
            raise ValueError("Unavailable search landmark")
        meshes[k] = exported_precision(src[k])
    review = routes.Review(gold, volumes)
    _, local = registered(manifest, volumes, field.SERIES)
    for k, (view, _) in review.views.items():
        if view.axis != 2 or not np.allclose(
            review.first[k], local[k][0].affine, rtol=0, atol=1e-5
        ):
            raise ValueError("Unmatched review plane")
    if sealed(volumes / "source.nii.gz") == sealed(volumes / "t1.nii.gz"):
        raise ValueError("Repeated acquisition")
    old = surfaces(parent / "after.npz")
    region = crop(local["source"][0], np.concatenate([m.points for m in old.values()]))
    affine = region.affine.copy()
    affine[:3, 2] /= ten_core.FACTOR
    expected = (*region.shape[:2], (region.shape[2] - 1) * ten_core.FACTOR + 1)
    image = load_nifti(synthesis / "synthesis.nii.gz")
    lo, hi = run["window"]
    if (
        image.shape != expected
        or not np.allclose(affine, image.affine, rtol=1e-6, atol=1e-5)
        or not np.isfinite(image.data).all()
        or not hi > lo
        or not np.array_equal(np.percentile(region.data, [0.25, 99.8]), [lo, hi])
    ):
        raise ValueError("Unmatched synthesis frame or range")

    def sample(p):
        idx = image.patient_to_index(p.reshape(-1, 3))
        values = ndi.map_coordinates(image.data, idx.T, order=1, cval=np.nan)
        return np.clip((values.reshape(p.shape[:-1]) - lo) / (hi - lo), 0, 1)

    return data, table, core, review, sample, Current(meshes)


def tube(p):
    mesh = exported_precision(bundles.sweep(p, np.full(len(p), RADIUS), count=SIDES))
    line = mesh.points[:-2].reshape(len(p), SIDES, 3).mean(1)
    return mesh, line


def clear_mesh(mesh, line, solids):
    """A sphere about each segment midpoint encloses both rings and all connecting triangles."""
    stats = mesh_stats(mesh)
    if not stats.watertight or stats.signed_volume_mm3 <= 0 or len(self_crossings(mesh)):
        return False
    mid = (line[:-1] + line[1:]) / 2
    rings = mesh.points[:-2].reshape(len(line), SIDES, 3)
    r = np.maximum(
        *(np.linalg.norm(c - mid[:, None], axis=2).max(1) for c in (rings[:-1], rings[1:]))
    )
    # End caps use separate vertices. Include them in the bound after float32 conversion.
    r[[0, -1]] = np.maximum(r[[0, -1]], np.linalg.norm(mesh.points[-2:] - mid[[0, -1]], axis=1))
    for other in solids:
        if np.any(
            (mesh.points.max(0) < other.points.min(0)) | (other.points.max(0) < mesh.points.min(0))
        ):
            continue
        if not np.all(signed_distance_to_surface(mid, other) > r + 0.01):
            return False
    return True


def inspect(review, line, origin, axis, offset):
    hits = []
    for k in ("t1", "source"):
        for h in review.audit(k, line):
            if 9 <= abs((np.asarray(h["xyz"]) - origin) @ axis - offset) <= 24:
                hits.append(h)
    pairs = nerve_path.matches(hits)
    # Score only the two actual contributing intersections in each matched pair.
    lookup = {(h["card"], h["index"]): h["contrast"] for h in hits}
    gains = [min(lookup[a, i], lookup[b, j], 0.26) for a, b, i, j in pairs]
    return {"pairs": pairs, "support": float(sum(gains)), "gains": gains, "hits": hits}


def preserves(before, after):
    def gains(row):
        return {tuple(p[:2]): g for p, g in zip(row["pairs"], row["gains"], strict=True)}

    revised = gains(after)
    return (
        bool(revised)
        and all(revised.get(pair, -1) >= gain - 1e-5 for pair, gain in gains(before).items())
        and after["support"] > before["support"] + 1e-5
    )


def choose(options, review, origin, axis, sign):
    """Rank at export precision. A repeated crossing cannot earn a second vote."""
    candidates = {}
    for name, option in options.items():
        if option["clear"] < 1.85 or option["entry"] < 1.1 or option["aperture"] < 2:
            continue
        prior = np.asarray(option["exit"])
        offset = (prior[0] - origin) @ axis - sign * routes.X[0]
        initial = tube(prior)
        before = inspect(review, initial[1], origin, axis, offset)
        if before["pairs"] or name == "geometry":
            score = (len(before["pairs"]), before["support"], option["aperture"])
            candidates[name] = score, prior, initial, before, offset
    if candidates:
        name = max(candidates, key=lambda k: candidates[k][0])
        return name, *candidates[name][1:]
    return None


def solve(grid, review, sample):
    guides, audit = {}, {}
    obstacles = [m for k, m in grid.meshes.items() if k != "spinal_canal"]

    def clear(x):
        return grid.sample("dist", x)

    for index, (k, sign) in enumerate(((k, s) for k in DISCS[1:] for s in (-1, 1)), 1):
        key = f"guide_{index:02}"
        options = routes.guide(grid, k, sign, review)
        origin, frame = field.axes(grid.meshes[k])
        choice = choose(options, review, origin, frame[0], sign)
        row = audit[key] = {"prior": None, "displayed": False}
        if choice is None:
            row["reason"] = "no_clear_route"
            continue
        name, prior, initial, before, offset = choice
        row["prior"] = name
        proposed, diagnostics = nerve_path.refine(prior, sample, clear)
        row["refinement"] = diagnostics
        revised = tube(proposed)
        after = inspect(review, revised[1], origin, frame[0], offset)
        row.update(before=before, after=after)
        choices = []
        if preserves(before, after):
            choices.append(("refined", revised, after))
        if before["pairs"]:
            choices.append(("prior", initial, before))
        row["reason"] = "geometry" if choices else "no_matched_crossing"
        for kind, (mesh, line), result in choices:
            if clear_mesh(mesh, line, [*obstacles, *guides.values()]):
                guides[key] = mesh
                row.update(displayed=True, reason=kind, pairs=result["pairs"])
                # Reserved for visual review only. These stacks may also inform synthesis.
                row["transverse"] = {k: review.audit(k, line) for k in ("ax3", "ax4", "ax5")}
                break
    return guides, audit


def signatures():
    return {
        str(p.relative_to(LAB)): sha256_file(p)
        for p in (
            Path(__file__),
            HERE / "nerve_path.py",
            HERE / "nerve_context.py",
            HERE / "reconstruct.py",
            HERE / "inputs.py",
            HERE / "elastic.py",
            LAB / "v14/contacts14.py",
            *(LAB / "neural03" / name for name in ("field.py", "routes.py", "bundles.py")),
        )
    }


def layers(table, guides, context):
    # Label numbers are unique within this illustrative export only.
    rows = list(table.structures)
    for k in guides:
        n = k.split("_")[1]
        rows.append(
            Structure(
                label=1,
                key=k,
                clinical_name="Illustrative exit path",
                name_en="Hypothetical exit " + n,
                name_es="Salida hipotética " + n,
                group="03 · Hypothetical paths",
                colour=(255, 174, 39),
                model="Neural 21 guide",
            )
        )
    display = {
        "muscle": ("04 · Muscles", (198, 98, 81)),
        "organ": ("05 · Organs", (184, 127, 181)),
        "vessel": ("06 · Vessels", (109, 155, 207)),
    }
    for row in context.values():
        group, colour = display[row.group]
        rows.append(row.model_copy(update={"group": group, "colour": colour}))
    return StructureTable(
        structures=[row.model_copy(update={"label": n}) for n, row in enumerate(rows, 1)]
    )


def prepare(out, table, parts, clipped, source, audit):
    out.mkdir(mode=0o700)
    files = {"model.glb": reconstruct.glb(out / "model.glb", table, parts, clipped, source)}
    files["audit.json"] = put(out / "audit.json", audit)
    files["plan.json"] = put(
        out / "plan.json",
        {
            "studio": {
                "layout": "groups",
                "material": "atlas",
                "frame_percent": 115,
                "slices": 0,
                "views": ["anterior", "posterior", "left", "superior"],
                "looks": [],
            },
            "cards": [],
            "projection": False,
            "slice_only": False,
            "notice": [
                "Tier D. Amber lines are hypothetical paths. Nerve identity and diameter are unknown.",
                "Nivel D. Las líneas ámbar son hipótesis. Se desconocen la identidad y el diámetro de los nervios.",
            ],
        },
    )
    files["scene-inputs.json"] = put(
        out / "scene-inputs.json",
        {
            "files": files,
            "exporter": sha256_file(LAB.parents[1] / "studio/scene_export.py"),
        },
    )
    with (out / "scene-inputs.sha256").open("x") as f:
        for name, digest in files.items():
            f.write(f"{digest}  {name}\n")


def build(manifest, volumes, base, parent, surface, gold, synthesis, out):
    private_output(out)
    if out.exists():
        raise FileExistsError("Use a fresh destination")
    code = signatures()
    receipt = sealed(synthesis / "run.json")
    data, table, core, review, sample, grid = inputs(
        manifest, volumes, base, parent, surface, gold, synthesis
    )
    print("Verified registered inputs", flush=True)
    guides, rows = solve(grid, review, sample)
    print("Verified guide checks", flush=True)
    seed(gold / "contacts.json")
    context, structs, report = nerve_context.select(manifest, gold, core, guides)
    print("Verified assembly", flush=True)
    if (
        signatures() != code
        or sealed(synthesis / "run.json") != receipt
        or not report["passed"]
        or not guides.keys() == {k for k, r in rows.items() if r["displayed"]}
    ):
        raise ValueError("Unmatched output")
    audit = {
        "synthesis": receipt,
        "surface": sealed(surface / "checked.json"),
        "manifest": sealed(manifest),
        "reference": sealed(gold / "release.json"),
        "sources": {k: sealed(volumes / (k + ".nii.gz")) for k in field.SERIES},
        "curves": rows,
        "context": report,
        "code": code,
        "illustration": True,
        "nerve_identity_verified": False,
        "clinical_validation": False,
    }
    clipped = {k: v["clipped"] for k, v in data["decisions"].items()}
    clipped.update({k: True for k in guides})
    clipped.update({k: v["clipped"] for k, v in report["accepted"].items()})
    prepare(
        out,
        layers(table, guides, structs),
        core | guides | context,
        clipped,
        data["inputs"]["source"],
        audit,
    )
    print("Verified companion inputs", flush=True)


def verify(out):
    private_output(out)
    meta = document(out / "scene-inputs.json")
    checks = document(out / "audit.json")
    marker = out / "checked"
    if (
        not marker.is_file()
        or marker.is_symlink()
        or checks["code"] != signatures()
        or meta["exporter"] != sha256_file(LAB.parents[1] / "studio/scene_export.py")
        or set(meta["files"]) != {"model.glb", "plan.json", "audit.json"}
        or any(sealed(out / k) != v for k, v in meta["files"].items())
        or not checks["context"]["passed"]
        or checks["illustration"] is not True
        or checks["nerve_identity_verified"] is not False
        or checks["clinical_validation"] is not False
        or not (out / "scene.blend").stat().st_size
    ):
        raise ValueError("Unverified scene")
    return sealed(out / "scene.blend")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in (
        "manifest",
        "volumes",
        "base",
        "parent",
        "surface",
        "gold",
        "synthesis",
        "out",
    ):
        parser.add_argument(argument, type=Path)
    build(**vars(parser.parse_args()))
