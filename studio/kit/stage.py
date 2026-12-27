# SPDX-License-Identifier: GPL-3.0-or-later
"""The Blender half of the looks: materials, soft light, layers, names and key.

Every group of structures is rendered by itself and the groups are joined in ``looks.join``, so
that a shell never hides which structure a pixel belongs to and the marks can be drawn on each.
The graphics card is needed for the rendering alone, so a picture is arranged twice: once to take
every shot of it while the card is ours, and once to join the shots when others can have it.
No surface bends what lies behind it: a refracting canal would show the cord where it is not.
"""

from __future__ import annotations

import atexit
import itertools
import math
import os
import shutil
import subprocess
import tempfile
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import bpy
import numpy as np
import OpenImageIO as oiio
from mathutils import Matrix, Vector

from . import looks, marks, words
from .scene import _TOP, SCALE, Studio, fail, view_of

#: Room for the names beside the model, as a share of the picture's width.
_NAMES = 0.16
_FAR = 1e9
#: Memory that must be free before the layers are kept in it.
_PLENTY = 12 * 2**30
#: Pictures are arranged at this fraction of their size while the shots are taken.
_SKETCH = 32
#: How much wider the picture may get so that its key stands beside the model.
_WIDER = (1.0, 1.04, 1.08, 1.12)
#: The parts that stay readable around a chosen structure when they touch it.
AROUND = ("bone", "disc", "canal", "cord")
#: What is drawn in the same way in every look, because no look may lend it a material.
UNMEASURED = ("estimate", "inferred", "illustration")
#: Of these, what has no measured shape behind it: each part has its word beside the model.
TOLD = ("illustration", "inferred")
#: What a finish gives when it does not say otherwise.
_PLAIN = {"scatter": 0, "ridge": 0, "hollow": 0, "hollow_mm": 6, "hollow_tint": "#808080",
          "edge": 0}  # fmt: skip


def memory_left():
    """Bytes that programs can still get without pushing others out. 0 if nobody says."""
    try:
        lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
    except OSError:
        return 0
    said = dict(line.split(":", 1) for line in lines)
    return int(said.get("MemAvailable", "0 kB").split()[0]) * 1024


@contextmanager
def the_card():
    """The graphics card, one program at a time: ``TRASLUZ_GPU_RUN`` names a command that waits for
    its turn and then runs another one. The one it runs here only waits until we are done."""
    queue = os.environ.get("TRASLUZ_GPU_RUN")
    if not queue:
        yield
        return
    held = subprocess.Popen(
        [queue, "sh", "-c", "echo ours; exec cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    try:
        if held.stdout.readline().strip() != b"ours":
            fail("the queue for the graphics card gave no turn")
        yield
    finally:
        held.stdin.close()  # also closed if this program ends in any other way
        held.wait()


@dataclass(frozen=True)
class Shot:
    """A rendered file: which structures, and which part of the large picture it covers."""

    names: tuple
    path: Path
    window: tuple
    """First and last column, first and last row, counted from the top."""
    around: float
    """What every layer holds outside the window."""


@dataclass(frozen=True)
class Spot:
    """Something said beside the model, and the place on the picture that it is about."""

    said: str
    x: float
    y: float
    large: bool
    ink: tuple | None  # None: the colour of the text
    dot: tuple | None  # the colour of the structure, if a look has no other key to it


class Stage(Studio):
    """A :class:`Studio` with the materials and the light of a named look."""

    shooting = False
    #: The part of the picture's width that is drawn in, for a picture with several columns.
    column = (0.0, 1.0)
    #: Whether the picture has a key, and places that must be in it besides the structures.
    keyed, besides = True, None
    #: Down which part of its height the faint surroundings may be drawn.
    between = 0.0, 0.86

    # -- taking the shots, then joining them ----------------------------------------------

    def make(self, arrange, view):
        """One picture. ``arrange(stage, view)`` is called twice and must ask for the same shots
        both times: no shot may depend on what another one showed."""
        self.shots, asked = deque(), time.monotonic()
        with the_card():
            ours = time.monotonic()
            self.scene.cycles.device = "CPU" if self.device == "CPU" else "GPU"
            self.scene.render.use_persistent_data = self.shooting = True
            arrange(self, view)
            self.shooting = False
            self.scene.render.use_persistent_data = False  # gives the card's memory back
        self._spent(waiting=ours - asked, card=time.monotonic() - ours)
        self.scene.cycles.device = "CPU"
        done = arrange(self, view)
        if self.shots:
            fail("a shot was taken and not used")
        return done

    def _spent(self, **seconds):
        for name, some in seconds.items():
            self.more_seconds[name] = self.more_seconds.get(name, 0.0) + some

    def draw(self, names, *, overlay):
        if overlay:
            return self._written_on(names)
        if self.shooting:
            self.shots.append(self._shoot(names))
            return self._read_layers(self.shots[-1])
        shot = self.shots.popleft()
        if shot.names != tuple(names):
            fail("the shots are used in another order than they were taken")
        try:
            return self._read_layers(shot)
        finally:
            shot.path.unlink()

    def _written_on(self, names):
        """Letters and lines: no light and no surface, so the processor is enough, and a picture
        without layers."""
        if names:
            fail("structures and words are drawn apart")
        started, cycles = time.monotonic(), self.scene.cycles
        path, file = self.scratch / ".words.exr", self.scene.render.image_settings
        samples, cycles.samples = cycles.samples, 2
        for obj in self.objects.values():
            obj.hide_render = True
        for obj in self.overlay:
            obj.hide_render = False
        self.scene.render.filepath = str(path)
        file.media_type, file.file_format = "IMAGE", "OPEN_EXR"
        file.color_mode, file.color_depth = "RGBA", "16"
        try:
            bpy.ops.render.render(write_still=True)
            found = super()._channels(path)
        finally:
            path.unlink(missing_ok=True)
            cycles.samples = samples
            file.media_type, file.file_format = "MULTI_LAYER_IMAGE", "OPEN_EXR_MULTILAYER"
            file.color_depth = "32"
            self._spent(writing=time.monotonic() - started)
        cover = np.clip(found["A"], 0.0, 1.0)
        colour = np.stack([found[c] for c in "RGB"], axis=-1) / np.maximum(cover, 1e-4)[..., None]
        return {"colour": colour, "cover": cover}

    def _shoot(self, names):
        render = self.scene.render
        height, width = SCALE * self.size[1], SCALE * self.size[0]
        left, right, top, bottom = window = self._window(names)
        # A quarter of a pixel more: Blender cuts these down to whole pixels.
        render.border_min_x, render.border_max_x = ((n + 0.25) / width for n in (left, right))
        render.border_min_y = (height - bottom + 0.25) / height
        render.border_max_y = (height - top + 0.25) / height
        render.use_border = render.use_crop_to_border = True
        around = 0.0 if render.film_transparent else 1.0
        shot = Shot(tuple(names), self.scratch / f".shot-{len(self.shots)}.exr", window, around)
        keep, self._read_layers = self.__dict__.get("_read_layers"), lambda path: path
        try:
            super().draw(names, overlay=False, path=shot.path)
        finally:
            del self._read_layers
            if keep is not None:
                self._read_layers = keep
            render.use_border = render.use_crop_to_border = False
        return shot

    def _window(self, names):
        """The part of the large picture that these structures can reach, with some room."""
        height, width = SCALE * self.size[1], SCALE * self.size[0]
        x, y = self.on_picture(np.concatenate([self.moved_points(n) for n in names]))
        low, high = self.column
        left, right = max(x.min(), low) * width - 8, min(x.max(), high) * width + 8
        ends = (left, right, y.min() * height - 8, y.max() * height + 8)
        left, right, top, bottom = (int(n) for n in np.clip(ends, 0, (width, width, height, height)))
        if right - left < 16 or bottom - top < 16:  # nothing of it is in the picture
            return 0, 16, 0, 16
        return left, right, top, bottom

    def on_picture(self, points):
        """Where places of the scene are seen: shares of the picture from its left and its top."""
        back = np.array(self.camera.matrix_world.inverted())
        seen = points @ back[:2, :3].T + back[:2, 3]
        return seen[:, 0] / self.metres_wide + 0.5, 0.5 - seen[:, 1] / self.metres_high

    def _channels(self, shot):
        if not isinstance(shot, Shot):
            return super()._channels(shot)
        source = oiio.ImageInput.open(str(shot.path))
        if source is None:
            fail("a shot cannot be read")
        left, right, top, bottom = shot.window
        found, part = {}, 0
        try:
            while source.seek_subimage(part, 0):
                spec = source.spec()
                names = [".".join(n.split(".")[-2:]) for n in spec.channelnames]
                if (spec.width, spec.height) != (right - left, bottom - top):
                    fail("a shot does not have the size that was asked for")
                if self.shooting:
                    found |= {n: np.full(self.shape, shot.around, np.float32) for n in names}
                else:
                    pixels = source.read_image(part, 0, 0, spec.nchannels, "float")
                    for i, name in enumerate(names):
                        whole = np.zeros(self.shape, np.float32)
                        if shot.around:
                            whole += shot.around
                        whole[top:bottom, left:right] = pixels[..., i]
                        found[name] = whole
                part += 1
        finally:
            source.close()
        return found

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
        named = {n for k in ("hide", "focus", "close") for n in self.job[k]}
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
        self.slits_closed = 0
        around = set(self.job.get("around", ()))  # what is not the subject is drawn as organs are
        self.part = {n: "organ" if n in around else looks.part_of(n, self.tokens) for n in self.names}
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
        if self.beside:
            width, height = self.size
            room = _NAMES + 0.1 if self.beside == "right" else 2 * _NAMES + 0.06
            self.metres_wide = max(self.metres_wide, wide_m / (1 - room))
            self.metres_high = self.metres_wide * height / width
            self.camera.data.ortho_scale = self.metres_wide
            self.aside = self.metres_wide * _NAMES / 2 if self.beside == "right" else 0.0

    @property
    def beside(self):
        """On which side of the model names stand, if any do. "both" is for a picture of two."""
        return "right" if self.preset["names"] or any(self.of_kind(k) for k in TOLD) else None

    def stand(self, view, names, columns=1):
        """Frame these structures from a named side, or the ones to come close to, and point
        camera and lamps. The picture gets a little wider if its key would cover the model."""
        toward, up = view_of(view)
        axes = np.array([up.cross(toward), up, toward])
        self.near = [n for n in self.shown if n in self.job["close"]]
        points = [self.moved_points(n) for n in self.near or names]
        points = np.concatenate(points if self.besides is None else [self.besides]) @ axes.T
        low, high = points.min(axis=0), points.max(axis=0)
        wide, tall, deep = high - low
        rows = self.key_rows(names)
        for more in _WIDER if self.keyed and not self.near else (1.0,):
            self.pitch = 1.18 * wide  # from one column of a picture with several to the next
            across = more * (wide + (columns - 1) * self.pitch)
            self.frame((low + high) / 2 @ axes, across, more * tall, deep)
            self.sun, self.key_direction = bpy.data.objects.new("unused", None), Vector((0, 0, 1))
            if columns > 1 and not self.keyed:  # room for the words under each column
                free = (0.9 * self.metres_wide - wide) / (columns - 1)
                self.pitch = max(self.pitch, min(1.7 * wide, free))
            facts = self.look(toward, up)
            bpy.data.objects.remove(self.sun)
            if not self.keyed or self.near:
                break
            self.key_at, covered = self._free_place(names, rows, columns)
            if not covered:
                break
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
        middle = 0.5 + (metres - self.aside) / self.metres_wide
        half = self.pitch / 2 / self.metres_wide
        self.column = max(0.0, middle - half), min(1.0, middle + half)
        self.stood = self.camera.matrix_world.copy()
        self.camera.matrix_world = Matrix.Translation(-self.right * metres) @ self.stood

    def step_back(self):
        self.camera.matrix_world = self.stood
        self.column = 0.0, 1.0

    def at(self, row, col):
        """The place of a pixel of the large picture, in metres from the picture's middle."""
        height, width = self.shape
        x = (np.asarray(col) + 0.5) / width - 0.5
        y = 0.5 - (np.asarray(row) + 0.5) / height
        return x * self.metres_wide, y * self.metres_high

    @property
    def shape(self):
        whole = SCALE * self.size[1], SCALE * self.size[0]
        return tuple(max(n // _SKETCH, 8) for n in whole) if self.shooting else whole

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
        self._close_slits(got, names)
        colour = got["colour"].astype(np.float32)
        for coat, here in self._by_coat(got["ids"], names):
            finish = self.finishes[coat]
            tint = marks.to_linear(marks.hex_colour(finish["hollow_tint"]))
            deep = (1 - np.clip(got["hollow"][here], 0, 1))[:, None] * finish["hollow"]
            own = colour[here] * (1 - deep) + colour[here] * tint * deep
            thin = np.clip(1 - got["ridge"][here], 0, 1)[:, None]
            own = own * (1 + finish["ridge"] * (2 * thin - 1)) * finish.get("light", 1.0)
            # Close by, the shape is what one looks for: its own light would wash it out.
            glow = finish.get("glow", 0.0) * (0.35 if self.near else 1.0)
            own = own * (1 - glow) + self.colours[got["ids"][here]] * 1.25 * glow
            if finish["edge"]:  # as if light came through the thin rim
                turned = 1 - np.abs(got["soft"][here] @ np.asarray(self.toward, dtype=np.float32))
                bright = marks.scale_chroma(self.colours[got["ids"][here]], 0.6)
                own = own + (finish["edge"] * turned**3)[:, None] * bright
            colour[here] = own
        self._scatter(colour, got["ids"], names)
        got["colour"] = looks.neutral(colour)
        return self._marked(got, names)

    def _close_slits(self, got, names):
        """A disc and its vertebra share a border in the outlines, but the surface of each is made
        on its own, so that a slit narrower than a voxel stays between them here and there. Seen
        from the side it is a row of black and bright dots. The picture shows what is beside the
        slit instead. No point of the model moves, and wider gaps stay open."""
        numbers = {p: [self.names.index(n) + 1 for n in names if self.part[n] == p] for p in ("disc", "bone")}
        if self.shooting or not all(numbers.values()):
            return
        disc, bone = (np.isin(got["ids"], numbers[p]) for p in ("disc", "bone"))
        if not disc.any():
            return
        look = self.tokens["look"]["slit"]
        per_mm = SCALE * self.size[0] / (self.metres_wide * 1000)
        reach = max(1, round(look["wide_mm"] * per_mm / 2))
        rows, cols = np.nonzero(disc)
        pad = 4 * reach
        box = np.s_[max(0, rows.min() - pad) : rows.max() + pad, max(0, cols.min() - pad) : cols.max() + pad]
        to_r, to_c, from_r, from_c = looks.slits(
            got["depth"][box].astype(np.float32), disc[box], bone[box], reach, look["deep_mm"] / 1000
        )
        self.slits_closed += len(to_r)
        for layer in got.values():
            layer[box][to_r, to_c] = layer[box][from_r, from_c]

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

    def _said_beside(self, names, seen=None):
        """What is written beside the model, by structure: the level of every vertebra, the name of
        what was chosen, and the word for a part that has no measured shape behind it. Of many such
        parts the first of each kind has the word, and the caption counts them."""
        out = {}
        for name in names if self.preset["names"] else ():
            chosen = self.role[name] == "focus"
            if said := looks.level_of(name) or (looks.in_lines(self.name_of(name)) if chosen else None):
                out[name] = said
        told = {k: [n for n in self.of_kind(k) if seen is None or n in seen] for k in TOLD}
        few = sum(map(len, told.values())) <= self.tokens["beside"]["most_parts"]
        for kind, parts in told.items():
            for name in parts if few else parts[:1]:
                word = words.KIND[kind][self.job["language"]]
                own = out.get(name)
                out[name] = word if own is None else own + ("\n" if "\n" in own else ", ") + word
        return out

    def spots(self, ids, names):
        """What is said beside the model, and where each of these structures is seen."""
        points = {}
        for number, box in marks.boxes(ids, len(self.names), margin=0).items():
            seen = (ids[box] == number)[..., None].astype(np.float32)
            if seen.sum() < (400 if self.near else 40) * (SCALE * self.px) ** 2:
                continue
            # A pixel well inside what is seen of it, the nearest to the middle of that.
            deep = looks.blur(seen, 6 * SCALE * self.px)[..., 0] * seen[..., 0]
            if deep.max() < 0.3:
                # Only a thin line: where two others meet, their numbers mix to a third one.
                continue
            rows, cols = np.nonzero(deep >= 0.9 * deep.max())
            near = np.argmin((rows - np.median(rows)) ** 2 + (cols - np.median(cols)) ** 2)
            points[self.names[number - 1]] = rows[near] + box[0].start, cols[near] + box[1].start
        found = []
        # Chosen among those that can be pointed at: the first of a kind may be hidden.
        for name, text in self._said_beside(names, set(points)).items():
            if name not in points:
                continue
            (row, col), number = points[name], self.names.index(name) + 1
            told, own = self._kind(name) in TOLD, tuple(self.colours[number])
            found.append(Spot(
                text, *self.at(row, col), large=self.role[name] == "focus",
                ink=self._grey_of(self._kind(name)) if told else None,
                dot=own if self.preset["colour"] == "level" and not told else None,
            ))  # fmt: skip
        return found

    def names_beside(self, ids, names):
        """The names beside the model, each with a thin line to where it is seen."""
        return self.write_beside(self.spots(ids, names), ids)

    def write_beside(self, found, ids, left=False):
        """``found`` is from :meth:`spots`. A part without a measured shape has the grey of the
        lines or dots that it is drawn with."""
        if not found:
            return []
        size, way = self.size_px(17), -1 if left else 1
        ys = looks.spread([spot.y for spot in found], 1.5 * size)
        cols = np.nonzero((ids > 0).any(axis=0))[0]
        x = way * self.at(0, cols.min() if left else cols.max())[0] + 0.05 * self.metres_wide
        x = way * min(x, (0.5 - _NAMES) * self.metres_wide)
        for spot, y in zip(found, ys, strict=True):
            elbow, end = x - way * 0.022 * self.metres_wide, x - way * 0.5 * size
            self._line([(spot.x, spot.y), (elbow, y), (end, y)], 0.9, spot.ink)
            self._dot(spot.x, spot.y, 2.6, spot.ink)
            if spot.dot:
                self._dot(x + 0.1 * size, y, 7, spot.dot)
            shift = 0.95 * size if spot.dot else 0.0
            large = size * (1.15 if spot.large else 1.0)
            self._text(spot.said, x + shift, y, large, "RIGHT" if left else "LEFT", spot.ink)
        return [spot.said for spot in found]

    def _grey_of(self, kind):
        """The grey of the lines or dots that mark this kind."""
        if kind == "inferred":
            look, lines = self.tokens["inferred"]["surface"], self.tokens["pattern"]["dots"]
        else:
            look, lines = self.tokens["tier"]["D"]["surface"], self.tokens["pattern"]["cross_hatch"]
        return tuple(self._line_on(marks.to_linear(marks.hex_colour(look["colour"])), lines))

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

    def key_rows(self, names):
        if self.preset["colour"] == "level":
            return looks.region_rows(names, self.tokens, self.job["language"])
        chosen = set(self.of_role("focus"))
        return looks.key_rows(names, self.tokens, self.job["language"], self.name_of, chosen)

    def _free_place(self, names, rows, columns):
        """Where the key starts, and how much of the model it covers there. Known before anything
        is rendered, from the points of the surfaces."""
        size = self.size_px(13.5)
        wide = (1.2 + 0.46 * max((len(said) for said, _ in rows), default=0)) * size
        high = max(len(rows) - 1, 0) * 1.55 * size
        left, right = -0.455 * self.metres_wide, 0.455 * self.metres_wide - wide
        low, top = -0.35 * self.metres_high + high, 0.41 * self.metres_high
        clear = self._reached(names, columns)
        around = np.pad(clear, 1)
        clear = clear | around[2:, 1:-1] | around[:-2, 1:-1] | around[1:-1, 2:] | around[1:-1, :-2]
        if self.beside:
            self._keep_for_names(clear, names)
        faint = self._reached([n for n in self.shown if n not in names], columns)

        def covered(there, place):
            x, y = place
            cells = there.shape[1] / self.metres_wide
            first, last = (int((x + n + self.metres_wide / 2) * cells) for n in (0, wide))
            above, below = (int((self.metres_high / 2 - y + n) * cells) for n in (-size, high + size))
            return int(there[max(above, 0) : below + 1, max(first, 0) : last + 1].sum())

        heights = [low, top, *np.linspace(low, top, 9)[1:-1]]
        places = [(x, y) for x in (left, right) for y in heights]
        best = min(places, key=lambda p: (covered(clear, p), covered(faint, p)))
        self.key_box = (best[0], best[0] + wide, best[1] - high - size, best[1] + size)
        return best, covered(clear, best)

    def _keep_for_names(self, there, names):
        """Marks the cells of the names beside the model, and of the lines that lead there."""
        across, (_, cols) = there.shape[1], np.nonzero(there)
        end = min(int(cols.max(initial=0) + 0.14 * across), across)
        for name in self._said_beside(names):
            x, y = self.on_picture(self.moved_points(name).mean(axis=0)[None])
            row = int(y[0] * there.shape[0])
            there[max(row - 2, 0) : row + 3, max(int(x[0] * across), 0) : end] = True

    def _reached(self, names, columns):
        """The cells of a coarse grid over the picture in which these structures have a point."""
        across = 100
        there = np.zeros((round(across * self.metres_high / self.metres_wide), across), bool)
        for n in range(columns if names else 0):
            aside = (n - (columns - 1) / 2) * self.pitch / self.metres_wide
            x, y = self.on_picture(np.concatenate([self.moved_points(m) for m in names]))
            col, row = ((x + aside) * across).astype(int), (y * there.shape[0]).astype(int)
            inside = (col >= 0) & (col < across) & (row >= 0) & (row < there.shape[0])
            there[row[inside], col[inside]] = True
        return there

    def key(self, names, ids):
        """What each colour is, as part of the picture, and what the surfaces rest on."""
        if self.near and not self.shooting:  # the rest is not in the picture
            names = [n for n in names if (ids == self.names.index(n) + 1).any()] or names
        size = self.size_px(13.5)
        rows, trust = self.key_rows(names), self.trust(names)
        below, words_size = self.legend_at
        lines, starts, words_size = looks.in_columns(trust, 0.92 * self.metres_wide, words_size)
        own_words = self.preset.get("says")
        if own_words == "cut_open" and not self.job["image"]:
            own_words = "cut_open_plain"
        own_words = " ".join(
            w[self.job["language"]] for w in (words.LOOK.get(own_words), self._around_words()) if w
        )
        places = self._key_places(rows, size)
        if self.near and places:  # both stand under the model; many words push the key up
            top = below + 1.7 * words_size * (len(lines) + bool(own_words))
            up = max(0.0, top - min(y for _, y in places))
            places = [(x, y + up) for x, y in places]
        for (said, name), (x, y) in zip(rows, places, strict=True):
            self._dot(x + 0.35 * size, y, 6)
            colour = self.colours[self.names.index(name) + 1]
            if self._kind(name) == "solid":  # as pale as the structure is drawn
                colour = marks.scale_chroma(colour, self.finishes[self.coat[name]].get("chroma", 1.0))
            self._dot(x + 0.35 * size, y, 5, tuple(colour), near=0.01)
            self._text(said, x + 1.2 * size, y, size, "LEFT")
        if len(self.of_kind("illustration")) == len(self.shown):
            y = self.metres_high * (0.5 - _TOP / 2) - self.size_px(38)
            self._text(words.ONLY_ILLUSTRATION[self.job["language"]], 0, y, self.size_px(15), "CENTER")
        y, size = below, words_size
        for row in reversed(lines):
            for x, phrase in zip(starts, row, strict=False):
                self._text(phrase, x, y, size, "LEFT" if len(lines) > 1 or len(row) > 1 else "CENTER")
            y += 1.7 * size
        if own_words:
            self._text(own_words, 0, y, size, "CENTER")
        return trust

    def _around_words(self):
        """That something is faint or missing is said in the picture, never left to be noticed."""
        if not self.job.get("around") or self.preset["arrange"] == "layers":
            return None
        return words.AROUND["left_out" if self.preset["arrange"] in ("apart", "cut") else "faint"]

    def _key_places(self, rows, size):
        """Where each row of the key starts: one below the other beside the model. Close to some
        structures the model fills the picture, and they follow each other beside the scale bar."""
        if not self.near:
            x, y = self.key_at
            return [(x, y - 1.55 * size * n) for n in range(len(rows))]
        start, end = -0.26 * self.metres_wide, 0.47 * self.metres_wide
        out, x, y = [], start, -0.374 * self.metres_high
        for said, _ in rows:
            wide = (1.2 + 0.46 * len(said)) * size
            if x > start and x + wide > end:
                x, y = start, y - 1.55 * size
            out.append((x, y))
            x += wide + 1.2 * size
        return out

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
        return picture * (1 - cover[..., None]) + marks.to_srgb(colour) * cover[..., None]

    def room(self):
        """1 where the faint surroundings may be drawn, down to 0 where words and bars stand."""
        rows, cols = np.mgrid[: self.shape[0], : self.shape[1]].astype(np.float32)
        first, last = self.column
        x, y = (cols / self.shape[1] - first) / (last - first), rows / self.shape[0]
        top, low = self.between
        ramps = (x / 0.08, (1 - x) / 0.08, (y - top) / 0.1, (low - y) / 0.1)
        if self.near and self.beside == "right":
            ramps = (*ramps, (1 - _NAMES - x) / 0.06)
        out = np.ones(self.shape, np.float32)
        for ramp in ramps:
            ramp = np.clip(ramp, 0, 1)
            out *= ramp * ramp * (3 - 2 * ramp)
        return out * self.beside_key() if self.keyed and not self.near else out

    def beside_key(self):
        """0 behind the key, with a soft edge, 1 elsewhere: its words stand on plain ground."""
        rows, cols = np.mgrid[: self.shape[0], : self.shape[1]].astype(np.float32)
        x, y = self.at(rows, cols)
        left, right, low, top = self.key_box
        out = np.maximum(np.maximum(left - x, x - right), np.maximum(low - y, y - top))
        soft = np.clip(out / self.size_px(26), 0, 1)
        return (soft * soft * (3 - 2 * soft)).astype(np.float32)

    def close_up(self, got):
        """Close to some structures the others end softly before the words, not at the frame."""
        if not self.near:
            return got
        own = np.isin(got["ids"], [self.names.index(n) + 1 for n in self.near])
        room = np.where(own, 1.0, self.room()).astype(np.float32)
        got["cover"] = got["cover"] * room
        got["ids"] = np.where(room > 0.4, got["ids"], 0)
        return got

    def ground(self):
        return looks.ground(self.shape, self.paper, self.corner)

    def scratch_in_memory(self):
        """The layers are large and live for some seconds: keep them off the disk if there is
        plenty of memory. Files in memory count as memory, and others need theirs."""
        memory = Path("/dev/shm")
        if memory.is_dir() and shutil.disk_usage(memory).free > _PLENTY < memory_left():
            self.scratch = Path(tempfile.mkdtemp(prefix="studio-", dir=memory))
            atexit.register(shutil.rmtree, self.scratch, ignore_errors=True)
