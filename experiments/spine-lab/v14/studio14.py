"""Three mutually exclusive models in one patient frame. Run only via lab.sh."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v13"))
from studio13 import anatomy, arrays, build, checked, drive, render, set_control, world

START = """V14   /   Canonical display and experimental alternatives

Private review. The original voxel labels and structure table are authoritative.
Only pipeline objects carry their source tier and review status. The extra
context is inferred, has no voxel labels and is excluded from measurements.
Some borders of adjacent pipeline surfaces share points. Keep those shared.
All levels are estimates. Partial objects may end abruptly at image boundaries.

Scene Properties > Custom Properties
Model_view   0   Pipeline geometry plus complementary V13 context (default)
             1   Entire experimental V13 review
             2   V13 with illustrative attachment zones
Show_context 0   Hide the complementary surfaces in all views
             1   Show them, including partial inferred open sheets
Use the view selector to switch complete sets. Never copy the experimental
discs into the pipeline spine. Their neighbouring structures differ.
MR_card      0   Hide planes. Use the index below with Solid > Texture.
MR_volume    0   Hide signal stacks. Choose a stack in Rendered shading.
The Image Editor also holds unlinked images without geometric claims.
No scripts need to be enabled.

"""


def read(name):
    checked(name)
    return json.loads(Path(name).read_bytes())


def add_variants(scene, guide):
    scene["Model_view"] = 0
    scene.id_properties_ui("Model_view").update(
        min=0, max=2, description="0 Canonical | 1 V13 reviewed | 2 V13 inferred attachment"
    )
    scene["Show_context"] = 1
    scene.id_properties_ui("Show_context").update(
        min=0, max=1, description="Show the inferred context layers"
    )
    source = read("lineage.json")
    scene["Voxel_labels_SHA256"] = source["sha256"]["segment/labels.nii.gz"]
    scene["Structure_table_SHA256"] = source["sha256"]["segment/structures.json"]
    scene["Source_SHA256"] = source["source"]

    def setup(obj, role, field, hide, meta):
        obj["Version"] = role
        obj["Tier"] = meta["tier"]
        obj["State"] = meta["state"]
        for prop in ("hide_render", "hide_viewport"):
            drive(scene, obj, prop, field, hide)

    for key, meta in guide["parts"].items():
        ob = scene.objects[key]
        if key in guide["context"]:
            setup(ob, "Context", "Show_context", "setting == 0", meta)
        else:
            setup(ob, "Pipeline", "Model_view", "setting != 0", meta)

    alternate, extended = arrays("alternate.npz"), arrays("envelope.npz")
    for name, items in (("Review", alternate), ("Illustration", extended)):
        group = bpy.data.collections.new("V13 · " + name)
        scene.collection.children.link(group)
        for key, pair in items.items():
            meta = guide["alternate"][key].copy()
            if name == "Illustration":
                meta.update(scope="Inferred attachment envelope", origin="inferred")
            label = name + " · " + key
            anatomy(group, label, meta, pair)
            obj = group.objects[label]
            obj["Part"] = key
            hide = (
                "setting != 2"
                if name == "Illustration"
                else "setting != 1"
                if key in extended
                else "setting == 0"
            )
            setup(obj, name, "Model_view", hide, meta)
    return alternate, extended


def verify(sc, guide, parts, others):
    alternative, envelope = others
    if sc["Model_view"] != 0 or sc["Show_context"] != 1:
        raise ValueError("Unexpected initial model")
    context = {k: parts[k] for k in guide["context"]}
    pipeline = {k: v for k, v in parts.items() if k not in context}
    expected = {
        "Pipeline": pipeline,
        "Context": context,
        "Review": alternative,
        "Illustration": envelope,
    }
    inventory = [ob for ob in sc.objects if "Part" in ob]
    errors = {}
    counts = {}
    for mode in range(3):
        set_control(sc, "Model_view", mode)
        for enabled in (1, 0):
            deps = set_control(sc, "Show_context", enabled)
            active = {}
            for ob in inventory:
                role, key = ob["Version"], ob["Part"]
                want = (
                    enabled
                    and role == "Context"
                    or role == "Pipeline"
                    and mode == 0
                    or role == "Review"
                    and (mode == 1 or mode == 2 and key not in envelope)
                    or role == "Illustration"
                    and mode == 2
                )
                if ob.visible_get() != bool(want) or ob.hide_render == bool(want):
                    raise ValueError("Mutual exclusion failed " + ob.name)
                if not want:
                    continue
                if key in active:
                    raise ValueError("Duplicate visible anatomy " + key)
                active[key] = ob
                v, f = expected[role][key]
                p = world(ob, deps)
                tri = np.empty(f.shape, "i")
                ob.evaluated_get(deps).data.loops.foreach_get("vertex_index", tri.ravel())
                err = float(np.linalg.norm(v - p, axis=1).max())
                if not np.isfinite(err) or err > 0.0002 or not np.array_equal(tri, f):
                    raise ValueError("Geometry changed " + key)
                errors[ob.name] = max(errors.get(ob.name, 0), err)
            keys = set(pipeline if mode == 0 else alternative)
            if enabled:
                keys.update(context)
            if keys != active.keys():
                raise ValueError("Wrong view")
            counts[f"{mode}-{enabled}"] = len(keys)
            print("Reopened and checked", mode, enabled, len(keys), flush=True)
    if len(errors) != sum(map(len, expected.values())):
        raise ValueError("Unverified geometry")
    return errors, {
        "passed": True,
        "states": counts,
        "method": "Digest-bound source audit and exact topology on reopen",
    }


def assemble():
    guide = read("guide.json")
    report = read("contacts.json")
    cards = read("cards.json")
    volumes = read("volumes.json")
    names = [
        *guide["inputs"],
        "guide.json",
        "cards.json",
        "volumes.json",
        "registration.json",
        "contacts.json",
        "labels.nii.gz",
        "structures.json",
        *[c["file"] for c in cards],
        *[v["file"] for v in volumes.values()],
    ]
    hashes = {name: checked(name) for name in names}
    if not report["passed"] or any(hashes[k] != v for k, v in report["inputs"].items()):
        raise ValueError("Missing or outdated contact audit")
    if any(hashes[k] != v for k, v in guide["inputs"].items()):
        raise ValueError("Changed source")
    lineage = read("lineage.json")
    if any(
        hashes[k] != lineage["sha256"]["segment/" + k] for k in ("labels.nii.gz", "structures.json")
    ):
        raise ValueError("Changed voxel reference")
    build(
        guide,
        arrays("assembly.npz"),
        volumes,
        cards,
        hashes,
        title="V14 · Canonical",
        instructions=START,
        add_variants=add_variants,
        check_variants=verify,
    )


if __name__ == "__main__":
    if sys.argv[1] == "build":
        assemble()
    else:
        render(sys.argv[1])
