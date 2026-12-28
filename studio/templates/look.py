# SPDX-License-Identifier: GPL-3.0-or-later
"""A picture in a named look: light, material and what is seen through (docs/design.md, "Looks").

Run by Blender as a subprocess:
    blender -b --offline-mode --factory-startup --python-exit-code 1 -P look.py -- job.json

The looks are presets in design/tokens.json. A job names one. No look changes a surface, and
every look says in the picture what its surfaces rest on. One of them lifts whole structures
apart: the picture says so, and the record holds by how much.
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import geometry, looks, marks
from kit import scene as kit
from kit.arrange import glow, in_layers
from kit.stage import UNMEASURED, Stage


def main():
    job = kit.read_job("look")
    Path(job["out_dir"]).mkdir(parents=True, exist_ok=True)
    stage = Stage(job)
    stage.scratch_in_memory()
    arrange = stage.preset["arrange"]
    draw = {"whole": whole, "apart": apart, "cut": cut, "through": through, "layers": layers}[arrange]
    left_out = stage.of_role("context") if arrange in ("apart", "cut") else []
    if arrange == "apart":
        left_out += [n for n in stage.shown if stage.part[n] in ("cord", "canal")]
        lift_apart(stage, [n for n in stage.shown if n not in left_out])
    stage.shown = [n for n in stage.shown if n not in left_out]
    if not stage.shown:
        kit.fail("this look leaves out every structure of the model")
    stage.need_grid_for(stage.shown)
    pictures = []
    for view in job["views"]:
        picture, facts = stage.make(draw, view)
        name = f"{view}.png"
        stage.save(stage.write_over(picture), name)
        pictures.append({"file": name, "view": view, **facts})
    stage.finish(
        pictures,
        stage.role,
        {"look": job["look"], "theme": stage.theme, "marks": job["marks"], "left_out": sorted(left_out),
         "close": job["close"], "around": job["around"], "pixels_of_closed_slits": stage.slits_closed},
    )


def whole(stage, view):
    clear = [n for n in stage.shown if stage.role[n] != "context"] or stage.shown
    facts = stage.stand(view, clear)
    parts, ids = in_layers(stage, stage.shown)
    picture = glow(stage, looks.join(parts, stage.ground()), ids)
    if stage.preset["names"]:
        facts["names"] = stage.names_beside(ids, clear)
    facts["key"] = stage.key(clear, ids)
    return picture, facts


def lift_apart(stage, names):
    """A separate part goes with the structure it belongs to."""
    heights = {}
    for name in sorted(names):  # the structure itself comes before its parts
        heights.setdefault(looks.owner_of(name), float(stage.lock.file[name].points[:, 2].mean()))
    by = looks.apart(heights, stage.preset["gap_mm"] / 1000)
    for name in names:
        stage.lock.move(name, (0.0, 0.0, by[looks.owner_of(name)]))


apart = whole


def cut(stage, view):
    """Half of the model, with the scan's own image on the cut."""
    middle = [n for n in stage.shown if stage.part[n] in ("cord", "canal")] or stage.shown
    facts = stage.stand(view, stage.shown)
    at = np.concatenate([stage.lock.file[n].points for n in middle])
    if stage.near:  # its middle at this height, not that of the whole spine
        heights = np.concatenate([stage.lock.file[n].points[:, 2] for n in stage.near])
        level = at[(at[:, 2] >= heights.min()) & (at[:, 2] <= heights.max())]
        at = level if len(level) else at
    depth = float(np.median((at - np.array(stage.centre)) @ np.array(stage.toward)))
    ground, path = stage.ground(), stage.job["image"]
    grey = None
    if path:
        stage.scan = getattr(stage, "scan", None) or geometry.read_image(path)
        grey, covered = stage.scan.grey(stage.plane_places(depth))
        grey = marks.to_linear(grey).astype(np.float32)[..., None]
        # Around the model the image goes on, dimmed: this is where the model comes from.
        far = np.where(covered, 0.55, 0.0) * (stage.room() if stage.near else stage.beside_key())
        far = far[..., None].astype(np.float32)
        ground = ground * (1 - far) + grey * 0.6 * far
    parts, ids, nearest = [], np.zeros(stage.shape, np.int32), np.full(stage.shape, np.inf)
    # What lies inside another structure comes first. One part at a time: the walls of the cord
    # and of the canal fall on one another in places, and a ray can miss one of two such walls.
    unproven = [n for kind in UNMEASURED for n in stage.of_kind(kind)]
    for part in ("cord", "canal", "disc", "bone"):
        names = [n for n in stage.shown if stage.part[n] == part and n not in unproven]
        if not names:
            continue
        got = stage.close_up(section(stage, names, depth, grey))
        got["cover"] = np.where(ids > 0, np.where(got["cut"], 0, got["cover"]), got["cover"])
        got["depth"] = got["depth"] + 1e-5 * len(parts)
        parts.append(looks.Layer(got["colour"], got["cover"], got["depth"]))
        nearer = (got["ids"] > 0) & (got["depth"] < nearest)
        ids[nearer], nearest[nearer] = got["ids"][nearer], got["depth"][nearer]
    if unproven:  # no image on its cut: that would lend it what it does not have
        got, _ = stage.cut_open(unproven, depth, stage.unmeasured)
        stage.close_up(got)
        parts.append(looks.Layer(got["colour"], got["cover"], got["depth"]))
        nearer = (got["ids"] > 0) & (got["depth"] < nearest)
        ids[nearer] = got["ids"][nearer]
    picture = looks.join(parts, ground)
    facts["names"] = stage.names_beside(ids, stage.shown)
    facts["key"] = stage.key(stage.shown, ids)
    facts["cut_mm_from_middle"] = round(1000 * depth, 1)
    return picture, facts


def section(stage, names, depth, grey):
    """Structures of one part, cut: their own material behind the plane, the image on it."""
    got, on_cut = stage.cut_open(names, depth)
    own = stage.colours[got["ids"]].astype(np.float32)
    pure = own / np.maximum(own.max(axis=-1, keepdims=True), 1e-6)
    if grey is not None:
        # Fluid is the brightest thing in many scans: its tint is weak, so that the grey stays.
        tint = 0.2 if stage.part[names[0]] == "canal" else 0.55
        got["colour"][on_cut] = (0.9 * grey * (1 - tint + tint * pure) + 0.05 * pure)[on_cut]
    else:
        flat = marks.shift_lightness(marks.scale_chroma(own, 0.7), -0.06)
        got["colour"][on_cut] = looks.neutral(flat)[on_cut]
    if stage.part[names[0]] == "canal":  # its wall behind the plane is seen through
        facing = got["soft"] @ np.asarray(stage.toward, dtype=np.float32)
        wall = looks.shell_cover(facing, stage.finishes["membrane"]) * got["cover"]
        got["cover"] = np.where(on_cut, got["cover"], wall)
    width = 1.6 * kit.SCALE * stage.px
    line = marks.outline(np.where(on_cut, got["ids"], 0), width) & on_cut
    got["colour"][line] = (0.9 * pure)[line]
    got["cut"] = on_cut
    return got


def through(stage, view):
    """Brightness by how much of a structure lies behind each other, as light through glass."""
    clear = [n for n in stage.shown if stage.role[n] != "context"] or stage.shown
    facts = stage.stand(view, clear)
    ids = stage.draw(clear, overlay=False)["ids"]
    groups = {}
    for name in stage.shown:
        if stage.of_kind("shell", [name]) or stage.of_kind("solid", [name]):
            groups.setdefault(stage.part[name], []).append(name)
    # Parts that lie against each other are not drawn together: see Stage.way_through.
    together = [("bone",), ("canal", "vessel"), ("cord", "muscle"), ("disc", "organ")]
    together = [[p for p in some if p in groups] for some in together]
    together = [some for some in together if some]
    metres = stage.way_through([[groups[p] for p in some] for some in together])
    picture = stage.ground()
    for n, part in enumerate(p for some in together for p in some):
        look = stage.preset["film"][part]
        colour = stage.colours[[stage.names.index(m) + 1 for m in groups[part]]].mean(axis=0)
        light = 1 - np.exp(-metres[..., n] * 1000 / look["half_mm"] * np.log(2))
        light = light ** look["bend"] * look["most"] * (stage.room() if stage.near else 1.0)
        light = light[..., None].astype(np.float32)
        picture = picture + (1 - np.clip(picture, 0, 1)) * light * colour.astype(np.float32)
    unproven = [n for kind in UNMEASURED for n in stage.of_kind(kind)]
    if unproven:
        got = stage.close_up(stage.unmeasured(unproven))
        picture = looks.join([looks.Layer(got["colour"], got["cover"], got["depth"])], picture)
    facts["names"] = stage.names_beside(ids, clear)
    facts["key"] = stage.key(clear, ids)
    return picture, facts


def layers(stage, view):
    """The model several times side by side, each time without the outermost parts."""
    steps = [[n for n in stage.shown if stage.part[n] in parts] for parts in stage.preset["steps"]]
    steps = [names for n, names in enumerate(steps) if names and names not in steps[:n]]
    facts = stage.stand(view, stage.shown, columns=len(steps))
    picture = stage.ground()
    ids = np.zeros(stage.shape, np.int32)
    for n, names in enumerate(steps):
        aside = (n - (len(steps) - 1) / 2) * stage.pitch
        stage.step_aside(aside)
        parts, here = in_layers(stage, names)
        picture = glow(stage, looks.join(parts, picture), here)
        stage.step_back()
        drawn = [stage.names.index(name) + 1 for name in names]
        ids[np.isin(ids, drawn)] = 0  # each part where it is seen last
        ids = np.where(np.isin(here, drawn), here, ids)
    facts["steps"] = steps
    facts["names"] = stage.names_beside(ids, stage.shown)
    facts["key"] = stage.key(stage.shown, ids)
    return picture, facts


main()
