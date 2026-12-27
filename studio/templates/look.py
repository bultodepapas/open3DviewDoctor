# SPDX-License-Identifier: GPL-3.0-or-later
"""A picture in a named look: light, material and what is seen through (docs/design.md, "Looks").

Run by Blender as a subprocess:
    blender -b --offline-mode --factory-startup --python-exit-code 1 -P look.py -- job.json

The looks are presets in design/tokens.json. A job names one. No look moves a vertex, and every
look says in the picture what its surfaces rest on.
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import looks, marks
from kit import scene as kit
from kit.stage import Stage


def main():
    job = kit.read_job("look")
    Path(job["out_dir"]).mkdir(parents=True, exist_ok=True)
    stage = Stage(job)
    pictures = []
    for view in job["views"]:
        picture, facts = draw(stage, view)
        name = f"{view}.png"
        stage.save(picture, name)
        pictures.append({"file": name, "view": view, **facts})
    roles = {n: stage.role(n) for n in stage.shown}
    stage.finish(pictures, roles, {"look": job["look"], "theme": stage.theme, "marks": job["marks"]})


def draw(stage, view):
    toward, up = kit.view_of(view)
    main_ones = [n for n in stage.shown if stage.role(n) != "context"] or stage.shown
    points = stage.points(main_ones) @ np.array([up.cross(toward), up, toward]).T
    low, high = points.min(axis=0), points.max(axis=0)
    axes = np.array([up.cross(toward), up, toward])
    stage.frame((low + high) / 2 @ axes, *(high - low))
    facts = stage.aim(toward, up)

    layers, ids, depth = [], None, None
    solids = [n for n in stage.shown if stage.finish_of(n)["kind"] == "solid"]
    if solids:
        got = stage.solid(solids)
        layers.append(looks.Layer(got["colour"], got["cover"], got["depth"]))
        ids, depth = got["ids"], got["depth"]
    for finish in sorted({stage.finish[n] for n in stage.shown} - {stage.finish[n] for n in solids}):
        got = stage.shell([n for n in stage.shown if stage.finish[n] == finish])
        layers.append(looks.Layer(got["colour"], got["cover"], got["depth"]))
    shape = layers[0].cover.shape
    picture = looks.join(layers, looks.ground(shape, stage.paper, stage.corner))
    if stage.preset["names"]:
        facts["names"] = stage.names_beside(ids, main_ones)
    facts["key"] = stage.key(main_ones)
    colour, cover = stage.written()
    picture = marks.to_srgb(looks.neutral(picture)).astype(np.float32)
    picture = picture * (1 - cover[..., None]) + marks.to_srgb(colour) * cover[..., None]
    return picture, facts


main()
