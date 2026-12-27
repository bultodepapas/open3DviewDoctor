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
        picture, facts = draw(stage, view)
        name = f"{view}.png"
        stage.save(stage.write_over(picture), name)
        pictures.append({"file": name, "view": view, **facts})
    stage.finish(
        pictures,
        stage.role,
        {"look": job["look"], "theme": stage.theme, "marks": job["marks"], "left_out": sorted(left_out)},
    )


def in_layers(stage, names):
    """Every structure in its own material, as layers from ``looks``; and who is where."""
    out, ids = [], np.zeros(stage.shape, np.int32)
    depth = np.full(stage.shape, np.inf)

    def add(got, faint=False):
        cover = got["cover"]
        if faint:
            # The faint shell is there for the place of things. Over what is shown it is a trace.
            cover = np.where((ids > 0) & (got["depth"] < depth), 0.12 * cover, cover) * stage.room()
        out.append(looks.Layer(got["colour"], cover, got["depth"]))

    def remember(got):
        nearer = (got["ids"] > 0) & (got["depth"] < depth)
        ids[nearer], depth[nearer] = got["ids"][nearer], got["depth"][nearer]

    clear = [n for n in names if stage.role[n] != "context"]
    chosen = [n for n in clear if stage.role[n] == "focus" and stage.of_kind("solid", [n])]
    rest = [n for n in stage.of_kind("solid", clear) if n not in chosen]
    if chosen:
        got = stage.solid(chosen)
        add(got)
        remember(got)
    if rest:
        got = stage.solid(rest)
        if chosen:
            got["cover"] = opened(stage, got, ids, depth)
        add(got)
        remember(got)
    shells = stage.of_kind("shell", clear)
    for coat in sorted({stage.coat[n] for n in shells}):
        got = stage.shell([n for n in shells if stage.coat[n] == coat])
        add(got)
        remember(got)
    # Never left out because a look is about something else: a gap would not say why it is there.
    unproven = [n for kind in UNMEASURED for n in stage.of_kind(kind, names)]
    if unproven:
        got = stage.unmeasured(unproven)
        add(got)
        remember(got)
    faint = [n for n in names if stage.role[n] == "context"]
    for coat in sorted({stage.coat[n] for n in faint}):
        some = [n for n in faint if stage.coat[n] == coat]
        for kind, draw in (("shell", stage.shell), ("solid", stage.solid)):
            if stage.of_kind(kind, some):
                add(draw(stage.of_kind(kind, some)), faint=True)
    return out, ids


def opened(stage, got, ids, depth):
    """What stands in front of a chosen structure opens there, with a soft edge."""
    chosen = (ids > 0).astype(np.float32)[..., None]
    wide = 9 * kit.SCALE * stage.px
    window = np.clip(looks.blur(chosen, wide) * 1.9, 0, 1)
    far = np.where(np.isfinite(depth), depth, 0)[..., None] * chosen
    near = looks.blur(chosen, 3 * wide)
    behind = np.where(near > 1e-3, looks.blur(far, 3 * wide) / np.maximum(near, 1e-3), 0)[..., 0]
    in_front = got["depth"] < np.where(chosen[..., 0] > 0, depth, behind)
    return got["cover"] * np.where(in_front, 1 - 0.86 * window[..., 0], 1.0)


def glow(stage, picture, ids):
    """Structures that give light: the ones whose finish has a halo."""
    for name in stage.shown:
        number, finish = stage.names.index(name) + 1, stage.finishes[stage.coat[name]]
        if finish.get("halo") and (ids == number).any() and stage.of_kind("solid", [name]):
            mask = (ids == number).astype(np.float32)
            picture = stage.halo(picture, mask, stage.colours[number], finish["halo"])
    return picture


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
    heights = {n: float(stage.lock.file[n].points[:, 2].mean()) for n in names}
    for name, by in looks.apart(heights, stage.preset["gap_mm"] / 1000).items():
        stage.lock.move(name, (0.0, 0.0, by))


apart = whole


def cut(stage, view):
    """Half of the model, with the scan's own image on the cut."""
    middle = [n for n in stage.shown if stage.part[n] in ("cord", "canal")] or stage.shown
    facts = stage.stand(view, stage.shown)
    at = np.concatenate([stage.lock.file[n].points for n in middle]) - np.array(stage.centre)
    depth = float(np.median(at @ np.array(stage.toward)))
    ground, path = stage.ground(), stage.job["image"]
    grey = None
    if path:
        image = geometry.read_image(path)
        grey, covered = image.grey(stage.plane_places(depth))
        grey = marks.to_linear(grey).astype(np.float32)[..., None]
        # Around the model the image goes on, dimmed: this is where the model comes from.
        far = np.where(covered, 0.55, 0.0)[..., None]
        ground = ground * (1 - far) + grey * 0.6 * far
    parts, ids, nearest = [], np.zeros(stage.shape, np.int32), np.full(stage.shape, np.inf)
    # What lies inside another structure comes first. One part at a time: the walls of the cord
    # and of the canal fall on one another in places, and a ray can miss one of two such walls.
    unproven = [n for kind in UNMEASURED for n in stage.of_kind(kind)]
    for part in ("cord", "canal", "disc", "bone"):
        names = [n for n in stage.shown if stage.part[n] == part and n not in unproven]
        if not names:
            continue
        got = section(stage, names, depth, grey)
        got["cover"] = np.where(ids > 0, np.where(got["cut"], 0, got["cover"]), got["cover"])
        got["depth"] = got["depth"] + 1e-5 * len(parts)
        parts.append(looks.Layer(got["colour"], got["cover"], got["depth"]))
        nearer = (got["ids"] > 0) & (got["depth"] < nearest)
        ids[nearer], nearest[nearer] = got["ids"][nearer], got["depth"][nearer]
    if unproven:  # no image on its cut: that would lend it what it does not have
        got, _ = stage.cut_open(unproven, depth, stage.unmeasured)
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
        light = (light ** look["bend"] * look["most"])[..., None].astype(np.float32)
        picture = picture + (1 - np.clip(picture, 0, 1)) * light * colour.astype(np.float32)
    unproven = [n for kind in UNMEASURED for n in stage.of_kind(kind)]
    if unproven:
        got = stage.unmeasured(unproven)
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
        ids = np.where(here > 0, here, ids)
    facts["steps"] = steps
    facts["key"] = stage.key(stage.shown, ids)
    return picture, facts


main()
