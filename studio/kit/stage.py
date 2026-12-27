# SPDX-License-Identifier: GPL-3.0-or-later
"""The Blender half of the looks: materials, soft light, layers, names and legend.

Every group of structures is rendered by itself and the groups are joined in ``looks.join``, so
that a shell never hides which structure a pixel belongs to and the marks can be drawn on each.
No surface bends what lies behind it: a refracting canal would show the cord where it is not.
"""

from __future__ import annotations

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import looks, marks, words
from .scene import SCALE, Studio, fail

#: Room for the names beside the model, as a share of the picture's width.
_NAMES = 0.16
_FAR = 1e9


class Stage(Studio):
    """A :class:`Studio` with the materials and the light of a named look."""

    # -- set up -------------------------------------------------------------------------

    def _theme(self, theme):
        """The theme of the job, or the one the look was made for."""
        self.preset = self.tokens["look"]["preset"][self.job["look"]]
        super()._theme(theme or self.preset["theme"])
        ground = self.preset.get("ground", {}).get(self.theme)
        scene = self.tokens["scene"]
        self.paper = marks.hex_colour(ground["middle"]) if ground else self.paper
        edge = ground["edge"] if ground else scene["background_edge"][self.theme]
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
            if state not in ("consistent", "check_with_care"):
                fail(f"{name}: its state does not allow it to be shown")

    def _materials(self):
        """One material per structure, from the finish its part has in this look."""
        self.part = {n: looks.part_of(n, self.tokens) for n in self.names}
        self.finish = {n: self._finish_name(n) for n in self.names}
        self.colours = np.zeros((len(self.names) + 1, 3))
        for number, name in enumerate(self.names, start=1):
            obj = self.objects[name]
            obj.pass_index = number
            (slot,) = obj.material_slots
            nodes = slot.material.node_tree.nodes
            shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
            stored = shader.inputs["Base Color"].default_value[:3]
            self.colours[number] = looks.base_colour(name, self.tokens, stored)
            self._soften(obj)
            slot.material = self._material(name, self.colours[number])

    def _finish_name(self, name):
        return self.preset["finish"][self.part[name]]

    def role(self, name):
        """focus, main (drawn in full) or context (a faint shell around the rest)."""
        if name in self.job["focus"]:
            return "focus"
        return "context" if self.finish[name] == "veil" else "main"

    def finish_of(self, name):
        return self.tokens["look"]["finish"][self.finish[name]]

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
        corners = corners.reshape(-1, 3)
        a, b, c = (points[corners[:, n]] for n in range(3))
        across = np.cross(b - a, c - a).astype(np.float64)
        edge = max(1000 * float(np.linalg.norm(a - b, axis=1).mean()), 1e-3)
        rounds = min(shading["max_rounds"], round((shading["soften_mm"] / edge) ** 2))
        now = _gather(np.repeat(across, 3, axis=0), corners, len(points))
        for _ in range(rounds):
            now = _gather(np.repeat(now[corners].sum(axis=1), 3, axis=0), corners, len(points))
        mesh.normals_split_custom_set_from_vertices(now.astype(np.float32))

    def _material(self, name, colour):
        finish = self.finish_of(name)
        material = bpy.data.materials.new(f"look-{name}")
        tree = material.node_tree
        tree.nodes.clear()
        new, link = tree.nodes.new, tree.links.new
        if finish["kind"] == "solid":
            quiet = marks.scale_chroma(colour, finish.get("chroma", 1.0))
            surface = new("ShaderNodeBsdfPrincipled")
            surface.inputs["Roughness"].default_value = finish["roughness"]
            surface.inputs["Specular IOR Level"].default_value = finish["shine"]
            surface.inputs["Base Color"].default_value = (*quiet, 1.0)
            if finish["scatter"]:
                tint = marks.to_linear(marks.hex_colour(finish["scatter_tint"]))
                surface.inputs["Subsurface Weight"].default_value = finish["scatter"]
                surface.inputs["Subsurface Radius"].default_value = tuple(tint)
                surface.inputs["Subsurface Scale"].default_value = finish["scatter_mm"] / 1000
        else:
            # Only the shine on a shell is rendered; how much it covers is worked out per pixel.
            surface = new("ShaderNodeBsdfPrincipled")
            surface.inputs["Base Color"].default_value = (*colour, 1.0)
            surface.inputs["Roughness"].default_value = 0.16
            surface.inputs["Specular IOR Level"].default_value = finish["shine"]
        output = new("ShaderNodeOutputMaterial")
        link(surface.outputs[0], output.inputs["Surface"])
        place = new("ShaderNodeNewGeometry")
        self._aov(tree, "face", place.outputs["True Normal"])
        self._aov(tree, "soft", place.outputs["Normal"])
        rests_on = new("ShaderNodeAttribute")
        rests_on.attribute_name = "_EVIDENCE"
        self._aov(tree, "rests", rests_on.outputs["Fac"], value=True)
        if finish["kind"] == "solid":
            for aov, reach, inside in (("hollow", finish["hollow_mm"], False), ("ridge", 2.5, True)):
                near = new("ShaderNodeAmbientOcclusion")
                near.samples, near.inside, near.only_local = 1, inside, inside
                near.inputs["Distance"].default_value = reach / 1000
                self._aov(tree, aov, near.outputs["AO"], value=True)
        return material

    @staticmethod
    def _aov(tree, name, socket, *, value=False):
        aov = tree.nodes.new("ShaderNodeOutputAOV")
        aov.aov_name = name
        tree.links.new(socket, aov.inputs["Value" if value else "Color"])

    def _settings(self):
        super()._settings()
        layer = self.scene.view_layers[0]
        for name, kind in (("soft", "COLOR"), ("hollow", "VALUE"), ("ridge", "VALUE"), ("rests", "VALUE")):
            aov = layer.aovs.add()
            aov.name, aov.type = name, kind
        layer.use_pass_glossy_direct = layer.use_pass_glossy_color = True

    def _camera_and_light(self):
        """Large soft lamps and an even sky, all fixed to the camera, as in the viewer."""
        world = bpy.data.worlds.new("world")
        world.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
        world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.42
        self.scene.world = world
        data = bpy.data.cameras.new("camera")
        data.type = "ORTHO"
        self.camera = bpy.data.objects.new("camera", data)
        self.scene.collection.objects.link(self.camera)
        self.scene.camera = self.camera
        points = self.points(self.shown)
        self.reach = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0))) / 2
        self.lamps = []
        # direction from the model in camera axes, how much of the light, size in model sizes
        for name, towards, share, size in (
            ("key", (-0.6, 0.75, 0.9), 0.62, 1.1),
            ("fill", (0.95, -0.1, 0.6), 0.16, 1.6),
            ("rim", (0.55, 0.6, -0.9), 0.5, 1.2),
        ):
            lamp = bpy.data.lights.new(name, type="AREA")
            away = 3.0 * self.reach
            lamp.shape, lamp.size = "DISK", size * self.reach
            lamp.energy = share * math.pi**2 * away**2
            obj = bpy.data.objects.new(name, lamp)
            self.scene.collection.objects.link(obj)
            self.lamps.append((obj, Vector(towards).normalized() * away))

    def aim(self, toward, up):
        """Point camera and lamps. The parent's ``look`` does the same with its one lamp."""
        self.key_direction = Vector((0, 0, 1))
        self.sun = bpy.data.objects.new("unused", None)
        facts = self.look(toward, up)
        bpy.data.objects.remove(self.sun)
        turn = self.camera.matrix_world.to_3x3()
        for obj, away in self.lamps:
            at = turn @ away
            obj.matrix_world = Matrix.LocRotScale(
                self.centre + at, at.normalized().to_track_quat("Z", "Y"), None
            )
        self.up = up
        return facts

    # -- layers -------------------------------------------------------------------------

    def _read_layers(self, path):
        found = self._channels(path)

        def one(name, *last):
            for end in last:
                if f"{name}.{end}" in found:
                    return found[f"{name}.{end}"]
            return fail(f"the render has no layer {name}: {sorted(found)}")

        def three(name):
            return np.stack([one(name, a, b) for a, b in ("RX", "GY", "BZ")], axis=-1)

        cover = np.clip(one("Combined", "A"), 0.0, 1.0)
        whole = np.maximum(cover, 1e-4)[..., None]
        ids = np.rint(one("Object Index", "X", "V") / whole[..., 0]).astype(np.int32)
        ids[(cover < 0.02) | (ids > len(self.names))] = 0
        soft = three("soft") / whole
        return {
            "colour": three("Combined") / whole,
            "cover": cover,
            "depth": np.where(ids > 0, one("Depth", "Z", "V"), _FAR),
            "ids": ids,
            "place": three("Position"),
            "face": three("face"),
            "soft": soft / np.maximum(np.linalg.norm(soft, axis=-1, keepdims=True), 1e-6),
            "hollow": one("hollow", "X", "V") / whole[..., 0],
            "ridge": one("ridge", "X", "V") / whole[..., 0],
            "rests": one("rests", "X", "V") / whole[..., 0],
            "shine": three("Glossy Direct") * three("Glossy Color") / whole**2
            if "Glossy Direct.R" in found or "Glossy Direct.X" in found
            else three("GlossDir") * three("GlossCol") / whole**2,
        }

    def solid(self, names):
        """The solid structures of one picture, lit, with hollows and ridges brought out."""
        got = self.draw(names, overlay=False)
        colour = got["colour"].astype(np.float32)
        for finish_name in sorted({self.finish[n] for n in names}):
            numbers = [self.names.index(n) + 1 for n in names if self.finish[n] == finish_name]
            finish = self.tokens["look"]["finish"][finish_name]
            here = np.isin(got["ids"], numbers)
            if not here.any():
                continue
            tint = marks.to_linear(marks.hex_colour(finish["hollow_tint"]))
            deep = (1 - np.clip(got["hollow"][here], 0, 1))[:, None] * finish["hollow"]
            own = colour[here] * (1 - deep) + colour[here] * tint * deep
            # The light on thin edges and processes: what the inside sees of its own far wall.
            thin = np.clip(1 - got["ridge"][here], 0, 1)[:, None]
            own = own * (1 + finish["ridge"] * (2 * thin - 1))
            own = own * finish.get("light", 1.0)
            glow = finish.get("glow", 0.0)
            if glow:
                self_lit = self.colours[got["ids"][here]] * 1.25
                own = own * (1 - glow) + self_lit * glow
            colour[here] = own
        return {**got, "colour": colour}

    def shell(self, names):
        """The nearest surface of these structures, seen through where it faces the viewer."""
        got = self.draw(names, overlay=False)
        facing = got["soft"] @ np.asarray(self.toward, dtype=np.float32)
        cover = np.zeros(got["ids"].shape, dtype=np.float32)
        colour = np.zeros_like(got["colour"])
        shine = np.minimum(got["shine"].max(axis=-1), 1.5)
        for finish_name in sorted({self.finish[n] for n in names}):
            numbers = [self.names.index(n) + 1 for n in names if self.finish[n] == finish_name]
            finish = self.tokens["look"]["finish"][finish_name]
            here = np.isin(got["ids"], numbers)
            edge = looks.shell_cover(facing[here], finish)
            light = np.clip(shine[here] * finish["shine"], 0, 0.9)
            own = self.colours[got["ids"][here]]
            own = own * (0.62 if self.theme == "light" else 1.0)
            both = edge + light * (1 - edge)
            colour[here] = (own * edge[:, None] + light[:, None] * (1 - edge)[:, None]) / (
                np.maximum(both, 1e-4)[:, None]
            )
            cover[here] = both
        return {**got, "colour": colour, "cover": cover * got["cover"]}

    # -- words and names ----------------------------------------------------------------

    def frame(self, centre, wide_m, high_m, depth_m):
        super().frame(centre, wide_m, high_m, depth_m)
        if self.preset["names"]:
            width, height = self.size
            room = 1 - _NAMES
            self.metres_wide = max(self.metres_wide, wide_m / (room - 0.1))
            self.metres_high = self.metres_wide * height / width
            self.camera.data.ortho_scale = self.metres_wide
            self.aside = self.metres_wide * _NAMES / 2

    def at(self, row, col):
        """The place of a pixel of the large picture, in metres from the picture's middle."""
        height, width = SCALE * self.size[1], SCALE * self.size[0]
        return (
            (col / width - 0.5) * self.metres_wide,
            (0.5 - row / height) * self.metres_high,
        )

    def names_beside(self, ids, names):
        """The level of every vertebra in view, with a thin line to where it is seen."""
        found = []
        for name in names:
            level = looks.level_of(name)
            rows, cols = np.nonzero(ids == self.names.index(name) + 1) if level else ([], [])
            if len(rows) < 40 * self.px**2:
                continue
            # The seen pixel nearest to the middle of what is seen: always on the structure.
            row, col = np.median(rows), np.median(cols)
            near = np.argmin((rows - row) ** 2 + (cols - col) ** 2)
            found.append((level, name, *self.at(rows[near], cols[near])))
        if not found:
            return []
        size = 17 * self.px * self.metres_wide / self.size[0]
        ys = looks.spread([y for *_, y in found], 1.5 * size)
        x = self.metres_wide * (0.5 - _NAMES + 0.045)
        for (level, name, px, py), y in zip(found, ys, strict=True):
            self._line([(px, py), (x - 0.028 * self.metres_wide, y), (x - 0.5 * size, y)], 0.9)
            self._dot(px, py, 2.6)
            self._text(level, x, y, size, "LEFT")
        return [level for level, *_ in found]

    def _line(self, points, thick_px, colour=None):
        half = thick_px * self.px * self.metres_wide / self.size[0] / 2
        corners, faces = [], []
        for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
            long = math.hypot(x1 - x0, y1 - y0) or 1.0
            nx, ny = -(y1 - y0) / long * half, (x1 - x0) / long * half
            n = len(corners)
            corners += [(x0 - nx, y0 - ny, 0), (x1 - nx, y1 - ny, 0)]
            corners += [(x1 + nx, y1 + ny, 0), (x0 + nx, y0 + ny, 0)]
            faces.append((n, n + 1, n + 2, n + 3))
        mesh = bpy.data.meshes.new("line")
        mesh.from_pydata(corners, [], faces)
        self._place("line", mesh, 0, 0, colour)

    def _dot(self, x, y, radius_px, colour=None):
        r = radius_px * self.px * self.metres_wide / self.size[0]
        turns = [2 * math.pi * n / 24 for n in range(24)]
        mesh = bpy.data.meshes.new("dot")
        mesh.from_pydata(
            [(r * math.cos(t), r * math.sin(t), 0) for t in turns], [], [tuple(range(24))]
        )
        self._place("dot", mesh, x, y, colour)

    def key(self, names):
        """What each colour is, as part of the picture, and what the surfaces rest on."""
        language, rows = self.job["language"], []
        own = self.tokens["look"]["part"]["keys"]
        systems = self.tokens["anatomy"]["systems"]
        for name in names:
            system = looks.system_of(name, self.tokens)
            if looks.plain(name) in own:
                said = self.facts[name][f"name_{language}"]
            else:
                said = systems[system]["label"][language]
            said = said[:1].upper() + said[1:]
            if said not in [r[0] for r in rows]:
                rows.append((said, self.colours[self.names.index(name) + 1]))
        size = 13.5 * self.px * self.metres_wide / self.size[0]
        x = self.metres_wide * (-0.5 + 0.045)
        y = -self.metres_high / 2 + 0.15 * self.metres_high + (len(rows) - 1) * 1.55 * size
        for said, colour in rows:
            self._dot(x + 0.35 * size, y, 5.5)
            self._dot(x + 0.35 * size, y, 4.8, tuple(colour))
            self._text(said, x + 1.2 * size, y, size, "LEFT")
            y -= 1.55 * size
        trust = self._trust_words(names)
        y, size = self.legend_at
        self._text("      ".join(trust), 0, y, size, "CENTER")
        return trust

    def _trust_words(self, names):
        """Tier and state in the approved words, with how many: always, whatever the look."""
        language = self.job["language"]
        said = []
        for tier in "ABCD":
            count = sum(self.facts[n]["tier"] == tier for n in names)
            if count:
                phrase = words.TIER[tier][language]
                said.append(phrase if count == len(names) else f"{phrase}: {count}")
        care = sum(self.facts[n]["state"] == "check_with_care" for n in names)
        if care:
            of = {"en": "of", "es": "de"}[language]
            said.append(f"{words.CHECK_WITH_CARE[language]}: {care} {of} {len(names)}")
        return said

    def written(self):
        """Letters, scale bar, names and key: colour and cover, drawn over everything."""
        got = self.draw([], overlay=True)
        return got["colour"], got["cover"]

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


def _gather(values, corners, count):
    """Sums of ``values`` (one per corner) at each point, made one long."""
    flat = corners.ravel()
    out = np.stack([np.bincount(flat, values[:, k], count) for k in range(3)], axis=1)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-30)


__all__ = ["SCALE", "Stage", "words"]
