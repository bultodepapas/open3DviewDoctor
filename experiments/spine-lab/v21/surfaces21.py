"""Display and validate each supported object in a synthetic assembly."""

import numpy as np
from protocol21 import GROUPS, NAMES
from scipy import ndimage as ndi

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.mesh.voxelise import revoxelise
from trasluz.verify.roundtrip import check_roundtrips

COLOURS = (
    (233, 215, 176),
    (43, 158, 191),
    (142, 232, 210),
    (255, 179, 43),
    (206, 157, 227),
    (189, 83, 87),
    (109, 132, 218),
)
SPANISH = ("Hueso", "Disco", "Cartílago", "Nervio", "Tendón", "Músculo", "Órgano")


def identity(key):
    family = next(i for i, keys in enumerate(GROUPS) if key in keys)
    index = GROUPS[family].index(key) + 1
    return family, f"{NAMES[family]}_{index:02d}", f"{SPANISH[family]} {index}"


def table_for(order):
    items = []
    for step, key in enumerate(order, 1):
        family, name, spanish = identity(key)
        items.append(
            Structure(
                label=key,
                key=name,
                clinical_name=f"Synthetic {name}",
                name_en=f"Proxy {name}",
                name_es=f"{spanish} · sintético",
                group=f"{step:02d} {spanish}",
                colour=COLOURS[family],
                model="V21 synthetic",
            )
        )
    return StructureTable(structures=items)


def surfaces(arr, order):
    if set(np.unique(arr)) != {0, *order}:
        raise ValueError("Unexpected display labels")
    # Use a fixed extraction order across methods. Only the collection names
    # in the exported scene reflect the sequence in which parts were locked.
    table = table_for(sorted(order))
    grid = Volume(arr, np.eye(4))
    models = build_meshes(grid, table, DisplayParameters()).meshes
    parts = {s.key: (models[s.key].display, s.label) for s in table.structures}
    checks = check_roundtrips(parts, grid)
    failed = [f"{k}/{g.check}" for k, res in checks.items() for g in res.gates if g.stops_pipeline]
    for name, (mesh, key) in parts.items():
        mask = revoxelise(mesh, grid)
        # Equality of every individual mask also rules out overlaps on this grid.
        if not np.array_equal(mask, arr == key):
            failed.append(f"{name}/roundtrip_changed")
        if ndi.label(mask)[1] != 1:
            failed.append(f"{name}/components")
    return parts, failed
