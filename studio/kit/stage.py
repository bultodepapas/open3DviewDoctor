# SPDX-License-Identifier: GPL-3.0-or-later
"""The Blender half of the looks: materials, soft light, layers, names and key.

Every group of structures is rendered by itself and the groups are joined in ``looks.join``, so
that a shell never hides which structure a pixel belongs to and the marks can be drawn on each.
No surface bends what lies behind it: a refracting canal would show the cord where it is not.
"""

from __future__ import annotations

import atexit
import itertools
import math
import shutil
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import looks, marks, words
from .scene import SCALE, Studio, fail, view_of

#: Room for the names beside the model, as a share of the picture's width.
_NAMES = 0.16
_FAR = 1e9
#: The parts that stay readable around a chosen structure when they touch it.
AROUND = ("bone", "disc", "canal", "cord")
#: What is drawn in the same way in every look, because no look may lend it a material.
UNMEASURED = ("estimate", "inferred", "illustration")
#: What a finish gives when it does not say otherwise.
_PLAIN = {"scatter": 0, "ridge": 0, "hollow": 0, "hollow_mm": 6, "hollow_tint": "#808080",
          "edge": 0}  # fmt: skip


class Stage(Studio):
    """A :class:`Studio` with the materials and the light of a named look."""

    # -- set up -------------------------------------------------------------------------

    def _theme(self, theme):
        """The theme of the job, or the one the look was made for."""
        self.preset = self.tokens["look"]["preset"][self.job["look"]]
        super()._theme(theme or self.preset["theme"])
        ground = self.preset.get("ground", {}).get(self.theme)
        if ground:
            self.paper = marks.hex_colour(ground["middle"])
        edge = ground["edge"] if ground else self.tokens["scene"]["background_edge"][self.theme]
        self.corner = marks.hex_colour(edge)

    def _refuse_what_cannot_be_shown(self):
        named = set(self.job["hide"]) | set(self.job["focus"])
        unknown = sorted(named - set(self.objects))
        if unknown:
            fail(f"the model has no structure called {', '.join(unknown)}")
        for name, facts in self.facts.items():
            tier, state = facts.get("tier"), facts.get("state")
            if tier not in ("A", "B", "C", "D"):
                fail(f"{name}: tier {tier} has no look")
            if state not in ("consistent", "check_with_care") and (tier != "D" or state):
                fail(f"{name}: its state does not allow it to be shown")

    def _materials(self):
        """One material per structure, from the finish its part has in this look."""
        self.finishes = {
            k: {**_PLAIN, **v} for k, v in self.tokens["look"]["finish"].items() if k[0] != "$"
        }
        self.part = {n: looks.part_of(n, self.tokens) for n in self.names}
        self.role = self._roles()
        self.coat = {n: self._coat_of(n) for n in self.names}
        self.inferred = {
            n for n in self.names if self._rests(n) > 1.5 and self._kind(n) != "illustration"
        }
        self.colours = np.zeros((len(self.names) + 1, 3))
        level_colours = looks.level_colours(self.names, self.tokens)
        for number, name in enumerate(self.names, start=1):
            obj = self.objects[name]
            obj.pass_index = number
            (slot,) = obj.material_slots
            nodes = slot.material.node_tree.nodes
            shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
            stored = shader.inputs["Base Color"].default_value[:3]
            colour = looks.base_colour(name, self.tokens, stored)
            if self.preset["colour"] == "level":
                colour = level_colours[name]
            self.colours[number] = colour
            self._soften(obj)
            slot.material = self._material(name, colour)

    def _roles(self):
        """focus: chosen. near: touches it. context: a faint shell. main: everything else."""
        focus, coats = set(self.job["focus"]), self.preset["finish"]
        faint = {n for n in self.names if coats[self.part[n]] in ("veil", "trace")}
        if not focus:
            return {n: "context" if n in faint else "main" for n in self.names}
        reach = self.tokens["look"]["near_mm"] / 1000
        points = {n: self.lock.file[n].points for n in self.names}
        close = {n for n in self.names if any(looks.touches(points[n], points[f], reach) for f in focus)}
        return {
            n: "focus" if n in focus else "near" if n in close and self.part[n] in AROUND else "context"
            for n in self.names
        }

    def _coat_of(self, name):
        coats = self.preset["finish"]
        if self.role[name] == "near" and self.part[name] == "canal":
            return "hush"  # the cord is inside it
        return coats.get(self.role[name]) or coats[self.part[name]]

    def _kind(self, name):
        """What draws a structure. What is not measured never takes the material of a look."""
        facts = self.facts[name]
        if facts.get("decision") == "inferred":
            return "inferred"
        return {"C": "estimate", "D": "illustration"}.get(facts["tier"]) or self.finishes[self.coat[name]]["kind"]

    def of_role(self, role):
        return [n for n in self.shown if self.role[n] == role]

    def of_kind(self, kind, names=None):
        return [n for n in (names or self.shown) if self._kind(n) == kind]

    def _soften(self, obj):
        """Light follows the shape over a few mm; the points stay (docs/design.md, 3D picture)."""
        shading, mesh = self.tokens["scene"]["shading"], obj.data
        if self.job["marks"] == "drawn":
            return
        points = np.empty(3 * len(mesh.vertices), dtype=np.float32)
        mesh.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3)
        corners = np.empty(len(mesh.loops), dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", corners)
        normals = looks.soft_normals(points, corners.reshape(-1, 3), shading)
        if normals is not None:
            mesh.normals_split_custom_set_from_vertices(normals)

    def _material(self, name, colour):
        finish = self.finishes[self.coat[name]]
        material = bpy.data.materials.new(f"look-{name}")
        tree = material.node_tree
        tree.nodes.clear()
        new, link = tree.nodes.new, tree.links.new
        surface = new("ShaderNodeBsdfPrincipled")
        solid = self._kind(name) != "shell"
        body = marks.scale_chroma(colour, finish.get("chroma", 1.0)) if solid else colour
        surface.inputs["Base Color"].default_value = (*body, 1.0)
        # Of a shell only the shine is taken; how much it covers is worked out per pixel.
        surface.inputs["Roughness"].default_value = finish.get("roughness", 0.16)
        surface.inputs["Specular IOR Level"].default_value = finish.get("shine", 0.5)
        output = new("ShaderNodeOutputMaterial")
        link(surface.outputs[0], output.inputs["Surface"])
        place = new("ShaderNodeNewGeometry")
        self._aov(tree, "face", place.outputs["True Normal"])
        self._aov(tree, "soft", place.outputs["Normal"])
        self._aov(tree, "inside", place.outputs["Backfacing"], value=True)
        if self._rests(name) > 0:
            rests_on = new("ShaderNodeAttribute")
            rests_on.attribute_name = "_EVIDENCE"
            self._aov(tree, "rests", rests_on.outputs["Fac"], value=True)
        if solid:
            for aov, reach, inside in (("hollow", finish["hollow_mm"], False), ("ridge", 2.5, True)):
                near = new("ShaderNodeAmbientOcclusion")
                near.samples, near.inside, near.only_local = 1, inside, inside
                near.inputs["Distance"].default_value = reach / 1000
                self._aov(tree, aov, near.outputs["AO"], value=True)
        return material

    def _rests(self, name):
        """What the weakest point of a surface rests on: 0 seen, or not said; 1 between; 2 inferred."""
        found = self.objects[name].data.attributes.get("_EVIDENCE")
        if found is None:
            return 0.0
        values = np.empty(len(found.data), dtype=np.float32)
        found.data.foreach_get("value", values)
        return float(values.max(initial=0))

    @staticmethod
    def _aov(tree, name, socket, *, value=False):
        aov = tree.nodes.new("ShaderNodeOutputAOV")
        aov.aov_name = name
        tree.links.new(socket, aov.inputs["Value" if value else "Color"])

    def _settings(self):
        super()._settings()
        self.scene.cycles.transparent_max_bounces = 256
        layer = self.scene.view_layers[0]
        layer.aovs.add().name = "soft"
        for name in ("hollow", "ridge", "rests", "inside"):
            aov = layer.aovs.add()
            aov.name, aov.type = name, "VALUE"
        layer.use_pass_glossy_direct = layer.use_pass_glossy_color = True

    def _camera_and_light(self):
        """Large soft lamps and an even sky, all fixed to the camera, as in the viewer."""
        light = self.tokens["look"]["light"]
        world = bpy.data.worlds.new("world")
        self.sky = world.node_tree.nodes["Background"]
        self.sky.inputs["Color"].default_value = (1, 1, 1, 1)
        self.sky.inputs["Strength"].default_value = light["sky"]
        self.scene.world = world
        data = bpy.data.cameras.new("camera")
        data.type = "ORTHO"
        self.camera = bpy.data.objects.new("camera", data)
        self.scene.collection.objects.link(self.camera)
        self.scene.camera = self.camera
        points = self.points(self.shown)
        reach = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0))) / 2
        self.lamps = []
        for name in ("key", "fill", "rim"):
            towards, share, size = (light[name][k] for k in ("from", "share", "size"))
            lamp = bpy.data.lights.new(name, type="AREA")
            away = 3.0 * reach
            lamp.shape, lamp.size = "DISK", size * reach
            lamp.energy = share * math.pi**2 * away**2
            obj = bpy.data.objects.new(name, lamp)
            self.scene.collection.objects.link(obj)
            self.lamps.append((obj, Vector(towards).normalized() * away))

    # -- where the camera stands --------------------------------------------------------

    def frame(self, centre, wide_m, high_m, depth_m):
        super().frame(centre, wide_m, high_m, depth_m)
        self.distance = depth_m + 1.0
        if self.preset["names"]:
            width, height = self.size
            self.metres_wide = max(self.metres_wide, wide_m / (1 - _NAMES - 0.1))
            self.metres_high = self.metres_wide * height / width
            self.camera.data.ortho_scale = self.metres_wide
            self.aside = self.metres_wide * _NAMES / 2

    def stand(self, view, names, columns=1):
        """Frame these structures from a named side, and point camera and lamps."""
        toward, up = view_of(view)
        axes = np.array([up.cross(toward), up, toward])
        points = np.concatenate([self.moved_points(n) for n in names]) @ axes.T
        low, high = points.min(axis=0), points.max(axis=0)
        wide, tall, deep = high - low
        self.pitch = 1.18 * wide  # from one column of a picture with several to the next
        self.frame((low + high) / 2 @ axes, wide + (columns - 1) * self.pitch, tall, deep)
        self.sun, self.key_direction = bpy.data.objects.new("unused", None), Vector((0, 0, 1))
        facts = self.look(toward, up)
        bpy.data.objects.remove(self.sun)
        turn = self.camera.matrix_world.to_3x3()
        for obj, away in self.lamps:
            at = turn @ away
            spin = at.normalized().to_track_quat("Z", "Y")
            obj.matrix_world = Matrix.LocRotScale(self.centre + at, spin, None)
        self.up = up
        return facts

    def moved_points(self, name):
        return self.lock.file[name].points + self.lock.moves.get(name, 0.0)

    def step_aside(self, metres):
        """Moves the camera, so that the model stands this much farther to the right.

        Only the column around it is rendered.
        """
        render = self.scene.render
        middle = 0.5 + (metres - self.aside) / self.metres_wide
        half = self.pitch / 2 / self.metres_wide
        render.use_border, render.use_crop_to_border = True, False
        render.border_min_x, render.border_max_x = max(0, middle - half), min(1, middle + half)
        self.stood = self.camera.matrix_world.copy()
        self.camera.matrix_world = Matrix.Translation(-self.right * metres) @ self.stood

    def step_back(self):
        self.camera.matrix_world = self.stood
        self.scene.render.use_border = False

    def at(self, row, col):
        """The place of a pixel of the large picture, in metres from the picture's middle."""
        height, width = SCALE * self.size[1], SCALE * self.size[0]
        x = (np.asarray(col) + 0.5) / width - 0.5
        y = 0.5 - (np.asarray(row) + 0.5) / height
        return x * self.metres_wide, y * self.metres_high

    @property
    def shape(self):
        return SCALE * self.size[1], SCALE * self.size[0]

    # -- layers -------------------------------------------------------------------------

    def _read_layers(self, path):
        found = self._channels(path)

        def one(name, last):
            return found.get(f"{name}.{last[0]}", found.get(f"{name}.{last[1]}"))

        def three(name):
            return np.stack([one(name, pair) for pair in ("RX", "GY", "BZ")], axis=-1)

        cover = np.clip(found["Combined.A"], 0.0, 1.0)
        whole = np.maximum(cover, 1e-4)
        ids = np.rint(one("Object Index", "XV") / whole).astype(np.int32)
        ids[(cover < 0.02) | (ids > len(self.names))] = 0
        soft = three("soft") / whole[..., None]
        shine = [n for n in ("Glossy Direct", "GlossDir") if f"{n}.R" in found or f"{n}.X" in found]
        tint = [n for n in ("Glossy Color", "GlossCol") if f"{n}.R" in found or f"{n}.X" in found]
        if not shine or not tint:
            fail(f"the render has no layer for shine: {sorted(found)}")
        return {
            "colour": three("Combined") / whole[..., None],
            "cover": cover,
            "depth": np.where(ids > 0, one("Depth", "ZV"), _FAR),
            "ids": ids,
            "place": three("Position"),
            "face": three("face"),
            "soft": soft / np.maximum(np.linalg.norm(soft, axis=-1, keepdims=True), 1e-6),
            **{k: one(k, "XV") / whole for k in ("hollow", "ridge", "rests", "inside")},
            "shine": (three(shine[0]) * three(tint[0])).max(axis=-1) / whole**2,
        }

    def solid(self, names, lit_by=()):
        """Solid structures, lit, with hollows and thin edges brought out. ``lit_by``: structures
        that give light to these and are not drawn themselves."""
        got = self.draw([*names, *lit_by], overlay=False) if lit_by else self.draw(names, overlay=False)
        colour = got["colour"].astype(np.float32)
        for coat, here in self._by_coat(got["ids"], names):
            finish = self.finishes[coat]
            tint = marks.to_linear(marks.hex_colour(finish["hollow_tint"]))
            deep = (1 - np.clip(got["hollow"][here], 0, 1))[:, None] * finish["hollow"]
            own = colour[here] * (1 - deep) + colour[here] * tint * deep
            thin = np.clip(1 - got["ridge"][here], 0, 1)[:, None]
            own = own * (1 + finish["ridge"] * (2 * thin - 1)) * finish.get("light", 1.0)
            glow = finish.get("glow", 0.0)
            own = own * (1 - glow) + self.colours[got["ids"][here]] * 1.25 * glow
            if finish["edge"]:  # as if light came through the thin rim
                turned = 1 - np.abs(got["soft"][here] @ np.asarray(self.toward, dtype=np.float32))
                bright = marks.scale_chroma(self.colours[got["ids"][here]], 0.6)
                own = own + (finish["edge"] * turned**3)[:, None] * bright
            colour[here] = own
        self._scatter(colour, got["ids"], names)
        got["colour"] = looks.neutral(colour)
        return self._marked(got, names)

    def _by_coat(self, ids, names):
        for coat in sorted({self.coat[n] for n in names}):
            here = np.isin(ids, [self.names.index(n) + 1 for n in names if self.coat[n] == coat])
            if here.any():
                yield coat, here

    def _scatter(self, colour, ids, names):
        """Light that enters a surface comes out a little beside it, red the farthest.

        Done on the picture and within one structure at a time: the light is spread, the
        outline of the structure and the numbers of its pixels stay as they are.
        """
        per_mm = SCALE * self.size[0] / (self.metres_wide * 1000)
        boxes = marks.boxes(ids, len(self.names), margin=2)
        for name in names:
            number, finish = self.names.index(name) + 1, self.finishes[self.coat[name]]
            if not finish["scatter"] or number not in boxes:
                continue
            box = boxes[number]
            here = (ids[box] == number)[..., None].astype(np.float32)
            radius = max(1.0, finish["scatter_mm"] * per_mm)
            spread = looks.blur(np.concatenate([colour[box] * here, here], axis=-1), radius)
            soft = spread[..., :3] / np.maximum(spread[..., 3:], 1e-3)
            tint = marks.to_linear(marks.hex_colour(finish["scatter_tint"]))
            share = finish["scatter"] * (tint / tint.max()) * here
            colour[box] = colour[box] * (1 - share) + soft * share

    def shell(self, names):
        """The nearest surface of these structures, seen through where it faces the viewer."""
        got = self.draw(names, overlay=False)
        facing = got["soft"] @ np.asarray(self.toward, dtype=np.float32)
        cover, colour = np.zeros(got["ids"].shape, np.float32), np.zeros_like(got["colour"])
        for coat, here in self._by_coat(got["ids"], names):
            finish = self.finishes[coat]
            edge = looks.shell_cover(facing[here], finish)
            light = np.clip(got["shine"][here] * finish["shine"], 0, 0.9)
            own = marks.scale_chroma(self.colours[got["ids"][here]], finish.get("chroma", 1.0))
            own = own * finish["light" if self.theme == "light" else "light_dark"]
            both = edge + light * (1 - edge)
            mixed = own * edge[:, None] + (light * (1 - edge))[:, None]
            colour[here] = mixed / np.maximum(both, 1e-4)[:, None]
            cover[here] = both
        got.update(colour=looks.neutral(colour), cover=cover * got["cover"])
        return self._marked(got, names)

    def cut_open(self, names, towards_viewer_m, draw=None):
        """Structures, solid if ``draw`` does not say otherwise, without what lies nearer than a plane across the line of sight.

        The camera starts to see at the plane. Where it starts inside a closed surface it meets
        that surface from behind: there the plane cuts the structure, the innermost one first.
        """
        data = self.camera.data
        start, data.clip_start = data.clip_start, self.distance - towards_viewer_m
        got = (draw or self.solid)(names)
        data.clip_start = start
        cut = (got["ids"] > 0) & (got["inside"] > 0.5)
        got["depth"] = np.where(cut, self.distance - towards_viewer_m, got["depth"])
        return got, cut

    def plane_places(self, towards_viewer_m):
        """Where each pixel of the picture lies on that plane, in metres of the scene."""
        rows, cols = np.mgrid[: self.shape[0], : self.shape[1]]
        x, y = self.at(rows, cols)
        origin = np.array(self.camera.matrix_world.translation) - np.array(self.toward) * (
            self.distance - towards_viewer_m
        )
        return origin + x[..., None] * np.array(self.right) + y[..., None] * np.array(self.up)

    def way_through(self, groups):
        """For each group of structures, how many metres of it lie behind every pixel.

        Each group takes light of one of three colours out of a white background, as a dye does.
        Groups drawn together must not touch: where two surfaces fall on one another the ray can
        miss one of them. ``groups`` is a list of such sets.
        """
        took, per_m = [], 14.0
        for some in groups:
            swapped = {}
            for k, names in enumerate(some):
                dye = [1.0, 1.0, 1.0]
                dye[k] = 0.0
                material = bpy.data.materials.new("dye")
                tree = material.node_tree
                tree.nodes.clear()
                clear = tree.nodes.new("ShaderNodeBsdfTransparent")
                body = tree.nodes.new("ShaderNodeVolumeAbsorption")
                body.inputs["Color"].default_value = (*dye, 1.0)
                body.inputs["Density"].default_value = per_m
                output = tree.nodes.new("ShaderNodeOutputMaterial")
                tree.links.new(clear.outputs[0], output.inputs["Surface"])
                tree.links.new(body.outputs[0], output.inputs["Volume"])
                for name in names:
                    slot = self.objects[name].material_slots[0]
                    swapped[name], slot.material = slot.material, material
            took.append(self._through([n for names in some for n in names])[..., : len(some)])
            for name, material in swapped.items():
                self.objects[name].material_slots[0].material = material
        clear = np.clip(np.concatenate(took, axis=-1), 1e-6, 1.0)
        return -np.log(clear) / per_m

    def _through(self, names):
        render, cycles = self.scene.render, self.scene.cycles
        sky, samples = self.sky.inputs["Strength"].default_value, cycles.samples
        render.film_transparent, cycles.samples = False, 4
        self.sky.inputs["Strength"].default_value = 1.0
        for lamp, _ in self.lamps:
            lamp.hide_render = True
        keep, self._read_layers = self._read_layers, self._channels
        try:
            found = self.draw(names, overlay=False)
        finally:
            self._read_layers = keep
            render.film_transparent, cycles.samples = True, samples
            self.sky.inputs["Strength"].default_value = sky
            for lamp, _ in self.lamps:
                lamp.hide_render = False
        return np.stack([found[f"Combined.{c}"] for c in "RGB"], axis=-1)

    # -- marks --------------------------------------------------------------------------

    def _marked(self, got, names):
        """Cut faces and inferred points in every picture; lines and dashes on request. Colours
        stay linear."""
        weak = (got["ids"] > 0) & (got["rests"] > 1.5)
        if weak.any():
            self._dotted(got, weak, self._turned(got), solid=True)
        got["cut"] = np.zeros(got["ids"].shape, dtype=bool)
        if self.job["marks"] == "drawn":
            plain = marks.to_srgb(got["colour"]).astype(np.float32)
            drawn, _ = self.mark(plain.copy(), got, names)
            changed = (drawn != plain).any(axis=-1)
            got["colour"] = marks.to_linear(drawn).astype(np.float32)
            got["cover"] = np.where(changed, np.maximum(got["cover"], 0.9), got["cover"])
            got["depth"] = np.where(changed & (got["ids"] == 0), 0.0, got["depth"])
            return got
        partial = [
            self.names.index(n) + 1
            for n in names
            if self.facts[n].get("partial") and self.role[n] != "context"
        ]
        if not partial or self.grid is None:
            return got
        where, px = np.isin(got["ids"], partial), SCALE * self.px
        face, look = self.tokens["partial"]["cut_face"], self.tokens["pattern"]["cut_hatch"]
        cut = got["cut"]
        cut[where] = self.on_cut(got, where)
        flat = marks.scale_chroma(self.colours[got["ids"][cut]], face["chroma_scale"])
        flat = looks.neutral(marks.shift_lightness(flat, face["lightness_shift"]) * 0.8)
        own = got["colour"][cut] * 0.4 + flat * 0.6
        lines = marks.hatch(cut.shape, 2 * look["pitch_px"] * px, look["width_px"] * px, falling=False)
        dark = marks.shift_lightness(own, look["lightness_shift"] * 0.7)
        got["colour"][cut] = own + (dark - own) * lines[cut][:, None]
        got["cover"][cut] = np.maximum(got["cover"][cut], 0.35 + 0.4 * lines[cut])
        return got

    def on_cut(self, got, where):
        """Whether the pixels ``where`` lie on a face that is there because the images end."""
        axes = self.grid.index_to_blender[:3, :3]
        normal = got["face"][where] @ (axes / np.linalg.norm(axes, axis=0))
        normal = normal / np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
        return marks.on_cut_face(
            self.grid.to_index(got["place"][where].astype(np.float64)),
            normal,
            self.grid.shape,
            self.tokens["partial"]["tolerance_voxels"],
            self.tokens["partial"]["tolerance_deg"],
        )

    def unmeasured(self, names):
        """What is not measured: the same in every look, never its material.

        Modelled (tier C): paler, see-through, slanted lines. Inferred: no surface, only grey
        dots. An illustration (tier D): one grey without light, crossed lines.
        """
        got = self.draw(names, overlay=False)
        ids, px = got["ids"], SCALE * self.px
        numbers = {k: [self.names.index(n) + 1 for n in self.of_kind(k, names)] for k in UNMEASURED}
        illustration = np.isin(ids, numbers["illustration"])  # rests on nothing either
        inferred = np.isin(ids, numbers["inferred"]) | ((got["rests"] > 1.5) & (ids > 0) & ~illustration)
        estimate = (ids > 0) & ~illustration & ~inferred
        whole, turned = np.minimum(got["cover"], 1), self._turned(got)
        lit = got["colour"].copy()
        cut = (ids > 0) & (got["inside"] > 0.5)  # seen from behind: a flat colour, there is no light
        lit[cut] = 0.55 * self.colours[ids[cut]]
        colour, cover = looks.neutral(lit).astype(np.float32), np.zeros(ids.shape, np.float32)

        look, lines = self.tokens["tier"]["C"]["surface"], self.tokens["pattern"]["diagonal_hatch"]
        drawn = marks.hatch(ids.shape, lines["pitch_px"] * px, lines["width_px"] * px, falling=True)
        own = marks.scale_chroma(colour[estimate], look["chroma_scale"])
        on = (drawn[estimate] * lines["opacity"])[:, None]
        colour[estimate] = own * (1 - on) + self._line_on(own, lines) * on
        see = look["opacity"] * (0.5 + 0.5 * turned[estimate])
        cover[estimate] = np.maximum(see, 0.95 * on[:, 0])
        got.update(colour=colour, cover=cover)
        self._crossed(got, illustration, turned)
        self._dotted(got, inferred, turned)
        got["cover"] = got["cover"] * whole
        return got

    def _turned(self, got):
        """0 where a surface faces the viewer, 1 at its edge."""
        turned = 1 - np.abs(got["soft"] @ np.asarray(self.toward, dtype=np.float32))
        turned = np.clip((turned - 0.1) / 0.7, 0, 1)
        return turned * turned * (3 - 2 * turned)

    def _line_on(self, colour, lines):
        """Darker lines; on a dark ground lighter ones, because darker ones would be lost."""
        return marks.shift_lightness(colour, 0.3 if self.theme == "dark" else lines["lightness_shift"])

    def _crossed(self, got, where, turned):
        look, lines = self.tokens["tier"]["D"]["surface"], self.tokens["pattern"]["cross_hatch"]
        pitch, width = (lines[k] * SCALE * self.px for k in ("pitch_px", "width_px"))
        shape = where.shape
        drawn = np.maximum(*(marks.hatch(shape, pitch, width, falling=f) for f in (True, False)))
        grey = marks.to_linear(marks.hex_colour(look["colour"]))
        on = drawn[where] * lines["opacity"]
        got["colour"][where] = grey + (self._line_on(grey, lines) - grey) * on[:, None]
        got["cover"][where] = np.maximum(look["opacity"] * (0.8 + 0.8 * turned[where]), 0.85 * on)

    def _dotted(self, got, where, turned, solid=False):
        """No surface, only dots: nothing in the images says that there is one."""
        look, dots = self.tokens["inferred"]["surface"], self.tokens["pattern"]["dots"]
        drawn = marks.dots(where.shape, *(dots[k] * SCALE * self.px for k in ("pitch_px", "dot_px")))
        grey = marks.to_linear(marks.hex_colour(look["colour"]))
        dot, on = self._line_on(grey, dots), drawn[where] * dots["opacity"]
        got["colour"][where] = grey + (dot - grey) * on[:, None]
        between = look["face"] + (look["rim"] - look["face"]) * turned[where]
        got["cover"][where] = np.maximum(0.9 if solid else between, on)

    # -- light from a structure ----------------------------------------------------------

    def halo(self, picture, mask, colour, strength):
        """Light around a shape, in its own colour and only outside it."""
        px = SCALE * self.px
        glow = np.zeros(mask.shape, np.float32)[..., None]
        for radius, share in ((5, 0.5), (16, 0.3), (48, 0.28)):
            glow = glow + share * looks.blur(mask[..., None].astype(np.float32), radius * px)
        light = glow * np.asarray(colour, np.float32) * strength
        outside = (1 - mask)[..., None]
        if self.theme == "light":  # on paper light cannot be added: the paper takes the colour
            amount = np.clip(glow * strength, 0, 0.75) * outside
            return picture * (1 - amount) + np.asarray(colour, np.float32) * amount
        return picture + light * outside * (1 - np.clip(picture, 0, 1))

    # -- words and names ----------------------------------------------------------------

    def _ink_material(self, colour=None):
        if colour is None:
            return super()._ink_material()
        name = "studio-" + "-".join(f"{c:.4f}" for c in colour)
        material = bpy.data.materials.get(name)
        if material is None:
            material = bpy.data.materials.new(name)
            tree = material.node_tree
            tree.nodes.clear()
            glow = tree.nodes.new("ShaderNodeEmission")
            glow.inputs["Color"].default_value = (*colour, 1.0)
            output = tree.nodes.new("ShaderNodeOutputMaterial")
            tree.links.new(glow.outputs["Emission"], output.inputs["Surface"])
        return material

    def size_px(self, pixels):
        """A length on the picture, in metres of the scene."""
        return pixels * self.px * self.metres_wide / self.size[0]

    def name_of(self, name):
        said = self.facts[name].get(f"name_{self.job['language']}") or name
        return said[:1].upper() + said[1:]

    def names_beside(self, ids, names):
        """The level of every vertebra in view, and the name of what was chosen, each with a thin
        line to where it is seen."""
        found, boxes = [], marks.boxes(ids, len(self.names), margin=0)
        for name in names:
            chosen = self.role[name] == "focus"
            said = looks.level_of(name) or (looks.in_lines(self.name_of(name)) if chosen else None)
            number = self.names.index(name) + 1
            if said is None or number not in boxes:
                continue
            box = boxes[number]
            seen = (ids[box] == number)[..., None].astype(np.float32)
            if seen.sum() < 40 * (SCALE * self.px) ** 2:
                continue
            # A pixel well inside what is seen of it, the nearest to the middle of that.
            deep = looks.blur(seen, 6 * SCALE * self.px)[..., 0] * seen[..., 0]
            rows, cols = np.nonzero(deep >= 0.9 * deep.max())
            near = np.argmin((rows - np.median(rows)) ** 2 + (cols - np.median(cols)) ** 2)
            row, col = rows[near] + box[0].start, cols[near] + box[1].start
            found.append((said, name, *self.at(row, col)))
        if not found:
            return []
        size = self.size_px(17)
        ys = looks.spread([y for *_, y in found], 1.5 * size)
        cols = np.nonzero(np.isin(ids, [self.names.index(n) + 1 for n in names]).any(axis=0))[0]
        x = self.at(0, cols.max())[0] + 0.05 * self.metres_wide
        coloured = self.preset["colour"] == "level"
        for (said, name, px, py), y in zip(found, ys, strict=True):
            chosen = self.role[name] == "focus"
            self._line([(px, py), (x - 0.022 * self.metres_wide, y), (x - 0.5 * size, y)], 0.9)
            self._dot(px, py, 2.6)
            if coloured:
                self._dot(x + 0.1 * size, y, 7, tuple(self.colours[self.names.index(name) + 1]))
            shift = 0.95 * size if coloured else 0.0
            self._text(said, x + shift, y, size * (1.15 if chosen else 1.0), "LEFT")
        return [said for said, *_ in found]

    def _line(self, points, thick_px, colour=None):
        half = self.size_px(thick_px) / 2
        corners, faces = [], []
        for (x0, y0), (x1, y1) in itertools.pairwise(points):
            long = math.hypot(x1 - x0, y1 - y0) or 1.0
            nx, ny = -(y1 - y0) / long * half, (x1 - x0) / long * half
            n = len(corners)
            corners += [(x0 - nx, y0 - ny, 0), (x1 - nx, y1 - ny, 0)]
            corners += [(x1 + nx, y1 + ny, 0), (x0 + nx, y0 + ny, 0)]
            faces.append((n, n + 1, n + 2, n + 3))
        mesh = bpy.data.meshes.new("line")
        mesh.from_pydata(corners, [], faces)
        self._place("line", mesh, 0, 0, colour)

    def _dot(self, x, y, radius_px, colour=None, near=0.0):
        r = self.size_px(radius_px)
        turns = [2 * math.pi * n / 24 for n in range(24)]
        mesh = bpy.data.meshes.new("dot")
        mesh.from_pydata(
            [(r * math.cos(t), r * math.sin(t), 0) for t in turns], [], [tuple(range(24))]
        )
        self._place("dot", mesh, x, y, colour)
        self.overlay[-1].matrix_world @= Matrix.Translation((0, 0, near))

    def _free_corner(self, ids, rows, size):
        """Where the key starts: the corner of the picture where it covers least of the model."""
        wide = (1.2 + 0.5 * max((len(said) for said, _ in rows), default=0)) * size
        high = (len(rows) - 1) * 1.55 * size
        left, right = -0.455 * self.metres_wide, 0.455 * self.metres_wide - wide
        low, top = -0.35 * self.metres_high + high, 0.41 * self.metres_high

        def covered(corner):
            x, y = corner
            col = (x / self.metres_wide + 0.5) * ids.shape[1]
            row = (0.5 - y / self.metres_high) * ids.shape[0]
            per_m = ids.shape[1] / self.metres_wide
            first = max(0, int(row - size * per_m))
            last = int(row + (high + size) * per_m)
            return np.count_nonzero(ids[first:last, max(0, int(col)) : int(col + wide * per_m)])

        corners = [(left, low), (left, top)]
        if not self.preset["names"]:  # else the names stand on the right
            corners += [(right, low), (right, top)]
        return min(corners, key=covered)

    def key(self, names, ids):
        """What each colour is, as part of the picture, and what the surfaces rest on."""
        chosen = set(self.of_role("focus"))
        rows = looks.key_rows(names, self.tokens, self.job["language"], self.name_of, chosen)
        if self.preset["colour"] == "level":
            rows = looks.region_rows(names, self.tokens, self.job["language"])
        size = self.size_px(13.5)
        x, y = self._free_corner(ids, rows, size)
        for said, name in rows:
            self._dot(x + 0.35 * size, y, 6)
            colour = self.colours[self.names.index(name) + 1]
            if self._kind(name) == "solid":  # as pale as the structure is drawn
                colour = marks.scale_chroma(colour, self.finishes[self.coat[name]].get("chroma", 1.0))
            self._dot(x + 0.35 * size, y, 5, tuple(colour), near=0.01)
            self._text(said, x + 1.2 * size, y, size, "LEFT")
            y -= 1.55 * size
        trust = self.trust(names)
        y, size = self.legend_at
        lines = looks.in_rows(trust, int(0.92 * self.metres_wide / (0.5 * size)))
        size *= min(1.0, 2 / len(lines))  # more rows than two would reach the scale bar
        for line in reversed(lines):
            self._text(line, 0, y, size, "CENTER")
            y += 1.7 * size
        own_words = self.preset.get("says")
        if own_words == "cut_open" and not self.job["image"]:
            own_words = "cut_open_plain"
        if own_words:
            self._text(words.LOOK[own_words][self.job["language"]], 0, y, size, "CENTER")
        return trust

    def trust(self, names):
        """Tier and state in the approved words, with how many: always, whatever the look."""
        language, said = self.job["language"], []
        names = [*names, *(n for k in UNMEASURED for n in self.of_kind(k) if n not in names)]
        inferred = self.of_kind("inferred", names)
        for tier in "ABCD":
            count = sum(self.facts[n]["tier"] == tier and n not in inferred for n in names)
            if count:
                sign = {"C": "\\\\\\ ", "D": "XXX "}.get(tier, "")
                phrase = sign + words.TIER[tier][language]
                if tier == "C" and any(self.facts[n].get("modelled_by_ai") for n in names):
                    phrase = sign + words.MODELLED[language]
                said.append(phrase if count == len(names) else f"{phrase}: {count}")
        care = sum(self.facts[n]["state"] == "check_with_care" for n in names)
        if care:
            of = {"en": "of", "es": "de"}[language]
            said.append(f"{words.CHECK_WITH_CARE[language]}: {care} {of} {len(names)}")
        if any(self.facts[n].get("partial") for n in names):
            sign = "" if self.preset["arrange"] == "through" else "/// "  # no face to draw it on
            said.append(sign + words.PARTIAL[language])
        if inferred or self.inferred & set(names):
            count = f": {len(inferred)}" if inferred else ""
            said.append(f"\u2022\u2022\u2022 {words.INFERRED[language]}{count}")
        return said

    def written(self):
        """Letters, scale bar, names and key: colour and cover, drawn over everything."""
        got = self.draw([], overlay=True)
        return got["colour"], got["cover"]

    def write_over(self, picture):
        """The finished picture in sRGB: ``picture`` (linear, already within the screen's range)
        with everything that is written on it."""
        colour, cover = self.written()
        picture = marks.to_srgb(np.clip(picture, 0, 1)).astype(np.float32)
        if self.of_kind("illustration"):
            picture = self._stamped(picture)
        return picture * (1 - cover[..., None]) + marks.to_srgb(colour) * cover[..., None]

    def _stamped(self, picture):
        """The words of tier D all over the picture, one of them whole over the illustration."""
        look, language = self.tokens["watermark"], self.job["language"]
        short = min(self.size) / self.size[0] * self.metres_wide
        size, pitch = (look[k] * short for k in ("font_size_short_side", "pitch_short_side"))
        text = words.TIER["D"][language].replace(", ", ",\n")
        points = np.concatenate([self.moved_points(n) for n in self.of_kind("illustration")])
        there = np.array(self.camera.matrix_world.inverted() @ Vector(points.mean(axis=0)))[:2]
        half = np.array([self.metres_wide, self.metres_high]) / 2 - 0.2 * short
        there = np.clip(there, -half, half)
        keep, self.overlay = self.overlay, []
        for obj in keep:
            obj.hide_render = True
        turn = math.radians(look["angle_deg"])
        for i in range(-4, 5):
            for k in range(-6, 7):
                x = there[0] + pitch * (i * math.cos(turn) - k * math.sin(turn))
                y = there[1] + pitch * (i * math.sin(turn) + k * math.cos(turn))
                self._text(text, x, y, size, "CENTER")
                self.overlay[-1].matrix_world @= Matrix.Rotation(turn, 4, "Z")
        ink = self.draw([], overlay=True)["cover"][..., None]
        for obj in self.overlay:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.curves.remove(data)
        self.overlay = keep
        around = np.clip(looks.blur(ink, look["casing_px"] * SCALE * self.px / 1.5) * 3, 0, 1)
        for amount, colour in ((around, look["casing"]), (ink, look["ink"])):
            amount = amount * look["opacity"]
            picture = picture * (1 - amount) + marks.hex_colour(colour).astype(np.float32) * amount
        return picture

    def room(self):
        """1 where the faint surroundings may be drawn, down to 0 where words and bars stand."""
        rows, cols = np.mgrid[: self.shape[0], : self.shape[1]].astype(np.float32)
        x, y = cols / self.shape[1], rows / self.shape[0]
        ramps = ((x / 0.08), ((1 - x) / 0.08), (y / 0.1), ((0.86 - y) / 0.1))
        out = np.ones(self.shape, np.float32)
        for ramp in ramps:
            ramp = np.clip(ramp, 0, 1)
            out *= ramp * ramp * (3 - 2 * ramp)
        return out

    def ground(self):
        return looks.ground(self.shape, self.paper, self.corner)

    def scratch_in_memory(self):
        """The layers are large and live for a second: keep them off the disk if possible."""
        memory = Path("/dev/shm")
        if memory.is_dir() and shutil.disk_usage(memory).free > 4 * 2**30:
            self.scratch = Path(tempfile.mkdtemp(prefix="studio-", dir=memory))
            atexit.register(shutil.rmtree, self.scratch, ignore_errors=True)
