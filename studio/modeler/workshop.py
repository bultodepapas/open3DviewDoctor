# SPDX-License-Identifier: GPL-3.0-or-later
"""What a modelling script may use: load a part, change it, save it.

    import workshop
    piece = workshop.load("s3")                       # points, triangles, mask, outline, affine …
    points, triangles = workshop.run(piece, "rebuild", reach=1.0)
    workshop.save("s3", points, triangles)            # role="surface" unless said otherwise

Everything is in patient LPS millimetres. ``workshop.case`` says which slices are given: "full", or
"hold0"/"hold1", where every second slice was taken away so that the result can be compared with
the slices the script did not see. A script that always starts from ``load`` works in every case.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import infer, meshes, operations, reference
from .operations import Piece, Refused

BOX = Path("/work")
case = "full"
_made = {}
_KINDS = ("surface", "estimate", "bridge", "ghost", "completion", "inferred")
#: What makes a surface from the outlines alone.
STARTS = ("rebuild", "fit_reference", "tube", "bridge", "ghost", "complete")
_LOWEST = {"surface": 0, "estimate": 1, "bridge": 1, "ghost": 2, "completion": 2, "inferred": 2}


def structures():
    """The ids that can be loaded, with what the host says about each."""
    return json.loads((BOX / "in" / "scene.json").read_text("utf-8"))["structures"]


def load(name, part="main"):
    """A part as it is now; the measured surface when nothing was changed yet."""
    with np.load(BOX / "in" / f"{name}.npz", allow_pickle=False) as d:
        data = {k: d[k] for k in d.files}
    now = BOX / "now" / f"{name}.{part}.npz"
    guide = BOX / "in" / f"{name}.reference.npz"
    points, triangles = data["points"], data["triangles"].astype(np.int64)
    if case == "full" and now.is_file():
        with np.load(now, allow_pickle=False) as d:
            points, triangles = d["points"], d["triangles"].astype(np.int64)
    piece = Piece(
        points=points,
        triangles=triangles,
        measured_points=data["points"],
        measured_triangles=data["triangles"].astype(np.int64),
        mask=data["mask"].astype(bool),
        outline=data["outline"].astype(np.float64),
        affine=data["affine"],
        pixel_mm=float(data["pixel_mm"]),
        scan_ends=tuple(int(v) for v in data["scan_ends"]),
        edge_shift=data["edge_shift"].astype(np.float64) if "edge_shift" in data else None,
        shape=reference.read(guide) if guide.is_file() else None,
        room=_room(data),
        neighbours={w: found for w in ("above", "below") if (found := _next(name, w))},
        paired=bool(data["paired"]) if "paired" in data else False,
    )
    return piece if case == "full" else _held_out(piece, int(case[-1]))


def _room(data):
    if "room_free" not in data:
        return None
    return infer.Room(data["room_free"].astype(np.float64), data["room_affine"], data["room_ends"])


def asked(name):
    """The part that a question is about."""
    return _next(name, "asked")


def _next(name, where):
    path = BOX / "in" / f"{name}.{where}.npz"
    if not path.is_file():
        return None
    with np.load(path, allow_pickle=False) as d:
        return d["points"], d["triangles"].astype(np.int64)


def _held_out(piece, phase):
    """The same structure as if only every second slice had been taken."""
    affine = piece.affine.copy()
    affine[:3, 3] = piece.to_mm(np.array([0.0, 0.0, phase]))
    affine[:3, 2] *= 2
    first, last = piece.scan_ends
    nothing = np.zeros((0, 3))
    return Piece(
        points=nothing,
        triangles=nothing.astype(np.int64),
        measured_points=nothing,
        measured_triangles=nothing.astype(np.int64),
        mask=piece.mask[:, :, phase::2],
        outline=piece.outline[:, :, phase::2],
        affine=affine,
        pixel_mm=piece.pixel_mm,
        scan_ends=(int(np.ceil((first - phase) / 2)), int(np.floor((last - phase) / 2))),
        edge_shift=None if piece.edge_shift is None else piece.edge_shift[:, :, phase::2],
        shape=piece.shape,
    )


def run(piece, name, **parameters):
    """One library operation. Returns points and triangles, and leaves ``piece`` as it was."""
    parameters = operations.check_parameters(name, parameters)
    piece.facts = None
    if not len(piece.triangles) and name not in STARTS:
        raise Refused(f"{name} needs a surface; start with rebuild")
    if name in operations.NUMPY_OPERATIONS:
        points, triangles = operations.NUMPY_OPERATIONS[name](piece, **parameters)
    else:
        try:
            from . import blender
        except ImportError:
            raise Refused(f"{name} needs Blender, which is not here") from None
        points, triangles = blender.BLENDER_OPERATIONS[name](piece, **parameters)
    return meshes.compact(points, triangles)


def trim(piece, points, triangles, reach_mm=14.0):
    """A closed body of your own, cut to where an inferred part may lie: out of the measured surface
    but for the joint, out of every other structure, within the images and ``reach_mm``. The largest
    piece that is left. For what stands out, such as a process. A filling for a hole lies too close to
    the surface around it, and nothing is left of it: see ``close_notches``."""
    if piece.room is None:
        raise Refused("this step was not told where other structures are")
    try:
        _, points, triangles = infer.one_of(
            infer.missing(piece, np.asarray(points, float), np.asarray(triangles), reach_mm=reach_mm), 1
        )
    except ValueError:
        raise Refused(
            "nothing of note is left of it: trim keeps what stands 1.5 mm or more out of the measured "
            "surface and is thicker than 2 mm. To fill a hole or a notch use 'close_notches'"
        ) from None
    return points, triangles


def save(name, points, triangles, part="main", role="surface"):
    """Hand in a part. The host's checks decide what it counts as."""
    points = np.asarray(points, dtype=np.float64)
    triangles = np.asarray(triangles, dtype=np.int64)
    if role not in _KINDS:
        raise Refused(f"role is one of {', '.join(_KINDS)}")
    if points.ndim != 2 or points.shape[1] != 3 or triangles.ndim != 2 or triangles.shape[1] != 3:
        raise Refused("points and triangles must have three columns")
    if not len(triangles) or not np.isfinite(points).all():
        raise Refused("the surface is empty or has a point that is not a number")
    suffix = "" if case == "full" else f".{case}"
    file = f"{name}.{part}{suffix}.npz"
    np.savez(BOX / "out" / file, points=points, triangles=triangles.astype(np.int32))
    _made[file] = {"structure": name, "part": part, "role": role, "case": case, "file": file}


def lowest(*roles):
    return max(roles, key=_LOWEST.__getitem__)


def finish(extra=None):
    text = json.dumps({"made": list(_made.values()), **(extra or {})}, indent=1)
    (BOX / "out" / "result.json").write_text(text + "\n", encoding="utf-8")
