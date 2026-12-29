"""Prepare paired synthetic reference cards for the reviewed scene exporter."""

import argparse
import json
from pathlib import Path

import numpy as np
from preview19 import ARMS, PLANES, SCENARIOS, challenge, checked_panel, focus


def cards(case, signal, centre):
    """Two acquired primary sections bracketing the demonstration and one secondary."""
    x, y = centre["x"], centre["y"]
    left = (x - PLANES.start) // PLANES.step
    col = (y - PLANES.start) // PLANES.step
    if PLANES.start + col * PLANES.step != y or (x - PLANES.start) % PLANES.step == 0:
        raise ValueError("Expected one secondary section between primary sections")
    for index in (left, left + 1, None):
        if index is not None:
            pixels = case.image[index].T
            u = PLANES.start + index * PLANES.step
            origin, right = np.array([u, -0.5, -0.5]), np.array([0, 1, 0])
        else:
            pixels = signal[:, col].T
            origin, right = np.array([-0.5, y, -0.5]), np.array([1, 0, 0])
        h, w = pixels.shape
        up = np.array([0, 0, h])
        corners = np.array([origin, origin + w * right, origin + w * right + up, origin + up])
        yield np.clip(pixels / 180, 0, 1), (corners / 1000).tolist()


def prepare(folder):
    demo = json.loads((folder / "manifest.json").read_text())["demo"]
    if not demo or tuple(demo["arms"]) != ARMS or tuple(demo["scenarios"]) != SCENARIOS:
        raise ValueError("Unexpected set of scenes")
    rows = json.loads((folder / "results.json").read_text())
    case, _, region = challenge(demo["seed"], "patch")
    centre = focus(case, region)
    jobs = []
    for scenario in SCENARIOS:
        case, signal, area = challenge(demo["seed"], scenario)
        slices = list(cards(case, signal, centre))
        for arm in ARMS:
            path = folder / scenario / arm
            if (path / "checked").exists() or (path / "scene.blend").exists():
                raise FileExistsError("Use fresh synthetic jobs")
            (row,) = (
                r
                for r in rows
                if r["scenario"] == scenario and r["arm"] == arm and r["seed"] == demo["seed"]
            )
            checked_panel(path.parent, row, case.truth, area)
            plan = json.loads((path / "plan.json").read_text())
            if plan["studio"]["slices"] != len(slices) or plan["projection"] or plan["slice_only"]:
                raise ValueError("Unexpected studio job")
            plan["cards"] = [corners for _, corners in slices]
            plan["notice"] = [f"{msg} V19 / {scenario} / {arm}" for msg in plan["notice"]]
            jobs.append((path, slices, plan))
    for path, slices, plan in jobs:
        for index, (pixels, _) in enumerate(slices):
            np.save(path / f"card{index}.npy", pixels, allow_pickle=False)
        (path / "plan.json").write_text(json.dumps(plan, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    prepare(parser.parse_args().folder)
