# SPDX-License-Identifier: GPL-3.0-or-later
"""How the structures of a model come together in one picture. Shared by the templates of looks."""

from __future__ import annotations

import numpy as np

from . import looks
from . import scene as kit
from .stage import UNMEASURED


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

    def add_and_remember(got):
        stage.close_up(got)
        add(got)
        nearer = (got["ids"] > 0) & (got["depth"] < depth)
        ids[nearer], depth[nearer] = got["ids"][nearer], got["depth"][nearer]

    clear = [n for n in names if stage.role[n] != "context"]
    unproven = [n for kind in UNMEASURED for n in stage.of_kind(kind, names)]
    chosen = [n for n in names if stage.role[n] == "focus"]
    for some, draw in ((stage.of_kind("solid", chosen), stage.solid),
                       ([n for n in unproven if n in chosen], stage.unmeasured)):  # fmt: skip
        if chosen and some:
            add_and_remember(draw(some))
    rest = [n for n in stage.of_kind("solid", clear) if n not in chosen]
    if rest:
        got = stage.solid(rest)
        if chosen:
            got["cover"] = opened(stage, got, ids, depth)
        add_and_remember(got)
    shells = stage.of_kind("shell", clear)
    for coat in sorted({stage.coat[n] for n in shells}):
        add_and_remember(stage.shell([n for n in shells if stage.coat[n] == coat]))
    # Never left out because a look is about something else: a gap would not say why it is there.
    unproven = [n for n in unproven if n not in chosen]
    if unproven:
        add_and_remember(stage.unmeasured(unproven))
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
        lit = stage.role[name] == "focus" or stage.of_kind("solid", [name])
        if finish.get("halo") and (ids == number).any() and lit:
            mask = (ids == number).astype(np.float32)
            picture = stage.halo(picture, mask, stage.colours[number], finish["halo"])
    return picture
