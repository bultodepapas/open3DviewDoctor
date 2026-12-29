"""Common display surfaces and deterministic checks for five synthetic object families."""

import numpy as np
from protocol20 import GROUPS, NAMES
from scipy import ndimage as ndi

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.mesh.voxelise import revoxelise
from trasluz.verify.roundtrip import check_roundtrips

COLOURS = ((232, 215, 178), (92, 188, 204), (255, 184, 55), (190, 82, 86), (150, 122, 196))
SPANISH = ("Huesos", "Discos", "Nervios", "Músculos", "Órganos")


def table_for(arr):
    present = set(np.unique(arr))
    items = []
    for group, keys in enumerate(GROUPS):
        for index, key in enumerate(keys, 1):
            if key not in present:
                continue
            name = f"{NAMES[group]}_{index}"
            items.append(
                Structure(
                    label=key,
                    key=name,
                    clinical_name=f"Synthetic {name}",
                    name_en=f"Proxy {name}",
                    name_es=f"{SPANISH[group]} {index} · sintético",
                    group=f"{group + 1:02d} {SPANISH[group]}",
                    colour=COLOURS[group],
                    model="V20 synthetic",
                )
            )
    return StructureTable(structures=items)


def surfaces(arr, truth):
    table = table_for(arr)
    grid = Volume(arr, np.eye(4))
    models = build_meshes(grid, table, DisplayParameters()).meshes
    parts = {s.key: (models[s.key].display, s.label) for s in table.structures}
    checks = check_roundtrips(parts, grid)
    failed = [f"{k}/{g.check}" for k, res in checks.items() for g in res.gates if g.stops_pipeline]
    occupied = np.zeros_like(arr)
    for name, (mesh, key) in parts.items():
        mask = revoxelise(mesh, grid)
        if np.any(occupied[mask]):
            failed.append(f"{name}/overlap")
        if ndi.label(mask)[1] != ndi.label(truth == key)[1]:
            failed.append(f"{name}/components")
        occupied[mask] = key
    if set(np.unique(arr)) != set(np.unique(truth)):
        failed.append("label_set")
    if np.any(occupied != arr):
        failed.append("roundtrip_changed")
    return parts, failed
