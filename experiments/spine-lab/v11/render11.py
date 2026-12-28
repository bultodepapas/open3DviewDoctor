"""Render the verified V11 Pass 2 surface with the archived orthographic camera and light rig."""

import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB / "transfer10"), str(LAB / "v6"), str(LAB / "v10")]
from portrait10 import check_png, finish
from render import DEST, INPUTS, SIZE, compose
from studio11 import MIX, PASS_KEY
from validate_scene import sha, world

from studio import checked


def load_verified():
    digests = {name: checked(name) for name in INPUTS}
    report = json.loads(Path("reopened.json").read_text())
    guide = json.loads(Path("guide.json").read_text())
    if (
        report["hash"] != digests["anatomia.blend"]
        or report["inputs"]["guide.json"] != digests["guide.json"]
        or report["topology_verified"] is not True
        or report["motion_map_verified"] is not True
        or report["status"] != "review_only"
        or report["has_collisions"] is not False
        or report["parts"] != len(guide["parts"])
        or report["packed_images_verified"] != len(guide["cards"])
        or set(report["mixes"]) != {"0.0", "0.5", "1.0"}
    ):
        raise ValueError("Unverified or conflicting review scene")
    for row in report["mixes"].values():
        if (
            row["passed"] is not True
            or row["between"]
            or set(row["self"]) != set(guide["parts"])
            or any(row["self"].values())
        ):
            raise ValueError("Missing or failed triangle check")
    bpy.ops.wm.open_mainfile(filepath=str(Path("anatomia.blend").resolve()), use_scripts=False)
    scene = bpy.context.scene
    if scene.get(MIX) != 1.0 or scene.get("MR_card") != 0:
        raise ValueError("Expected Pass 2 with reference planes hidden")
    return scene, guide["parts"], digests


def isolate(scene, guide):
    bone = finish("Warm ivory", (0.78, 0.66, 0.51), 0.56)
    disc = finish("Blue jade", (0.088, 0.40, 0.395), 0.4)
    palette = {"bone": bone, "disc": disc, "cartilage": disc}
    seen, show = set(), []
    for ob in scene.objects:
        ob.hide_render = True
        key = ob.get("Part")
        if key is None:
            continue
        if key in seen or key not in guide:
            raise ValueError("Unexpected part")
        seen.add(key)
        kind = guide[key]["kind"]
        if ob.get("Kind") != kind or ob.type != "MESH" or ob.modifiers or not ob.material_slots:
            raise ValueError("Unknown anatomy or unexpected deformation")
        if kind not in palette:
            continue  # Context stays in the scene, outside this structural portrait.
        for slot in ob.material_slots:
            slot.link = "OBJECT"
            slot.material = palette[kind]
        ob.hide_render = False
        show.append(ob)
    if seen != set(guide) or not show:
        raise ValueError("Incomplete part inventory")
    scene.update_tag()
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    for ob in show:
        if ob.data.shape_keys.evaluated_get(deps).key_blocks[PASS_KEY].value != 1.0:
            raise ValueError("Pass 2 driver is inactive")
    return np.concatenate([world(ob, deps) for ob in show]) / 1000


def render():
    scene, guide, digests = load_verified()
    compose(scene, isolate(scene, guide), any(k.startswith("hip_") for k in guide))
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as temp:
        image = Path(temp) / DEST
        scene.render.filepath = str(image)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise ValueError("Cycles render failed")
        check_png(image, SIZE)
        if any(checked(name) != digest for name, digest in digests.items()):
            raise ValueError("Input changed during rendering")
        os.link(image, DEST)
        with Path("portrait.png.sha256").open("x", encoding="ascii") as side:
            side.write(sha(DEST) + "\n")
        checked(str(DEST))
        print("Verified Pass 2 portrait and framing", SIZE, flush=True)


if __name__ == "__main__":
    render()
