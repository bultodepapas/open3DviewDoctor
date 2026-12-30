"""Prepare or verify the two offline Cord 22 Blender jobs. No input is modified."""

import argparse
import os
from pathlib import Path

import cord_fit
import elastic
import nerve_local as neural
import numpy as np
import reconstruct
from assess import private_output
from inputs import CORE, FIT, LAB, TEST, exported_precision, registered
from reference import BONES, check, document, put, sealed, surfaces

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.structures import State, Structure, StructureTable, Tier
from trasluz.core.volume import load_nifti
from trasluz.export.glb import read_glb
from trasluz.mesh import TriangleMesh
from trasluz.simulate.section import contours, plane_of
from trasluz.verify.roundtrip import check_roundtrip

CORD = "spinal_cord"
JOBS = ("cord", "context")
EXPORTER = LAB.parents[1] / "studio/scene_export.py"


def signatures():
    files = [
        Path(__file__),
        Path(cord_fit.__file__),
        Path(neural.__file__),
        LAB / "gold07/check07.py",
        LAB / "gold/reference.py",
        LAB / "gold/propose.py",
    ]
    return neural.signatures() | {str(p.relative_to(LAB)): sha256_file(p) for p in files}


def sources(gold, volumes, parent):
    scene = neural.verify(parent)
    audit = document(parent / "audit.json")
    hashes = {k: sealed(volumes / (k + ".nii.gz")) for k in FIT + TEST}
    if (
        sealed(gold / "parent.json") != audit["manifest"]
        or sealed(gold / "release.json") != audit["reference"]
        or not document(gold / "contacts.json")["passed"]
        or hashes != audit["sources"]
        or len(set(hashes.values())) != len(hashes)
    ):
        raise ValueError("Unmatched registration, previous scene or acquisitions")
    guide = check(gold)
    part = guide["parts"][CORD]
    if (
        guide["assembly"] != audit["context"]["assembly"]
        or part["open"]
        or part["origin"] not in ("main", "display_repair")
        or State(part["state"]) == State.NOT_RELIABLE
    ):
        raise ValueError("Unavailable source surface")
    return {
        "scene": scene,
        "parent": sealed(parent / "model.glb"),
        "manifest": audit["manifest"],
        "reference": audit["reference"],
        "sources": hashes,
        "assembly": guide["assembly"],
    }


def context_layers(parent):
    """Only spine and hypothetical guides. Retain display names and clipping flags."""
    audit = document(parent / "audit.json")
    nodes, meta = read_glb(parent / "model.glb")
    paths = {k for k, v in audit["curves"].items() if v["displayed"]}
    expected = set(CORE) | paths | audit["context"]["accepted"].keys()
    if (
        meta["illustration"] is not True
        or meta["measured"] is not False
        or meta["source_sha256"] != audit["sources"]["source"]
        or nodes.keys() != expected
        or {CORD, "spinal_canal"} & expected
    ):
        raise ValueError("Unmatched context")
    meshes, rows, clipped = {}, [], {}
    for k in (*CORE, *sorted(paths)):
        node = nodes[k]
        e = node.extras
        if e["key"] != k or e["tier"] != Tier.D.value or e["state"] != State.CARE.value:
            raise ValueError("Invalid context layer")
        meshes[k] = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
        clipped[k] = e["partial"]
        colour = (255, 174, 39) if k in paths else (235, 215, 183) if k in BONES else (49, 161, 171)
        rows.append(
            Structure(
                label=len(rows) + 2,
                colour=colour,
                **{
                    key: e[key]
                    for key in (
                        "key",
                        "clinical_name",
                        "name_en",
                        "name_es",
                        "group",
                        "model",
                        "side",
                        "snomed_code",
                    )
                },
            )
        )
    return meshes, rows, clipped


def select(mesh, proposal, labels, label, context):
    """Recheck the exact coordinates sent to the scene, even for an identity edit."""
    rejections = []
    factors = (1.0, 0.5, 0.25, 0.0) if proposal.motion.any() else (0.0,)
    for factor in factors:
        candidate = exported_precision(
            TriangleMesh(mesh.points + factor * proposal.motion, mesh.triangles)
        )
        try:
            edit = reconstruct.check_preserved_edit(
                mesh, candidate, proposal.allowed, cord_fit.BOUND
            )
            result = check_roundtrip(candidate, labels, label, CORD)
            if not result.passed:
                raise ValueError("Source label round trip failed")
            contacts = reconstruct.validate({CORD: candidate, **context})
        except ValueError as exc:
            if not factor:
                raise
            rejections.append([factor, str(exc)])
            continue
        return candidate, {
            "factor": factor,
            "edit": edit,
            "rejections": rejections,
            "gates": [g.model_dump(mode="json") for g in result.gates],
            "contacts": contacts,
            "registration_veto": proposal.registration_veto,
        }
    raise ValueError("No admissible surface")


def solve(gold, volumes, context):
    mesh = exported_precision(surfaces(gold / "assembly.npz")[CORD])
    table = StructureTable.model_validate(document(gold / "structures.json"))
    label = table.by_key(CORD).label
    labels = load_nifti(gold / "labels.nii.gz")
    if not np.issubdtype(labels.data.dtype, np.integer) or not np.any(labels.data == label):
        raise ValueError("Missing original mask")
    _, local = registered(gold / "parent.json", volumes, FIT + TEST)
    locked = reconstruct.locks(mesh, context.values(), labels, label)

    def slabs(keys):
        return [elastic.Slab.prepare(*local[k]) for k in keys]

    proposal = cord_fit.fit(mesh, slabs(FIT), locked, slabs(TEST))
    result, report = select(mesh, proposal, labels, label, context)
    return (
        result,
        report,
        local,
        {
            "proposed": proposal.motion,
            "applied": result.points - mesh.points,
            "locked": proposal.locked,
            "allowed": proposal.allowed,
            "fit": proposal.votes,
            "review": proposal.test_votes,
        },
    )


def reference_card(mesh, image, thickness):
    """Take a native plane with a large section. Use pixel edges for the UV rectangle."""
    indices = image.patient_to_index(mesh.points)[:, 2]
    begin = max(0, int(np.ceil(indices.min())))
    end = min(image.shape[2], int(np.floor(indices.max())) + 1)
    best = 0.0
    chosen = None
    for k in range(begin, end):
        rings = contours(mesh, plane_of(image, 2, k, thickness))
        area = sum(
            abs(np.dot(x[:-1], y[1:]) - np.dot(y[:-1], x[1:])) for x, y in (r.T for r in rings)
        )
        if area <= best:
            continue
        points = np.vstack(rings)
        if np.any(points < -0.5) or np.any(points > np.array(image.shape[:2]) - 0.5):
            continue
        chosen = (k, points)
        best = area
    if chosen is None:
        return None
    k, points = chosen
    pad = np.ceil(15 / np.array(image.spacing[:2])).astype(int)
    lo = np.maximum(0, np.floor(points.min(axis=0)).astype(int) - pad)
    hi = np.minimum(image.shape[:2], np.ceil(points.max(axis=0)).astype(int) + pad + 1)
    x0, y0 = lo
    x1, y1 = hi
    crop = image.data[x0:x1, y0:y1, k].T.astype(float)
    dark, light = np.percentile(crop, [0.25, 99.8])
    if not light > dark:
        return None
    pixels = np.clip((crop - dark) / (light - dark), 0, 1).astype("f")
    uv = [[x - 0.5, y - 0.5, k] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    corners = image.index_to_patient(np.array(uv)) / 1000
    return (
        pixels,
        corners.tolist(),
        {
            "plane": k,
            "begin": lo.tolist(),
            "end": hi.tolist(),
            "window": [float(dark), float(light)],
        },
    )


def prepare(folder, mesh, source, references, context, rows, clipped):
    folder.mkdir(mode=0o700)
    cord = Structure(
        key=CORD,
        label=1,
        clinical_name="Spinal cord",
        name_en="Spinal cord (partial estimate)",
        name_es="Médula espinal (estimación parcial)",
        group="00 · Spinal cord / Médula espinal",
        colour=(255, 228, 119),
        model="Cord 22 illustration",
    )
    table = StructureTable(structures=[cord, *rows])
    digest = reconstruct.glb(
        folder / "model.glb", table, {CORD: mesh, **context}, {CORD: True, **clipped}, source
    )
    files = {"model.glb": digest}
    cards = []
    for i, (pixels, corners, _) in enumerate(references):
        name = f"card{i}.npy"
        with (folder / name).open("xb") as f:
            np.save(f, pixels, allow_pickle=False)
        files[name] = write_sidecar(folder / name)
        cards.append(corners)
    notice = [
        "Tier D. Partial spinal cord estimate. The ends are display limits. No clinical validation.",
        "Nivel D. Estimación parcial de la médula espinal. Los extremos son límites de visualización. Sin validación clínica.",
    ]
    if context:
        notice[0] += " Amber paths are hypothetical."
        notice[1] += " Las trayectorias ámbar son hipotéticas."
    files["plan.json"] = put(
        folder / "plan.json",
        {
            "studio": {
                "layout": "groups",
                "material": "atlas",
                "frame_percent": 116,
                "slices": len(cards),
                "views": ["posterior", "anterior", "left", "superior"],
                "looks": [],
            },
            "cards": cards,
            "projection": False,
            "slice_only": False,
            "notice": notice,
        },
    )
    files["scene-inputs.json"] = put(
        folder / "scene-inputs.json", {"files": files, "exporter": sha256_file(EXPORTER)}
    )
    with (folder / "scene-inputs.sha256").open("x") as f:
        for name, digest in files.items():
            f.write(f"{digest}  {name}\n")
    return files["scene-inputs.json"]


def build(gold, volumes, parent, out):
    private_output(out)
    if out.exists():
        raise FileExistsError("Use a fresh output directory")
    code = signatures()
    receipts = sources(gold, volumes, parent)
    context, rows, clipped = context_layers(parent)
    mesh, report, local, fields = solve(gold, volumes, context)
    references = []
    for key in ("source", "t1", "cross"):
        card = reference_card(mesh, *local[key])
        if card is not None:
            pixels, corners, info = card
            references.append((pixels, corners, {"series": key, **info}))
    if not references or code != signatures() or receipts != sources(gold, volumes, parent):
        raise ValueError("Missing reference planes or inputs changed")
    out.mkdir(mode=0o700)
    source = receipts["sources"]["source"]
    jobs = {
        "cord": prepare(out / "cord", mesh, source, references, {}, [], {}),
        "context": prepare(out / "context", mesh, source, [], context, rows, clipped),
    }
    with (out / "fields.npz").open("xb") as f:
        np.savez_compressed(f, **fields)
    put(
        out / "audit.json",
        {
            "inputs": receipts,
            "fit": list(FIT),
            "review": list(TEST),
            "cards": [c[2] for c in references],
            "selection": report,
            "fields": write_sidecar(out / "fields.npz"),
            "jobs": jobs,
            "code": code,
            "illustration": True,
            "partial": True,
            "clinical_validation": False,
        },
    )


def verify_job(folder, expected, count):
    marker = folder / "checked"
    if (
        folder.is_symlink()
        or not marker.is_file()
        or marker.is_symlink()
        or sealed(folder / "scene-inputs.json") != expected
    ):
        raise ValueError("Missing Blender check or changed job")
    job = document(folder / "scene-inputs.json")
    files = {"model.glb", "plan.json"} | {f"card{i}.npy" for i in range(count)}
    if (
        job["exporter"] != sha256_file(EXPORTER)
        or job["files"].keys() != files
        or any(sealed(folder / name) != job["files"][name] for name in files)
        or len(document(folder / "plan.json")["cards"]) != count
        or not (folder / "scene.blend").stat().st_size
    ):
        raise ValueError("Incomplete or altered Blender job")
    return sealed(folder / "scene.blend")


def verify(out):
    private_output(out)
    audit = document(out / "audit.json")
    if (
        audit["code"] != signatures()
        or not audit["selection"]["contacts"]["passed"]
        or not audit["cards"]
        or audit["fields"] != sealed(out / "fields.npz")
        or audit["illustration"] is not True
        or audit["partial"] is not True
        or audit["clinical_validation"] is not False
    ):
        raise ValueError("Unverified illustration")
    scenes = {
        name: verify_job(
            out / name, audit["jobs"][name], len(audit["cards"]) if name == "cord" else 0
        )
        for name in JOBS
    }
    focus, context = [read_glb(out / name / "model.glb")[0] for name in JOBS]
    if (
        set(focus) != {CORD}
        or context.keys() != audit["selection"]["contacts"]["parts"].keys()
        or focus[CORD].extras["partial"] is not True
        or focus[CORD].extras != context[CORD].extras
        or not np.array_equal(focus[CORD].points, context[CORD].points)
        or not np.array_equal(focus[CORD].triangles, context[CORD].triangles)
    ):
        raise ValueError("Different cord geometry")
    expected = {"audit": sealed(out / "audit.json"), "scenes": scenes}
    path = out / "checked.json"
    if path.exists():
        if document(path) != expected:
            raise ValueError("Changed Blender scene")
        return sealed(path)
    return put(path, expected)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    job = commands.add_parser("prepare")
    for key in ("gold", "volumes", "parent", "out"):
        job.add_argument(key, type=Path)
    commands.add_parser("verify").add_argument("out", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        build(args.gold, args.volumes, args.parent, args.out)
    else:
        verify(args.out)
