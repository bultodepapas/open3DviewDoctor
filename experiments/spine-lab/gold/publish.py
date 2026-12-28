"""Export a research-only LPS assembly, then bind each prior trial to the same native source."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from decide_gold import frozen
from reference import DISCS, LAB, document, put, sealed, surfaces

# isort: split
from benchmark import compare
from canonical import match_mesh
from export12 import append_sheets

from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbStructure, read_glb, write_glb


def export(out):
    info = frozen(out)
    edition = info.get("edition", "GOLD 01")
    scene = document(out / "gold-reopened.json")
    if (
        scene["hash"] != sealed(out / "gold.blend")
        or (edition in ("GOLD 02", "GOLD 03") and not scene["neural"]["passed"])
        or (edition == "GOLD 03" and not scene["sections"]["passed"])
        or not scene["visibility"]["passed"]
        or any(sealed(out / k) != v for k, v in scene["inputs"].items())
    ):
        raise ValueError("Unaudited Blender scene")
    meta = document(out / "guide.json")["parts"]
    parts = surfaces(out / "gold.npz")
    if parts.keys() != meta.keys():
        raise ValueError("Inventory changed")
    solids = []
    sheets = []
    for j, (k, m) in enumerate(parts.items()):
        d = meta[k]
        structure = Structure(
            label=1000 + j,
            key=k,
            clinical_name=k,
            name_en=k.replace("_", " "),
            name_es=d["label"],
            group=d["layer"],
            colour=tuple(round(a * 255) for a in d["color"]),
            model=edition + " · Illustration",
        )
        facts = {
            "origin": "inferred",
            "measured": False,
            "open": d["open"],
            "edited": k in info["changed"],
            "scope": d["scope"],
            "review": info["review"].get(k, "Source geometry"),
        }
        item = GlbStructure(
            structure, m, Tier.D, State.CARE, partial=d["clipped"], mesh_facts=facts
        )
        (sheets if d["open"] else solids).append(item)
    target = out / "gold.glb"
    with TemporaryDirectory(dir=out) as td:
        f = Path(td) / "gold.glb"
        extras = {
            "experimental": True,
            "edition": edition,
            "source_sha256": info["volume"],
            "manifest_sha256": sealed(out / "gold.json"),
            "use": "Experimental display only. No clinical authority.",
        }
        if write_glb(solids, f, asset_extras=extras):
            raise ValueError("Omitted surface")
        f.write_bytes(append_sheets(f.read_bytes(), sheets))
        nodes, asset = read_glb(f)
        if nodes.keys() != parts.keys() or any(asset[k] != v for k, v in extras.items()):
            raise ValueError("Export differs")
        errors = {}
        for k, m in parts.items():
            rec = nodes[k].extras
            if (
                rec["tier"] != "D"
                or rec["state"] != State.CARE.value
                or rec["mesh"]["measured"]
                or rec["partial"] != meta[k]["clipped"]
            ):
                raise ValueError("Unexpected metadata")
            errors[k] = match_mesh(m, nodes[k])
        with target.open("xb") as handle:
            handle.write(f.read_bytes())
    put(
        out / "gold-export.json",
        {
            "scene": scene["hash"],
            "source": info["volume"],
            "glb": write_sidecar(target),
            "gold": sealed(out / "gold.json"),
            "errors_mm": errors,
        },
    )


def past(base, v15, v16):
    # Bind every comparison to its verified V14 ancestor, reviewed run and GLB.
    sys.path[:0] = [str(LAB / "v16"), str(LAB / "v15")]
    from evaluate import bound
    from export16 import reopen
    from pack16 import confirm

    confirm(base, v15, v16)
    bound(v15, base)
    reopen(base, v15, v16)
    original = base / "anatomia.glb"
    stamp = sealed(base / "manifest.json")
    if sealed(original) != document(base / "manifest.json")["files"]["anatomia.glb"]:
        raise ValueError("V14 changed")
    yield "V14", original, document(base / "registration.json")["stacks"]["source"]["hash"]
    for c in "ABCDE":
        item = document(v15 / c / "checked.json")
        yield c, v15 / c / "model.glb", item["source"]
    for c in "FGH":
        item = document(v16 / c / "edition.json")
        if item["reference"] != stamp:
            raise ValueError("Different study")
        for suffix, tag in (("1", "first"), ("2", "second"), ("", ".")):
            yield c + suffix, v16 / c / tag / "model.glb", item["source"]


def compare_all(out, base, v15, v16):
    info = frozen(out)
    if (
        sealed(base / "manifest.json") != info["source"]
        or sealed(out / "gold.glb") != document(out / "gold-export.json")["glb"]
    ):
        raise ValueError("Parent mismatch")
    report = {}
    for c, f, digest in past(base, v15, v16):
        result = compare(out / "gold.glb", f, out / "disc-keys.json", info["volume"], digest)
        if list(result["parts"]) != list(DISCS) or result["missing"]:
            raise ValueError("Incomplete comparison")
        report[c] = result
        print(
            c,
            round(result["aggregate"]["assd_mm"], 3),
            round(result["aggregate"]["within_fraction"], 3),
            flush=True,
        )
    put(out / "comparison.json", report)


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 2:
        export(Path(sys.argv[1]))
    else:
        compare_all(*map(Path, sys.argv[1:]))
