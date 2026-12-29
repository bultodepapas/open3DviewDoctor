"""Read only the staged prediction, linked structure table and checked scanner frames."""

import json
import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "gold"))
from propose import local_views
from reference import CORE, FIT, TEST, document, load_views, sealed

from trasluz.core.hashing import sha256_file
from trasluz.core.structures import State, StructureTable
from trasluz.core.volume import load_nifti
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes
from trasluz.segment.spine import names_of


def read_inputs(manifest, base):
    meta = document(manifest)
    root = manifest.parent
    if meta["edition"] != "V14" or any(
        meta["files"][name] != sealed(root / name)
        for name in ("registration.json", "guide.json", "structures.json", "cards.json")
    ):
        raise ValueError("Unbound registration or inventory")
    stacks = document(root / "registration.json")["stacks"]
    receipt = base / "registration.json"
    staged = json.loads(receipt.read_bytes())["inputs"]
    source = stacks["source"]
    if (
        not source["accepted"]
        or not np.allclose(source["matrix"], np.eye(4), atol=1e-6, rtol=0)
        or source["hash"] != staged["source.nii.gz"]
        or staged["native.nii.gz"] != sha256_file(base / "native.nii.gz")
    ):
        raise ValueError("Unmatched prediction, series or frame")
    labels = load_nifti(base / "native.nii.gz")
    guide = document(root / "guide.json")["parts"]
    lookup = StructureTable.model_validate(document(root / "structures.json"))
    if not np.issubdtype(labels.data.dtype, np.integer):
        raise ValueError("Expected integer predicted labels")
    identifiers = {k: n for n, k in names_of(set(map(int, np.unique(labels.data)))).items()}
    items = []
    for key in CORE:
        if (
            key not in identifiers
            or key not in guide
            or guide[key]["origin"] not in ("main", "display_repair")
        ):
            raise ValueError("Incompatible level inventory")
        if State(guide[key]["state"]) == State.NOT_RELIABLE:
            raise ValueError("Blocked source part")
        disc = key.startswith("intervertebral_disc_")
        items.append(
            lookup.by_key(key).model_copy(
                update={
                    "label": identifiers[key],
                    "group": "02 · Discos" if disc else "01 · Huesos",
                    "colour": (49, 161, 171) if disc else (235, 215, 183),
                }
            )
        )
    provenance = {
        "source": source["hash"],
        "manifest": sealed(manifest),
        "registration": sha256_file(receipt),
        "prediction": staged["native.nii.gz"],
        "fit": list(FIT),
        "audit": list(TEST),
    }
    return labels, StructureTable(structures=items), provenance


def registered(manifest, volumes, keys):
    stacks = document(manifest.parent / "registration.json")["stacks"]
    for key in keys:
        thickness = stacks[key].get("thickness")
        if not thickness or not np.isfinite(thickness) or thickness <= 0:
            raise ValueError("Missing physical slice thickness")
    views = load_views(manifest.parent, volumes, keys)
    if not all(np.isfinite(view.image.data).all() for view, _ in views.values()):
        raise ValueError("Invalid input intensities")
    return views, dict(zip(views, local_views(views), strict=True))


def exported_precision(mesh):
    # One conversion to the float32 metres used by GLB and Blender.
    return TriangleMesh((mesh.points / 1000).astype("f").astype(float) * 1000, mesh.triangles)


def initial(labels, table, iterations=150):
    wanted = [item.label for item in table.structures]
    grid = labels.with_data(np.where(np.isin(labels.data, wanted), labels.data, 0))
    models = build_meshes(grid, table, DisplayParameters(iterations=iterations)).meshes
    if set(models) != {s.key for s in table.structures}:
        raise ValueError("Incomplete coverage")
    return (
        {k: exported_precision(m.display) for k, m in models.items()},
        {k: m.touches_scan_edge for k, m in models.items()},
    )
