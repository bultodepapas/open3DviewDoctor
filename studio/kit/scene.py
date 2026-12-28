# SPDX-License-Identifier: GPL-3.0-or-later
"""The Blender half of the templates: load, light, look, render, and prove nothing moved."""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
import OpenImageIO as oiio
import validate_job
from mathutils import Matrix, Vector

from . import geometry, marks, words

STUDIO = Path(__file__).resolve().parents[1]

BLENDER = (5, 2)
PATIENT_LEFT = Vector((1, 0, 0))
HEAD = Vector((0, 0, 1))
VIEWS = {
    # name: (direction from the centre to the camera, up), in Blender axes
    "anterior": (Vector((0, -1, 0)), HEAD),
    "posterior": (Vector((0, 1, 0)), HEAD),
    "left": (Vector((1, 0, 0)), HEAD),
    "right": (Vector((-1, 0, 0)), HEAD),
    "superior": (Vector((0, 0, 1)), Vector((0, 1, 0))),
    "inferior": (Vector((0, 0, -1)), Vector((0, -1, 0))),
}
#: Turned 38 degrees from the front or the back and 12 degrees up, as the viewer opens a model.
OBLIQUE = {
    "anterior_left": (-1, 1), "anterior_right": (-1, -1),
    "posterior_left": (1, 1), "posterior_right": (1, -1),
}  # fmt: skip
SCALE = 2  # every picture is rendered and marked at twice its size, then halved



def view_of(name):
    """(direction from the centre to the camera, up) of a named view, in Blender axes."""
    if name in VIEWS:
        return VIEWS[name]
    back, left = OBLIQUE[name]
    around, above = math.radians(38), math.radians(12)
    flat = Vector((left * math.sin(around), back * math.cos(around), 0))
    toward = flat * math.cos(above) + HEAD * math.sin(above)
    return toward, (HEAD - toward * HEAD.dot(toward)).normalized()


# Shares of the picture's width or height kept free of the model.
_SIDE, _TOP, _BOTTOM = 0.09, 0.09, 0.17


def fail(message):
    print(f"studio: {message}", file=sys.stderr)
    sys.exit(1)


def read_job(template):
    """The checked job named on the command line. Ends Blender if it may not run."""
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 1:
        fail("expected exactly one argument: the job description")
    if bpy.app.version[:2] != BLENDER:
        fail(f"this template is reviewed for Blender {BLENDER[0]}.{BLENDER[1]} only")
    try:
        job = validate_job.load(args[0])
        if job["template"] != template:
            fail(f"this script runs template '{template}'")
        validate_job.check_files(job)
    except validate_job.JobError as error:
        fail("; ".join(error.problems))
    return job


# -- the geometry lock ------------------------------------------------------------------


class GeometryLock:
    """Proof that Blender shows the vertices of the file, at import and after the last render."""

    def __init__(self, *models):
        self.file = {}
        for model in models:
            found = geometry.read_glb(model)
            if set(found) & set(self.file):
                fail("two files hold a structure of the same name")
            self.file |= found
        self.objects = {o.name: o for o in bpy.context.scene.objects if o.type == "MESH"}
        if set(self.objects) != set(self.file):
            fail("the structures in Blender are not those in the file")
        self.offset_m = 0.0
        meshes = list(self._meshes(evaluated=False))
        for name, points, triangles, matrix in meshes:
            placed = points.astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
            self.offset_m = max(
                self.offset_m, geometry.largest_offset_m(placed, self.file[name].points)
            )
            if len(triangles) != self.file[name].n_triangles:
                fail(f"{name}: Blender did not import every triangle")
        if self.offset_m > geometry.TOLERANCE_M:
            fail(f"Blender placed a vertex {self.offset_m * 1000:.6f} mm from the file")
        self.before = geometry.fingerprint(meshes)
        self.moves = {}
        self._stands = {name: (matrix, matrix) for name, _, _, matrix in meshes}
        self.n_points = sum(len(m[1]) for m in meshes)

    def _meshes(self, *, evaluated):
        graph = bpy.context.evaluated_depsgraph_get()
        for name, obj in self.objects.items():
            source = obj.evaluated_get(graph) if evaluated else obj
            mesh = source.to_mesh() if evaluated else source.data
            points = np.empty(3 * len(mesh.vertices), dtype=np.float32)
            mesh.vertices.foreach_get("co", points)
            corners = np.empty(len(mesh.loops), dtype=np.int32)
            mesh.loops.foreach_get("vertex_index", corners)
            if len(corners) != 3 * len(mesh.polygons):
                fail(f"{name}: a face is not a triangle")
            matrix = np.array(source.matrix_world, dtype=np.float32)
            yield name, points.reshape(-1, 3), corners.reshape(-1, 3), matrix
            if evaluated:
                source.to_mesh_clear()

    def move(self, name, by_m):
        """Lift a whole structure, for a picture that says so. Nothing else may move one."""
        was, _ = self._stands[name]
        obj = self.objects[name]
        obj.matrix_world = Matrix.Translation(by_m) @ Matrix(was.tolist())
        bpy.context.view_layer.update()
        now = np.array(obj.matrix_world, dtype=np.float32)
        wanted = was.copy()
        wanted[:3, 3] += np.asarray(by_m, dtype=np.float32)
        if np.abs(now - wanted).max() > geometry.TOLERANCE_M:
            fail(f"{name} could not be moved without turning or scaling it")
        self._stands[name] = (was, now)
        self.moves[name] = np.asarray(by_m, dtype=float)

    def _as_imported(self):
        """The meshes as drawn, each put back by exactly the move that was asked for."""
        for name, points, triangles, matrix in self._meshes(evaluated=True):
            was, stands = self._stands[name]
            yield name, points, triangles, was if np.array_equal(matrix, stands) else matrix

    def check(self):
        """Hash what Blender would draw now, modifiers included. Ends the job if it changed."""
        after = geometry.fingerprint(self._as_imported())
        if after != self.before:
            fail("the geometry changed inside Blender, so nothing it drew may be used")
        return {
            "unchanged": True,
            "sha256_at_import": self.before,
            "sha256_after_render": after,
            "vertices": self.n_points,
            "largest_offset_from_file_mm": self.offset_m * 1000,
            **(
                {"moved_apart_mm": {n: (1000 * m).round(3).tolist() for n, m in self.moves.items()}}
                if self.moves
                else {}
            ),
        }


# -- the scene --------------------------------------------------------------------------


class Studio:
    """One model, one camera, one light, and the marks that keep the picture honest."""

    #: Share of the picture's height that is kept free below the model.
    above, below = _TOP, _BOTTOM

    def __init__(self, job):
        self.job = job
        self.started = time.monotonic()
        self.render_seconds = 0.0
        self.more_seconds = {}
        tokens = json.loads((STUDIO.parent / "design" / "tokens.json").read_text(encoding="utf-8"))
        self.tokens = tokens
        self.size = (job["width"], job["height"])
        self.px = min(self.size) / tokens["scene"]["reference_short_side_px"]
        self._theme(job["theme"])

        bpy.ops.wm.read_factory_settings(use_empty=True)
        models = [job["model"], *([job["more"]] if job.get("more") else [])]
        for model in models:
            bpy.ops.import_scene.gltf(filepath=model, merge_vertices=False)
        self.lock = GeometryLock(*models)
        self.objects = self.lock.objects
        self.facts = {name: node.extras for name, node in self.lock.file.items()}
        self._refuse_what_cannot_be_shown()
        self.grid = geometry.read_grid(job["labels"]) if job["labels"] else None
        self.names = sorted(self.objects)
        self.shown = [n for n in self.names if n not in set(job["hide"])]
        if not self.shown:
            fail("every structure is hidden")
        self._materials()
        self._settings()
        self._camera_and_light()
        self.overlay = []
        self.scratch = Path(job["out_dir"])
        self.loaded = time.monotonic()

    def _theme(self, theme):
        scene = self.tokens["scene"]
        self.theme = theme
        self.paper = marks.hex_colour(scene["background"][theme])
        self.ink = marks.hex_colour(scene["ink"][theme])
        self.line = marks.hex_colour(scene["edge"][theme])

    def _refuse_what_cannot_be_shown(self):
        named = set(self.job["hide"]) | set(self.job.get("focus", []))
        unknown = sorted(named - set(self.objects))
        if unknown:
            fail(f"the model has no structure called {', '.join(unknown)}")
        for name, facts in self.facts.items():
            if facts.get("state") not in ("consistent", "check_with_care"):
                fail(f"{name}: its state does not allow it to be shown")
            if facts.get("tier") not in ("A", "B"):
                fail(f"{name}: tier {facts.get('tier')} has no reviewed look in this template")

    def need_grid_for(self, names):
        """A cut face can only be marked if it is known where the images end."""
        if self.grid is None and any(self.facts[n].get("partial") for n in names):
            fail("labels is required: a structure shown here continues beyond the scan")

    def _materials(self):
        """Matt, in the colour stored in the file. No highlight: a wet look suggests detail."""
        self.colours = np.zeros((len(self.names) + 1, 3))
        for number, name in enumerate(self.names, start=1):
            obj = self.objects[name]
            obj.pass_index = number
            (slot,) = obj.material_slots
            shader = next(n for n in slot.material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            colour = shader.inputs["Base Color"].default_value[:3]
            self.colours[number] = colour
            material = bpy.data.materials.new(f"studio-{name}")
            tree = material.node_tree
            tree.nodes.clear()
            matt = tree.nodes.new("ShaderNodeBsdfDiffuse")
            matt.inputs["Color"].default_value = (*colour, 1.0)
            output = tree.nodes.new("ShaderNodeOutputMaterial")
            tree.links.new(matt.outputs["BSDF"], output.inputs["Surface"])
            face = tree.nodes.new("ShaderNodeNewGeometry")
            aov = tree.nodes.new("ShaderNodeOutputAOV")
            aov.aov_name = "face"
            tree.links.new(face.outputs["True Normal"], aov.inputs["Color"])
            slot.material = material

    def _settings(self):
        scene = bpy.context.scene
        self.scene = scene
        scene.render.engine = "CYCLES"
        self.device = use_gpu(scene)
        cycles = scene.cycles
        # Fixed noise and no denoiser: a denoiser may invent or remove small detail.
        cycles.seed, cycles.use_animated_seed = self.job["seed"], False
        cycles.use_denoising = False
        cycles.use_adaptive_sampling = False
        cycles.samples = max(1, math.ceil(self.job["samples"] / SCALE**2))
        # No bounced light, so that no structure is tinted by its neighbour.
        cycles.max_bounces = cycles.diffuse_bounces = cycles.glossy_bounces = 0
        cycles.pixel_filter_type = "BOX"
        render = scene.render
        render.resolution_x, render.resolution_y = (SCALE * n for n in self.size)
        render.resolution_percentage = 100
        render.film_transparent = True
        render.use_persistent_data = True
        render.image_settings.media_type = "MULTI_LAYER_IMAGE"
        render.image_settings.file_format = "OPEN_EXR_MULTILAYER"
        render.image_settings.color_depth = "32"
        render.image_settings.exr_codec = "NONE"
        layer = scene.view_layers[0]
        layer.use_pass_z = layer.use_pass_object_index = layer.use_pass_position = True
        layer.aovs.add().name = "face"

    def _camera_and_light(self):
        light = self.tokens["scene"]["flat_light"]
        # The two lights keep the ratio of the tokens and add up to 1, so that a surface facing
        # the light has exactly the colour stored in the file.
        total = light["ambient"] + light["key"]
        world = bpy.data.worlds.new("world")
        world.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
        world.node_tree.nodes["Background"].inputs["Strength"].default_value = (
            light["ambient"] / total
        )
        self.scene.world = world
        data = bpy.data.cameras.new("camera")
        data.type = "ORTHO"
        self.camera = bpy.data.objects.new("camera", data)
        self.scene.collection.objects.link(self.camera)
        self.scene.camera = self.camera
        sun = bpy.data.lights.new("key", type="SUN")
        sun.energy, sun.angle = math.pi * light["key"] / total, 0.0
        sun.use_shadow = light["shadows"]
        self.sun = bpy.data.objects.new("key", sun)
        self.scene.collection.objects.link(self.sun)
        # Fixed to the camera: every view and every frame is lit the same way.
        self.key_direction = Vector(light["key_direction_camera"]).normalized()

    # -- framing --------------------------------------------------------------------

    def points(self, names):
        return np.concatenate([self.lock.file[n].points for n in names])

    def frame(self, centre, wide_m, high_m, depth_m):
        """Fix the scale: the box of this size fits between the margins, in every view after."""
        width, height = self.size
        self.centre = Vector(centre)
        self.metres_wide = max(
            wide_m / (1 - 2 * _SIDE), high_m / (1 - self.above - self.below) * width / height
        )
        self.metres_high = self.metres_wide * height / width
        self.distance = depth_m + 1.0
        self.aside = 0.0  # how far the model stands to the left of the middle, in metres
        data = self.camera.data
        data.sensor_fit = "HORIZONTAL"
        data.ortho_scale = self.metres_wide
        data.clip_start, data.clip_end = 0.01, 2 * self.distance

    def look(self, toward, up):
        """Put the camera on the side ``toward`` and draw letters, scale bar and notice."""
        toward = toward.normalized()
        right = up.cross(toward).normalized()
        turn = Matrix((right, up, toward)).transposed()
        lift = (self.below - self.above) / 2 * self.metres_high
        self.camera.matrix_world = Matrix.LocRotScale(
            self.centre + toward * self.distance - up * lift + right * self.aside, turn, None
        )
        key = turn @ self.key_direction
        self.sun.matrix_world = key.to_track_quat("Z", "Y").to_matrix().to_4x4()
        self.right, self.toward = right, toward
        for obj in self.overlay:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            (bpy.data.curves if isinstance(data, bpy.types.Curve) else bpy.data.meshes).remove(data)
        self.overlay = []

        lateral, facing = PATIENT_LEFT.dot(right), PATIENT_LEFT.dot(toward)
        letter = 26 * self.px * self.metres_wide / self.size[0]
        reach = self.metres_wide * (0.5 - _SIDE / 2) - self.aside
        top = self.metres_high * (0.5 - _TOP / 2)
        letters = marks.side_letters(lateral, facing, reach, 1.6 * letter)
        letters = [(text, x - self.aside) for text, x in letters]
        for text, x in letters:
            self._text(text, x, top, letter, "CENTER")
        bar_mm = marks.bar_length_mm(self.metres_wide * 1000)
        left, bottom = -self.metres_wide / 2, -self.metres_high / 2
        base = bottom + 0.105 * self.metres_high
        start = left + self.metres_wide * _SIDE / 2
        self._bar(start, start + bar_mm / 1000, base, 3 * self.px)
        small = 15 * self.px * self.metres_wide / self.size[0]
        self._text(f"{bar_mm} mm", start, base + 0.9 * small, small, "LEFT")
        self._text(
            words.NOTICE[self.job["language"]],
            0,
            bottom + 0.022 * self.metres_high,
            small,
            "CENTER",
        )
        self.legend_at = (bottom + 0.058 * self.metres_high, small)
        return {
            "letters": [
                {"letter": text, "x": round(0.5 + x / self.metres_wide, 4)} for text, x in letters
            ],
            "scale_bar_mm": bar_mm,
            "mm_per_pixel": self.metres_wide * 1000 / self.size[0],
        }

    def legend(self, names, *, marked):
        """Say what the marks mean, but only those that can appear in this picture."""
        language, parts = self.job["language"], []
        if marked and any(self.facts[n].get("partial") for n in names):
            parts.append(f"/// {words.PARTIAL[language]}")
        if marked and any(self.facts[n]["state"] == "check_with_care" for n in names):
            parts.append(f"- - - {words.CHECK_WITH_CARE[language]}")
        if marked and any(self.facts[n]["tier"] == "B" for n in names):
            parts.append(f"\u2014 {words.TIER_B[language]}")
        if parts:
            y, size = self.legend_at
            self._text("      ".join(parts), 0, y, size, "CENTER")

    def _ink_material(self, colour=None):
        """The colour of the theme's text. ``colour`` is for a stage that draws a key."""
        material = bpy.data.materials.get("studio-ink")
        if material is None:
            material = bpy.data.materials.new("studio-ink")
            tree = material.node_tree
            tree.nodes.clear()
            glow = tree.nodes.new("ShaderNodeEmission")
            glow.inputs["Color"].default_value = (*marks.to_linear(self.ink), 1.0)
            output = tree.nodes.new("ShaderNodeOutputMaterial")
            tree.links.new(glow.outputs["Emission"], output.inputs["Surface"])
        return material

    def _place(self, name, data, x, y, colour=None):
        obj = bpy.data.objects.new(name, data)
        data.materials.append(self._ink_material(colour))
        self.scene.collection.objects.link(obj)
        obj.matrix_world = self.camera.matrix_world @ Matrix.Translation((x, y, -0.5))
        self.overlay.append(obj)

    def _text(self, body, x, y, size, align, colour=None):
        curve = bpy.data.curves.new("text", type="FONT")
        curve.body, curve.size = body, size
        curve.align_x, curve.align_y = align, "CENTER"
        self._place("text", curve, x, y, colour)

    def _bar(self, x0, x1, y, thick_px):
        half = thick_px * self.metres_wide / self.size[0] / 2
        mesh = bpy.data.meshes.new("scale-bar")
        mesh.from_pydata(
            [(x0, -half, 0), (x1, -half, 0), (x1, half, 0), (x0, half, 0)], [], [(0, 1, 2, 3)]
        )
        self._place("scale-bar", mesh, 0, y)

    # -- drawing --------------------------------------------------------------------

    def draw(self, names, *, overlay, path=None):
        """Render these structures and return the picture's layers as arrays. The file is kept
        only if ``path`` says where."""
        wanted = set(names)
        for name, obj in self.objects.items():
            obj.hide_render = name not in wanted
        for obj in self.overlay:
            obj.hide_render = not overlay
        kept, path = path is not None, path or self.scratch / ".layers.exr"
        self.scene.render.filepath = str(path)
        started = time.monotonic()
        bpy.ops.render.render(write_still=True)
        self.render_seconds += time.monotonic() - started
        try:
            return self._read_layers(path)
        finally:
            if not kept:
                path.unlink(missing_ok=True)

    def _channels(self, path):
        """Every channel of the rendered file by the last two parts of its name."""
        source = oiio.ImageInput.open(str(path))
        if source is None:
            fail("the rendered layers cannot be read")
        try:
            found = {}
            part = 0
            while source.seek_subimage(part, 0):
                spec = source.spec()
                pixels = source.read_image(part, 0, 0, spec.nchannels, "float")
                for i, name in enumerate(spec.channelnames):
                    found[".".join(name.split(".")[-2:])] = pixels[..., i]
                part += 1
        finally:
            source.close()
        return found

    def _read_layers(self, path):
        found = self._channels(path)

        def layer(name, parts):
            keys = [f"{name}.{p}" for p in parts]
            if any(k not in found for k in keys):
                fail(f"the render has no layer {name}: {sorted(found)}")
            return np.stack([found[k] for k in keys], axis=-1)

        return {
            "colour": layer("Combined", "RGBA"),
            "depth": layer("Depth", "Z" if "Depth.Z" in found else "V")[..., 0],
            "ids": np.rint(
                layer("Object Index", "X" if "Object Index.X" in found else "V")[..., 0]
            ).astype(np.int32),
            "place": layer("Position", "XYZ"),
            "face": layer("face", "RGB" if "face.R" in found else "XYZ"),
        }

    def picture(self, layers):
        """The lit picture over the paper colour, in sRGB."""
        alpha = np.clip(layers["colour"][..., 3:], 0.0, 1.0)
        lit = layers["colour"][..., :3] / np.maximum(alpha, 1e-6)
        paper = self.paper.astype(np.float32)
        return marks.to_srgb(lit) * alpha + paper * (1 - alpha)

    def mark(self, picture, layers, names):
        """Draw edges, tier pattern, cut faces and the dashed outline of these structures."""
        tokens, ids = self.tokens, layers["ids"]
        px = SCALE * self.px
        numbers = {n: self.names.index(n) + 1 for n in names}
        gapped = [numbers[n] for n in names if self.facts[n]["tier"] == "B"]
        partial = {n: numbers[n] for n in names if self.facts[n].get("partial")}
        if gapped:
            self._mark_gaps(picture, layers, np.isin(ids, gapped), px)
        cut = np.zeros(ids.shape, dtype=bool)
        if partial:
            self._mark_cut_faces(picture, layers, np.isin(ids, list(partial.values())), cut, px)
        picture[marks.outline(ids, tokens["scene"]["edge"]["width_px"] * px)] = self.line
        if cut.any():
            width = tokens["partial"]["cut_edge"]["width_px"] * px
            picture[marks.outline(np.where(cut, ids, 0), width)] = self.ink
        boxes = marks.boxes(ids, len(self.names), margin=math.ceil(4 * px))
        for name, number in numbers.items():
            look = tokens["state"][self.facts[name]["state"]]["silhouette"]
            if look and number in boxes:
                box = boxes[number]
                on, off = (n * px for n in look["dash_px"])
                dashes = marks.dashed_outline(ids[box] == number, look["width_px"] * px, on, off)
                picture[box][dashes] = self.ink
        seen = np.bincount(ids[cut], minlength=len(self.names) + 1)
        return picture, {n: int(seen[number] / SCALE**2) for n, number in partial.items()}

    def _mark_gaps(self, picture, layers, where, px):
        """Tier B: a line on each source slice, or dots if the slices are not known."""
        axis = self.grid.slice_axis if self.grid is not None else None
        if axis is None:
            look = self.tokens["pattern"]["stipple"]
            drawn = marks.stipple(where.shape, look["pitch_px"] * px, look["dot_px"] * px)
        else:
            look = self.tokens["pattern"]["slice_lines"]
            level = self.grid.to_index(layers["place"].astype(np.float64))[..., axis]
            drawn = marks.slice_lines(level, look["width_px"] * px, look["min_spacing_px"] * px)
        where = where & (drawn > 0)
        plain, weight = picture[where], (drawn[where] * look["opacity"])[:, None]
        darker = marks.shift_lightness(marks.to_linear(plain), look["lightness_shift"])
        picture[where] = plain + (marks.to_srgb(darker) - plain) * weight

    def _mark_cut_faces(self, picture, layers, where, cut, px):
        """Where the images end: flat colour without light, hatched. Fills in ``cut``."""
        face, look = self.tokens["partial"]["cut_face"], self.tokens["pattern"]["cut_hatch"]
        axes = self.grid.index_to_blender[:3, :3]
        normal = layers["face"][where] @ (axes / np.linalg.norm(axes, axis=0))
        normal = normal / np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
        cut[where] = marks.on_cut_face(
            self.grid.to_index(layers["place"][where].astype(np.float64)),
            normal,
            self.grid.shape,
            self.tokens["partial"]["tolerance_voxels"],
            self.tokens["partial"]["tolerance_deg"],
        )
        flat = marks.scale_chroma(self.colours[layers["ids"][cut]], face["chroma_scale"])
        flat = marks.shift_lightness(flat, face["lightness_shift"])
        dark = marks.shift_lightness(flat, look["lightness_shift"])
        lines = marks.hatch(cut.shape, look["pitch_px"] * px, look["width_px"] * px, falling=False)
        weight = (lines[cut] * look["opacity"])[:, None]
        picture[cut] = marks.to_srgb(flat + (dark - flat) * weight)

    # -- results --------------------------------------------------------------------

    def save(self, picture, name):
        """Write a PNG that carries the notice in its metadata too, and no path or date."""
        small = np.clip(marks.half_size(picture), 0.0, 1.0)
        pixels = np.rint(small * 255).astype(np.uint8)
        spec = oiio.ImageSpec(pixels.shape[1], pixels.shape[0], 3, "uint8")
        spec.attribute("oiio:ColorSpace", "sRGB")
        spec.attribute("ImageDescription", words.NOTICE[self.job["language"]])
        target = oiio.ImageOutput.create("png")
        path = str(Path(self.job["out_dir"]) / name)
        if not target.open(path, spec) or not target.write_image(pixels) or not target.close():
            fail(f"{name} could not be written")

    def finish(self, pictures, roles, extra=None):
        """Check the geometry once more, then write the record. No record, no valid job."""
        record = {
            "template": self.job["template"],
            "version": self.job["version"],
            "model_sha256": self.job["model_sha256"],
            "blender": bpy.app.version_string,
            "device": self.device,
            "settings": {
                "samples_per_pixel": self.scene.cycles.samples * SCALE**2,
                "seed": self.job["seed"],
                "denoiser": None,
                "size": list(self.size),
            },
            "geometry": self.lock.check(),
            "structures": [
                {
                    "key": n,
                    "role": roles[n],
                    "tier": self.facts[n]["tier"],
                    "state": self.facts[n]["state"],
                    "partial": bool(self.facts[n].get("partial")),
                }
                for n in self.shown
            ],
            "pictures": pictures,
            "notice": words.NOTICE[self.job["language"]],
            **(extra or {}),
            "seconds": {
                "load": round(self.loaded - self.started, 2),
                "render": round(self.render_seconds, 2),
                **{k: round(v, 2) for k, v in self.more_seconds.items()},
                "total": round(time.monotonic() - self.started, 2),
            },
        }
        text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
        (Path(self.job["out_dir"]) / "render.json").write_text(text, encoding="utf-8")


def use_gpu(scene):
    scene.cycles.device = "CPU"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "METAL"):
        try:
            preferences.compute_device_type = kind
        except TypeError:  # this build of Blender does not know the kind
            continue
        preferences.get_devices()
        if any(d.type == kind for d in preferences.devices):
            for device in preferences.devices:
                device.use = device.type == kind
            scene.cycles.device = "GPU"
            return kind
    return "CPU"
