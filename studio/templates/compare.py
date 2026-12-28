# SPDX-License-Identifier: GPL-3.0-or-later
"""Two models of one person side by side, and a third time by how far apart their surfaces are.

Run by Blender as a subprocess:
    blender -b --offline-mode --factory-startup --python-exit-code 1 -P compare.py -- job.json

``model`` stands on the left and is the first, ``other_model`` in the middle is the second. On the
right the second one again: the colour of every point is its distance to the surface of the same
structure in the first. If the first names it differently, as when one of the two has a name for
every level and the other has not, it is compared with the parts of its kind that have no namesake. The distances are worked out here, from the two files. The picture says
how far, never which one is better. Both models carry the marks of what they rest on.
"""

import sys
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import geometry, looks, marks, words
from kit import scene as kit
from kit.arrange import in_layers
from kit.stage import UNMEASURED, Stage

_MODEL = ("model", "model_sha256", "labels", "more", "more_sha256", "run", "agent_version")
#: The look of all three: shape, and no colour that could be taken for the scale.
LOOK = "clay"
#: A distance that stands for: the first model has no such structure.
_NOWHERE = -1.0
_ATTRIBUTE = "apart_mm"


def main():
    job = kit.read_job("compare")
    Path(job["out_dir"]).mkdir(parents=True, exist_ok=True)
    files = [read(job, ""), read(job, "other_")]
    named = {n for field in ("hide", "close") for n in job[field]}
    if unknown := sorted(named - set(files[0]) - set(files[1])):
        kit.fail(f"neither model has a structure called {', '.join(unknown)}")
    first = Side(own_job(job, "", files[0]))
    apart, facts = distances(files, set(job["hide"]), first.tokens)
    left_out = first.leave_out()
    first.besides = both = in_picture(job, files, first)
    first.told = told = any(
        node.extras.get("tier") == "D" and n not in job["hide"] for file in files for n, node in file.items()
    )
    half = {view: first.make(first_model, view) for view in job["views"]}
    before = first.lock.check()
    said = first.trust(first.shown)

    second = Side(own_job(job, "other_", files[1]), apart)
    left_out |= second.leave_out()
    second.besides, second.told, second.said = both, told, said
    second.titles = [title(job, side) for side in ("", "other_")]
    second.scale = scale(apart, second.shown, second.tokens["compare"])
    used = {n for f in facts.values() for n in f.get("compared_with", ())}
    gone = left_out | used | set(files[1]) | set(job["hide"])
    second.only_there = len([n for n in files[0] if n not in gone])
    second.other_name = len([n for n in second.shown if facts.get(n, {}).get("compared_with")])
    pictures = []
    for view in job["views"]:
        second.half, second.first_spots, second.first_ids = half.pop(view)
        picture, seen = second.make(second_model, view)
        name = f"{view}.png"
        second.save(second.write_over(picture), name)
        pictures.append({"file": name, "view": view, **seen})
    second.finish(
        pictures,
        second.role,
        {
            "model_sha256": job["model_sha256"],
            "other_model_sha256": job["other_model_sha256"],
            "other_geometry": before,
            "left_out": sorted(left_out),
            "close": job["close"],
            "scale_ends_at_mm": second.scale,
            "distance": facts,
        },
    )


# -- the two files ----------------------------------------------------------------------


def read(job, side):
    """Every structure of one side, as the files hold it."""
    found = geometry.read_glb(job[f"{side}model"])
    return found | (geometry.read_glb(job[f"{side}more"]) if job[f"{side}more"] else {})


def own_job(job, side, file):
    """The job of one side alone, as :class:`Stage` reads it."""
    own = {k: job[f"{side}{k}"] for k in _MODEL}
    here = {k: [n for n in job[k] if n in file] for k in ("hide", "close")}
    return {**job, **own, **here, "look": LOOK, "focus": [], "marks": "words", "image": None}


def in_picture(job, files, stage):
    """The points that both cameras must have in the picture."""
    wanted = set(job["close"]) or {
        n for file in files for n in file if n not in job["hide"] and stage.is_clear(n)
    }
    return np.concatenate([file[n].points for file in files for n in sorted(wanted) if n in file])


def distances(files, hidden, tokens):
    """For every structure of the second model: each point's distance in mm to the surface of the
    same structure in the first. And the same the other way round, for the record."""
    apart, facts, alone = {}, {}, {}
    for name, node in files[0].items():
        if name not in files[1] and name not in hidden and node.extras.get("tier") != "D":
            alone.setdefault(looks.part_of(name, tokens), []).append(name)
    for name, node in files[1].items():
        there = files[0].get(name)
        if name in hidden or "D" in (node.extras.get("tier"), there and there.extras.get("tier")):
            continue
        if there is None:
            names = alone.get(looks.part_of(name, tokens), [])
            apart[name] = np.full(len(node.points), _NOWHERE, np.float32)
            if names:
                away = apart[name] = np.min([nearest(node, files[0][n]) for n in names], axis=0)
                facts[name] = {"compared_with": names, **far(away, "")}
            continue
        same = np.array_equal(node.points, there.points) and np.array_equal(
            node.triangles, there.triangles
        )
        apart[name] = np.zeros(len(node.points), np.float32) if same else nearest(node, there)
        back = apart[name] if same else nearest(there, node)
        facts[name] = {
            "same": same,
            **far(apart[name], ""),
            **far(back, "_back"),
        }
    return apart, facts


def far(away, which):
    return {
        f"p95{which}_mm": round(float(np.percentile(away, 95)), 3),
        f"largest{which}_mm": round(float(away.max()), 3),
    }


def nearest(node, there):
    # In mm: the search of Blender works with 32-bit numbers.
    middle = there.points.mean(axis=0)
    tree = BVHTree.FromPolygons(
        ((there.points - middle) * 1000).tolist(), there.triangles.tolist(), all_triangles=True
    )
    points = ((node.points - middle) * 1000).tolist()
    return np.array([tree.find_nearest(p)[3] for p in points], np.float32)


def scale(apart, shown, look):
    """Where the scale of colours ends: the first step that nearly all points stay within."""
    found = [a for n, a in apart.items() if n in shown and a[0] != _NOWHERE]
    most = float(np.quantile(np.concatenate(found), look["share_within"])) if found else 0.0
    return next((s for s in look["steps_mm"] if s >= most), look["steps_mm"][-1])


# -- one side ---------------------------------------------------------------------------


class Side(Stage):
    keyed, above, below = False, 0.13, 0.25
    between = 0.115, 0.755  # clear of the titles and of the lines under each column
    #: Whether a part without a measured shape is in one of the models: its word needs room.
    told = False

    def __init__(self, job, apart=None):
        self.apart = apart or {}
        super().__init__(job)
        self.scratch_in_memory()

    def _theme(self, theme):
        super()._theme(theme)
        self.preset = {**self.preset, "names": False}

    @property
    def beside(self):
        return "both" if self.told else None

    def is_clear(self, name):
        """Whether the look draws this structure at full strength, by what it is."""
        return self.preset["finish"][looks.part_of(name, self.tokens)] not in ("veil", "trace")

    def leave_out(self):
        gone = {n for n in self.shown if not self.is_clear(n) and self._kind(n) not in UNMEASURED}
        self.shown = [n for n in self.shown if n not in gone]
        if not self.shown:
            kit.fail("this look leaves out every structure of a model")
        self.need_grid_for(self.shown)
        return gone

    def _settings(self):
        super()._settings()
        aov = self.scene.view_layers[0].aovs.add()
        aov.name, aov.type = _ATTRIBUTE, "VALUE"

    def _material(self, name, colour):
        material = super()._material(name, colour)
        if name in self.apart:
            mesh, tree = self.objects[name].data, material.node_tree
            mesh.attributes.new(_ATTRIBUTE, "FLOAT", "POINT").data.foreach_set("value", self.apart[name])
            read = tree.nodes.new("ShaderNodeAttribute")
            read.attribute_name = _ATTRIBUTE
            self._aov(tree, _ATTRIBUTE, read.outputs["Fac"], value=True)
        return material

    def _read_layers(self, path):
        channels = self._channels(path)
        self._channels = lambda _: channels  # read once, for both
        try:
            got = super()._read_layers(path)
        finally:
            del self._channels
        found = channels.get(f"{_ATTRIBUTE}.X", channels.get(f"{_ATTRIBUTE}.V"))
        got[_ATTRIBUTE] = found / np.maximum(got["cover"], 1e-4)
        return got

    def by_distance(self, names):
        """These structures in the colours of the scale. What the AI modelled keeps its lines."""
        got = self.draw(names, overlay=False)
        look, ids = self.tokens["compare"], got["ids"]
        stops = marks.to_linear(np.array([marks.hex_colour(c) for c in look["scale"]]))
        at = np.clip(got[_ATTRIBUTE] / self.scale, 0, 1) * (len(stops) - 1)
        colour = np.stack([np.interp(at, range(len(stops)), stops[:, k]) for k in range(3)], axis=-1)
        only = [self.names.index(n) + 1 for n in names if self.apart[n][0] == _NOWHERE]
        colour[np.isin(ids, only)] = marks.to_linear(marks.hex_colour(look["only_here"]))
        facing = np.abs(got["soft"] @ np.asarray(self.toward, dtype=np.float32))
        light = (0.62 + 0.38 * facing) * (0.72 + 0.28 * np.clip(got["hollow"], 0, 1))
        colour = (colour * light[..., None]).astype(np.float32)
        modelled = np.isin(ids, [self.names.index(n) + 1 for n in names if self.facts[n]["tier"] == "C"])
        if modelled.any():
            look, px = self.tokens["pattern"]["diagonal_hatch"], kit.SCALE * self.px
            drawn = marks.hatch(ids.shape, look["pitch_px"] * px, look["width_px"] * px, falling=True)
            on = (drawn[modelled] * look["opacity"])[:, None]
            colour[modelled] += (0.35 * colour[modelled] - colour[modelled]) * on
        got["colour"] = colour
        return self.close_up(got)


def first_model(stage, view):
    stage.stand(view, stage.shown, columns=3)
    picture, ids = column(stage, stage.ground(), -1)
    return picture, stage.spots(ids, []), ids


def second_model(stage, view):
    facts = stage.stand(view, stage.shown, columns=3)
    picture, _ = column(stage, stage.ground() if stage.shooting else stage.half, 0)
    stage.step_aside(stage.pitch)
    unproven = [n for n in stage.shown if n not in stage.apart]
    known = [n for n in stage.shown if n in stage.apart]
    parts, ids, nearest = [], np.zeros(stage.shape, np.int32), np.full(stage.shape, np.inf)
    for names, draw in ((known, stage.by_distance), (unproven, lambda n: stage.close_up(stage.unmeasured(n)))):
        if names:
            got = draw(names)
            parts.append(looks.Layer(got["colour"], got["cover"], got["depth"]))
            nearer = (got["ids"] > 0) & (got["depth"] < nearest)
            ids[nearer], nearest[nearer] = got["ids"][nearer], got["depth"][nearer]
    picture = looks.join(parts, picture)
    stage.step_back()
    facts["names"] = stage.names_beside(ids, [])
    if not stage.shooting:
        facts["names"] += stage.write_beside(stage.first_spots, stage.first_ids, left=True)
    facts["says"] = write(stage)
    return picture, facts


def column(stage, picture, place):
    stage.step_aside(place * stage.pitch)
    parts, ids = in_layers(stage, stage.shown)
    picture = looks.join(parts, picture)
    stage.step_back()
    return picture, ids


# -- the words --------------------------------------------------------------------------


def write(stage):
    """What each column is, what its surfaces rest on, and the scale of the third."""
    language, tokens = stage.job["language"], stage.tokens["compare"]
    size, wide = stage.size_px(15), stage.pitch
    top, low = 0.402 * stage.metres_high, (0.5 - 0.235) * -stage.metres_high
    titles = [*stage.titles, words.COMPARE["apart"][language]]
    for n, text in enumerate(titles):
        stage._text(text, (n - 1) * wide, top, 1.15 * size, "CENTER")
    trust = [stage.said, stage.trust(stage.shown)]
    for n, said in enumerate(trust):
        small = 0.86 * size
        start = (n - 1) * wide - 0.25 * small * max(map(len, said))
        for k, phrase in enumerate(said):
            stage._text(phrase, start, low - 1.7 * k * small, small, "LEFT")
    more = legend(stage, wide, low, 0.86 * size, tokens, language)
    y = stage.legend_at[0]
    stage._text(words.COMPARE["neither"][language], 0, y, size, "CENTER")
    return {"titles": titles, "trust": trust, "legend": more}


def title(job, side):
    language = job["language"]
    run, version = job[f"{side}run"], job[f"{side}agent_version"]
    if job["titled"] == "before_and_now":
        return words.COMPARE["now" if side else "before"][language]
    if run is None:
        return words.COMPARE["by_ai" if version else "measured"][language]
    return words.COMPARE["version" if version else "run"][language].format(run=run, version=version)


def legend(stage, x, y, size, tokens, language):
    """The scale as a bar with its ends in mm, and how far most and all of the surface lie."""
    said = words.COMPARE
    known = [stage.apart[n] for n in stage.shown if n in stage.apart and stage.apart[n][0] != _NOWHERE]
    only_here = sum(n in stage.apart and stage.apart[n][0] == _NOWHERE for n in stage.shown)
    every = np.concatenate(known) if known else np.zeros(1)
    half, steps = 0.3 * stage.pitch, 48
    stops = marks.to_linear(np.array([marks.hex_colour(c) for c in tokens["scale"]]))
    for n in range(steps):
        at = (n + 0.5) / steps * (len(stops) - 1)
        colour = tuple(float(np.interp(at, range(len(stops)), stops[:, k])) for k in range(3))
        left, right = (x - half + 2 * half * m / steps for m in (n, n + 1))
        stage._line([(left, y - 1.5 * size), (right, y - 1.5 * size)], 9, colour)
    number = decimal(language)
    stage._text(said["scale"][language], x, y, size, "CENTER")
    ends = ["0", number(stage.scale / 2), said["or_more"][language].format(mm=number(stage.scale))]
    for text, at in zip(ends, (-half, 0, half), strict=True):
        stage._text(text, x + at, y - 2.9 * size, 0.9 * size, "CENTER")
    if known and every.max() == 0 and not only_here and not stage.only_there:
        lines = [said["same"][language]]
    else:
        most, whole = float(np.percentile(every, 95)), float(every.max())
        lines = [said["within"][language].format(most=number(most), all=number(whole, up=True))]
    for count, key in ((only_here, "only_here"), (stage.only_there, "only_there")):
        if count:
            lines.append(said[key][language].format(n=count))
    if stage.other_name:
        lines.extend(said["other_name"][language].format(n=stage.other_name).split("\n"))
    for n, line in enumerate(lines):
        stage._text(line, x, y - (4.6 + 1.6 * n) * size, size, "CENTER")
    if only_here:
        colour = tuple(marks.to_linear(marks.hex_colour(tokens["only_here"])))
        stage._dot(x - 0.24 * len(lines[1]) * size - 1.1 * size, y - 6.2 * size, 6, colour, near=0.01)
    return [said["scale"][language], *ends, *lines]


def decimal(language):
    """Numbers with at most one digit after the point, or two if they are small."""

    def write_it(value, up=False):
        digits = 2 if value < 1 else 1
        value = np.ceil(value * 10**digits) / 10**digits if up else round(value, digits)
        text = f"{value:.{digits}f}".rstrip("0").rstrip(".") if value else "0"
        return text.replace(".", ",") if language == "es" else text

    return write_it


main()
