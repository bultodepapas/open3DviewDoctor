# SPDX-License-Identifier: GPL-3.0-or-later
"""Chosen structures at full strength, the rest as a faint "ghost" around them.

Run by Blender as a subprocess:
    blender -b --offline-mode --factory-startup --python-exit-code 1 -P context.py -- job.json

The two groups are rendered separately and joined. The ghost is one layer deep: only the
context surface nearest to the viewer is drawn, at the opacity of the design tokens, however
many structures lie behind each other. Stacked translucent organs would add up to fog.
Over a chosen structure the ghost is only its edge line: a tint would change that structure's
colour, and colour says which body system it belongs to.
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import marks
from kit import scene as kit


def main():
    job = kit.read_job("context")
    Path(job["out_dir"]).mkdir(parents=True, exist_ok=True)
    studio = kit.Studio(job)
    focus = sorted(job["focus"])
    context = [n for n in studio.shown if n not in set(focus)]
    studio.need_grid_for(focus)

    points = studio.points(studio.shown)
    low, high = points.min(axis=0), points.max(axis=0)
    size = high - low
    pictures = []
    for view in job["views"]:
        toward, up = kit.VIEWS[view]
        right = up.cross(toward)
        wide, tall, deep = (float(size @ np.abs(np.array(axis))) for axis in (right, up, toward))
        studio.frame((low + high) / 2, wide, tall, deep)
        facts = studio.look(toward, up)
        studio.legend(focus, marked=True)
        solid = studio.draw(focus, overlay=True)
        picture, cut = studio.mark(studio.picture(solid), solid, focus)
        if context:
            picture = add_ghost(studio, picture, solid, studio.draw(context, overlay=False))
        name = f"{view}.png"
        studio.save(picture, name)
        pictures.append({"file": name, "view": view, **facts, "cut_face_pixels": cut})
    roles = {n: "focus" if n in set(focus) else "context" for n in studio.shown}
    # The ghost carries no marks of its own, so the record says whose state is not drawn.
    unmarked = [
        n
        for n in context
        if studio.facts[n]["state"] != "consistent" or studio.facts[n].get("partial")
    ]
    studio.finish(pictures, roles, {"context_marks_not_drawn": unmarked})


def add_ghost(studio, picture, solid, ghost):
    """Lay the nearest context surface around the chosen structures, and its edges over them."""
    ids, beside = ghost["ids"], solid["ids"] == 0
    in_front = (ids > 0) & (beside | (ghost["depth"] < solid["depth"]))
    opacity = studio.tokens["scene"]["context_opacity"]
    # Letters, scale bar and text have no number either, but they lie outside the model.
    alpha = np.where(in_front & beside, opacity, 0.0)[..., None]
    lit = marks.to_srgb(ghost["colour"][..., :3])
    picture = picture * (1 - alpha) + lit * alpha
    # The edge line is stronger than the surface, to keep a readable shape, and stronger again
    # over a chosen structure, where it is all that shows that something lies in front.
    width = studio.tokens["scene"]["edge"]["width_px"] * kit.SCALE * studio.px
    edge = marks.outline(ids, width) & (beside | in_front)
    line = np.where(edge, np.where(beside, 2 * opacity, 4 * opacity), 0.0)[..., None]
    return picture * (1 - line) + studio.line * line


main()
