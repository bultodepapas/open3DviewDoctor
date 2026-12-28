"""Add a manual, offline reading guide to the verified V7 scene. Use blender.sh."""

import hashlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

import bpy
import numpy as np
from context8 import GUIDES, ROLES, cards, skill
from reading8 import reading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v7"))
from studio7 import panel_source
from validate_scene import arrays, checked, sha, verify, write

SOURCE = Path.cwd().parent / "round7"
DEST = Path.cwd() / "anatomia.blend"

# Only local, versioned code becomes executable. Guide text and prompts stay inert.
READ_PANEL = r"""
def entries():
    import re

    for block in bpy.data.texts:
        if block.name.startswith("Field "):
            for section in re.split(r"(?m)^## ", block.as_string())[1:]:
                header, _, body = section.partition("\n")
                code, title = header.split(" · ", 1)
                plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body).replace("**", "")
                yield code, (title, " ".join(plain.split()), block.name)


class MR_OT_field(bpy.types.Operator):
    bl_idname = "mr_review.field"
    bl_label = "V8 field guide"
    bl_description = "Read the local guide for this feature"
    code: bpy.props.StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=520)

    def draw(self, context):
        import textwrap

        title, body, source = dict(entries())[self.code]
        self.layout.label(text=self.code + " · " + title, icon="INFO")
        for line in textwrap.wrap(body, 64):
            self.layout.label(text=line)
        self.layout.separator()
        self.layout.label(text="Text Editor links · " + source)

    def execute(self, context):
        return {"FINISHED"} if self.code in dict(entries()) else {"CANCELLED"}


def draw_guide(layout, ob):
    box = layout.box()
    box.label(text="V8 · Field guide", icon="BOOKMARKS")
    if ob and "MR_guides" in ob:
        box.label(text=ob.name)
        box.label(text=ob["MR_cue"])
        codes = ob["MR_guides"].split()
    else:
        box.label(text="Select an anatomy mesh")
        codes = []
    codes.append("S01")
    topics = dict(entries())
    for code in codes:
        box.operator("mr_review.field", text=code + " · " + topics[code][0]).code = code
    box.prop(bpy.context.scene, '["MR_all_topics"]', text="Browse all topics")
    if bpy.context.scene["MR_all_topics"]:
        for code in sorted(topics.keys() - set(codes)):
            box.operator("mr_review.field", text=code + " · " + topics[code][0]).code = code
"""


def make_tool(v7):
    # Keep V7 labels on frozen geometry, motion attributes and contour toggles.
    script = v7
    for old, new, count in [
        ("sc.get(MARK) != 7", "sc.get(MARK) != 8", 2),
        ("V7 review file", "V8 review file", 2),
        ('"version": (1, 1, 0)', '"version": (1, 2, 0)', 1),
        ("class MR_PT_panel", READ_PANEL + "\nclass MR_PT_panel", 1),
        ("CLASSES = (MR_OT_action,", "CLASSES = (MR_OT_action, MR_OT_field,", 1),
        ('button(l, "reset"', 'draw_guide(l, ctx.active_object)\n        button(l, "reset"', 1),
    ]:
        if script.count(old) != count:
            raise ValueError(f"Unexpected V7 panel template at {old}")
        script = script.replace(old, new)
    panel = types.ModuleType("tool8")
    exec(compile(script, "mr_review8.py", "exec"), panel.__dict__)  # noqa: S102
    return panel, script


def guides():
    docs = {}
    for prefix, guide in GUIDES.items():
        base = skill(prefix)
        docs[f"Skill {guide}.md"] = (base / "SKILL.md").read_text()
        docs[f"Field {guide}.md"] = (base / "references/field.md").read_text()
    for role in ROLES:
        path = HERE / "prompts" / (role + ".txt")
        docs[f"Prompt {path.name}"] = path.read_text()
    if any(not body.strip() for body in docs.values()):
        raise ValueError("Empty guide or prompt")
    return docs


def snapshot(sc, panel):
    """Require identical vertices, loop indices, world transforms, pixels and outline paths."""
    hashes = {k: hashlib.sha256() for k in ("mesh", "image", "contour")}
    for ob in sorted(sc.objects, key=lambda o: o.name):
        if "MR_piece" in ob or "MR_index" in ob:
            digest = hashes["image" if "MR_index" in ob else "mesh"]
            digest.update(ob.name.encode())
            digest.update(panel.fingerprint(ob).encode())
            if "MR_index" in ob:
                digest.update(ob.data.materials[0].node_tree.nodes.active.image.packed_file.data)
        if "MR_baseline" in ob or "MR_contour" in ob:
            digest = hashes["contour"]
            digest.update(ob.name.encode())
            digest.update(np.array(ob.matrix_world).tobytes())
            digest.update(str((ob.get("MR_baseline"), ob.get("MR_contour"))).encode())
            for s in ob.data.splines:
                pts = np.empty((len(s.points), 4), "f")
                s.points.foreach_get("co", pts.ravel())
                digest.update(str((s.type, s.use_cyclic_u, len(pts))).encode())
                digest.update(pts.tobytes())
    return {name: digest.hexdigest() for name, digest in hashes.items()}


def exercise(sc, panel, parts, planes):
    def run(action):
        if bpy.ops.mr_review.action(action=action) != {"FINISHED"}:
            raise ValueError(action)

    entries = dict(panel.entries())
    if entries.keys() != cards().keys():
        raise ValueError("Field guide index mismatch")
    for code in entries:
        if bpy.ops.mr_review.field(code=code) != {"FINISHED"}:
            raise ValueError(code)
    for name in parts:
        ob = sc.objects[name]
        if not panel.clean(sc, ob) or (ob["MR_guides"], ob["MR_cue"]) != reading(name):
            raise ValueError(f"Metadata mismatch for {name}")
        if set(ob["MR_guides"].split()) - entries.keys():
            raise ValueError(f"No matching reading for {name}")
    if (
        panel.edit_audit(sc, bpy.context.active_object) > 1e-6
        or sc["MR_crossings"]
        or sc["MR_flips"]
    ):
        raise ValueError("Stored vertex audit failed")
    for action in ("Edge evidence", "Surface change", "reset", "peak", "cursor", "lookup"):
        run(action)
    jumps = 0
    for ob in sc.objects:
        if "V7_front" not in ob:
            continue
        bpy.context.view_layer.objects.active = ob
        for side in ("front", "posterior"):
            run(side)
            index = ob[f"V7_{side}"]
            motion = ob.data.attributes["V7_motion_mm"].data[index].value
            if sc["MR_vertex"] != index or abs(sc["V7_motion"] - motion) > 1e-5:
                raise ValueError("Regional jump mismatch")
            jumps += 1
    outlines = [o for o in sc.objects if "MR_baseline" in o or "MR_contour" in o]
    images = [o for o in sc.objects if "MR_index" in o]
    for flag, prop in (("MR_outlines", "MR_contour"), ("MR_previous", "MR_baseline")):
        sc[flag] = True
        for i in range(1, len(planes) + 1):
            sc["MR_plane"] = i
            panel.update(sc)
            if [o.get(prop) for o in outlines if o.visible_get()] != [i]:
                raise ValueError("Outline mismatch")
            if [o["MR_index"] for o in images if o.visible_get()] != [i]:
                raise ValueError("Card mismatch")
        sc[flag] = False
    return {"regional_jumps": jumps, "outline_toggles": 2 * len(planes), "topics": len(entries)}


def build():
    docs = guides()
    inputs = {
        n: sha(checked(SOURCE / n)) for n in ("anatomia.blend", "combined.npz", "planes.json")
    }
    parts = arrays(SOURCE / "combined.npz")
    planes = json.loads(checked(SOURCE / "planes.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str(checked(SOURCE / "anatomia.blend")), use_scripts=False)
    sc = bpy.context.scene
    v7 = panel_source()
    if sc.get("MR_review_build") != 7 or bpy.data.texts["mr_review7.py"].as_string() != v7:
        raise ValueError("Unexpected V7 scene or panel")
    panel, script = make_tool(v7)
    verify(sc, parts, planes)
    frozen = snapshot(sc, panel)
    sc.name = "V8 · Guided review"
    sc["MR_review_build"] = 8
    sc["MR_all_topics"] = False
    sc["Scope"] = (
        "V8 reading guides. Frozen V7 geometry. The V5 replacement decision remains on hold."
    )
    for name in parts:
        ob = sc.objects[name]
        ob["MR_guides"], ob["MR_cue"] = reading(name)
    bpy.data.texts["mr_review7.py"].name = "mr_review8.py"
    docs["mr_review8.py"] = script
    old = bpy.data.texts["START HERE"].as_string()
    docs["START HERE"] = """SPINE LAB    /    V8    /    PRIVATE STUDY

Review mr_review8.py in the Text Editor and run it manually with Alt-P.
In Layout press N, open MR Review and select a mesh in Object Mode.
Click a topic to read it. Field texts include links to public examples.
Skill and Prompt texts contain the offline agent instructions.
The guides give general context. They do not establish anatomy in this case.
Extra T1 views are available in the V8 web viewer only.

""" + old[old.index("Experimental vertebral") :].replace("mr_review7.py", "mr_review8.py")
    for name, content in docs.items():
        block = bpy.data.texts.get(name) or bpy.data.texts.new(name)
        block.clear()
        block.write(content)
        block.use_module = False
        block.use_fake_user = True
    with tempfile.TemporaryDirectory(dir="temp") as temp:
        path = Path(temp).resolve() / DEST.name
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
        sc = bpy.context.scene
        report = verify(sc, parts, planes)
        if sc["MR_review_build"] != 8 or frozen != snapshot(sc, panel):
            raise ValueError("Scene geometry, image or contour changed")
        for name, content in docs.items():
            block = bpy.data.texts[name]
            if block.use_module or block.as_string() != content:
                raise ValueError(f"Text mismatch for {name}")
        panel.register()
        try:
            report.update(exercise(sc, panel, parts, planes))
        finally:
            panel.unregister()
        if any(sha(checked(SOURCE / n)) != digest for n, digest in inputs.items()):
            raise ValueError("Source changed during review")
        report.update(
            hash=sha(path),
            inputs=inputs,
            preserved_sha256=frozen,
            texts={k: hashlib.sha256(v.encode()).hexdigest() for k, v in docs.items()},
        )
        os.link(path, DEST)
        Path("anatomia.blend.sha256").write_text(report["hash"] + "\n")
        write("reopened.json", report)
        print({k: v for k, v in report.items() if k != "texts"}, flush=True)


if __name__ == "__main__":
    build()
