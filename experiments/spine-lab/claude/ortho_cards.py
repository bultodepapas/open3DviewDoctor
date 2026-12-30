"""Private export of the measured planes for the Blender scene. Lab outputs only.

Every plane keeps its own pixels and its own place. The display window is set
per stack from its own percentiles, so brightness is not comparable across stacks.
"""

import argparse
import json
import os
from pathlib import Path

import numpy as np
import ortho_local as ol


def main():
    p = argparse.ArgumentParser()
    p.add_argument("table")
    p.add_argument("volumes")
    p.add_argument("crop")
    p.add_argument("build")
    args = p.parse_args()
    os.umask(0o077)
    stacks = ol.load(args.table, args.volumes)
    crop = json.loads(Path(args.crop).read_text())
    low, high = ol.crop_bounds(stacks["source"], crop["crop_affine"], crop["crop_shape"])
    out = {}
    for key, stack in stacks.items():
        data, affine = stack.data, stack.affine.copy()
        if key == "source":
            data = data[low[0] : high[0], low[1] : high[1]]
            affine[:3, 3] += affine[:3, :2] @ low
        dark, bright = np.percentile(data, [0.25, 99.8])
        out[f"{key}_image"] = np.clip((data - dark) / (bright - dark) * 255, 0, 255).astype(
            np.uint8
        )
        out[f"{key}_affine"] = affine
        out[f"{key}_thickness"] = stack.thickness
    np.savez_compressed(Path(args.build) / "cards.npz", **out)
    print({k: v.shape for k, v in out.items() if k.endswith("image")})


if __name__ == "__main__":
    main()
