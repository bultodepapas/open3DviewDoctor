"""Repackage the frozen synthetic Neural 21 example with held-out pixel views."""

import argparse
from pathlib import Path

import numpy as np
import projection_review as review
from projection24 import Plane

DEMO = Path(__file__).with_name("support-results") / "explorer.html"


def samples(row, line):
    # Neural 21's simulated image axes are y,z with neighbouring sections along x.
    axes = np.eye(3)[[1, 2, 0]]
    for pair in row["pairs"]:
        planes = []
        indices = []
        for hit in pair:
            planes.append(
                Plane(review.pixels(hit), np.array(hit["uv"]), np.array(hit["pitch"]), axes, 0.01)
            )
            x = hit["xyz"][0]
            ids = np.flatnonzero((line[:-1, 0] <= x) != (line[1:, 0] <= x))
            if len(ids) != 1:
                raise ValueError("Ambiguous synthetic crossing")
            indices.append(int(ids[0]))
        yield planes, review.tangent(line, indices)


def page():
    data = review.profile_review.unpack(DEMO.read_text())
    if data["synthetic"] is not True or set(data["paths"]) != {"signal", "merged", "blurred_pair"}:
        raise ValueError("Synthetic demo required")
    for key, row in data["paths"].items():
        line = review.line_of(data["parts"][key])
        review.decorate(row, samples(row, line))
    return review.nerve_view.render(review.profile_review.patterns(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    with parser.parse_args().destination.open("x") as f:
        f.write(page())
