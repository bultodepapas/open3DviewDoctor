"""Write only the default model, carrying per-surface provenance into the GLB."""

import sys
import tempfile
from pathlib import Path

from canonical import document, folder, match_mesh, put, sealed, surfaces
from export12 import append_sheets

from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Structure, StructureTable, Tier
from trasluz.export import GlbStructure, read_glb, write_glb


def item(key, mesh, d, table, lineage, extra_label):
    color = tuple(round(x * 255) for x in d["color"])
    if key in table:
        structure = table[key].model_copy(update={"colour": color})
        original = lineage["parts"][key]
        if key in lineage.get("display_repairs", {}):
            facts = {
                "origin": "illustrated",
                "display_repair": True,
                "original_tier": original["tier"],
                "original_state": original["state"],
            }
            structure = structure.model_copy(
                update={"model": structure.model + " · display repair"}
            )
        else:
            facts = {**original["facts"], "origin": "measured"}
    else:
        # GLB-only inventory identifiers never enter the voxel label table.
        if key not in lineage["context"]:
            raise ValueError("Unknown addition")
        structure = Structure(
            label=extra_label,
            key=key,
            clinical_name=key,
            name_en=d["label"],
            name_es=d["label"],
            group=d["layer"],
            colour=color,
            model="V13 · inferred partial context",
        )
        facts = {"origin": "inferred", "surface_only": True}
    if facts["origin"] != "measured" and (d["tier"] != "D" or d["state"] != State.CARE.value):
        raise ValueError("Non-pipeline surface upgraded")
    facts.update(open=d["open"], scope=d["scope"])
    return GlbStructure(
        structure, mesh, Tier(d["tier"]), State(d["state"]), partial=d["clipped"], mesh_facts=facts
    )


def export(out):
    verified = document(out / "reopened.json")
    if (
        verified["hash"] != sealed(out / "anatomia.blend")
        or not verified["intersections"]["passed"]
        or any(sealed(out / name) != digest for name, digest in verified["inputs"].items())
    ):
        raise ValueError("Unverified scene")
    g = document(out / "guide.json")
    lineage = document(out / "lineage.json")
    table = {
        s.key: s
        for s in StructureTable.model_validate(document(out / "structures.json")).structures
    }
    start = max(s.label for s in table.values()) + 1
    parts = surfaces(out / "assembly.npz")
    if set(parts) != set(lineage["parts"]) | set(lineage["context"]):
        raise ValueError("Inventory mismatch")
    nodes = [
        item(k, m, g["parts"][k], table, lineage, start + i)
        for i, (k, m) in enumerate(parts.items())
    ]
    solids = [i for i in nodes if not i.mesh_facts["open"]]
    sheets = [i for i in nodes if i.mesh_facts["open"]]
    destination = out / "anatomia.glb"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        path = Path(tmp) / "anatomia.glb"
        if write_glb(
            solids,
            path,
            asset_extras={
                "experimental": True,
                "edition": "V14",
                "use": "Surface display only. Measurements require original voxel labels.",
                "inferred_attachments": False,
            },
        ):
            raise ValueError("Omitted geometry")
        path.write_bytes(append_sheets(path.read_bytes(), sheets))
        check, asset = read_glb(path)
        if check.keys() != parts.keys() or "fidelity_report_sha256" in asset:
            raise ValueError("Wrong scene")
        errors = {}
        for n in nodes:
            k = n.structure.key
            record = check[k].extras
            if (
                record["mesh"] != n.mesh_facts
                or record["state"] != n.state.value
                or record["tier"] != n.tier.value
                or record["partial"] != n.partial
            ):
                raise ValueError("Metadata changed")
            errors[k] = match_mesh(parts[k], check[k])
        with destination.open("xb") as dest:
            dest.write(path.read_bytes())
    put(
        out / "export.json",
        {
            "hash": write_sidecar(destination),
            "errors_mm": errors,
            "source": verified["hash"],
            "assembly": sealed(out / "assembly.npz"),
        },
    )
    print("GLB parts", len(parts), "max LPS error", max(errors.values()))


if __name__ == "__main__":
    export(folder(sys.argv[1]))
