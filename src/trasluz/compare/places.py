"""Where two versions of one structure are farthest apart, so that a person can look there.

Exact distances from the samples of either surface to the other one, as ``compare_runs`` measures
them, and in both directions: what only one version has shows in one direction only. The distance is
between two versions of the model. It says nothing about which of them is nearer to the body.

    python -m trasluz.compare.places A.glb B.glb KEY SIDE_MM [--runs OUT_A OUT_B]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface, surface_samples

#: Two places are at least this far from each other, in mm.
APART_MM = 5.0
MOST = 12
#: A smaller distance is no place to look at: the files hold coordinates as 32-bit numbers.
LEAST_MM = 0.01
#: Exit code for two runs that were not made from the same images.
NOT_COMPARABLE = 3


@dataclass(frozen=True)
class Place:
    point: tuple[float, float, float]
    """LPS mm, on the surface that ``on`` names."""
    mm: float
    on: str
    """'a' or 'b': the version whose surface this point is on."""


def farthest(
    a: TriangleMesh, b: TriangleMesh, side_mm: float, *, apart_mm: float = APART_MM, most: int = MOST
) -> list[Place]:
    """The places where the distance is larger than anywhere else within ``apart_mm``, the largest
    first. So the flank of one bump is not a second place. ``side_mm``: as for ``one_way``."""
    samples = [surface_samples(m, side_mm)[0] for m in (a, b)]
    mm = np.concatenate([distance_to_surface(samples[0], b), distance_to_surface(samples[1], a)])
    points, first = np.concatenate(samples), len(samples[0])
    tree = cKDTree(points)
    open_ = mm > LEAST_MM
    found: list[Place] = []
    for n in np.argsort(-mm, kind="stable"):
        if len(found) == most or mm[n] <= LEAST_MM:
            break
        if not open_[n]:
            continue
        near = np.asarray(tree.query_ball_point(points[n], apart_mm))
        if mm[near].max() <= mm[n]:
            found.append(Place(tuple(points[n].tolist()), float(mm[n]), "a" if n < first else "b"))
        open_[near[mm[near] <= mm[n]]] = False
    return found


def places_in(a: Path, b: Path, key: str, side_mm: float) -> dict[str, Any]:
    """The same for one structure of two GLB files, as plain data."""
    from trasluz.core.coords import gltf_m_to_lps_mm
    from trasluz.export import read_glb

    nodes = [read_glb(path)[0].get(key) for path in (a, b)]
    said: dict[str, Any] = {"key": key, "apart_mm": APART_MM, "only_in": None, "places": []}
    if None in nodes:
        there = [side for side, node in zip("ab", nodes, strict=True) if node is not None]
        return said | {"only_in": there[0] if there else "neither"}
    meshes = [TriangleMesh(gltf_m_to_lps_mm(n.points), n.triangles) for n in nodes]
    found = farthest(*meshes, side_mm)
    return said | {"places": [{"point": p.point, "mm": p.mm, "on": p.on} for p in found]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trasluz.compare.places")
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    parser.add_argument("key")
    parser.add_argument("side_mm", type=float)
    parser.add_argument("--runs", type=Path, nargs=2, help="Refuse unless made from the same images.")
    args = parser.parse_args(argv)
    if args.runs:
        from .compare import NotComparable, images_differ

        try:
            if images_differ(*args.runs):
                return NOT_COMPARABLE
        except NotComparable:
            return NOT_COMPARABLE
    print(json.dumps(places_in(args.a, args.b, args.key, args.side_mm)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
