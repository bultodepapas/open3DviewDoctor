"""Independent centre sections in mm, with an offline display window for every plane."""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4"), str(LAB / "v6")]

from cuts import intersect
from refine import registered
from trial import read, verified, verify_sidecar, write, write_sidecar
from viewer.pack import compressed

from trasluz.mesh import to_polydata
from trasluz.simulate.section import Plane, contours


def lines_mm(lines):
    return sum(float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum()) for line in lines)


def compare_paths(lines, control):
    """Check both the path length and the section vertices from independent cutters."""
    if not lines and not control:
        return 0.0, 0.0
    if not lines or not control:
        raise ValueError("Missing section in independent cutter")
    a, b = np.concatenate(lines), np.concatenate(control)
    gap = max(float(cKDTree(x).query(y)[0].max()) for x, y in ((a, b), (b, a)))
    return abs(lines_mm(lines) - lines_mm(control)), gap


def encode(paths):
    return [
        [key, np.round(line, 3).ravel().tolist()] for key, lines in paths.items() for line in lines
    ]


def extract(base, out, tag):
    if tag not in ("display", "v5", "v7", "legacy", "images"):
        raise ValueError("Unknown section input")
    rows = verified(out / "planes.json")
    info = {"planes": verify_sidecar(out / "planes.json")}
    data = []
    if tag == "images":
        stack_keys = list(dict.fromkeys(r["key"] for r in rows))
        images = {k: (img, mat) for k, img, mat in registered(base, stack_keys)}
        windows = {k: np.percentile(img.data, [0.1, 99.9]) for k, (img, _) in images.items()}
        for r in rows:
            key = r["key"]
            img, mat = images[key]
            idx = r["k"] - 1
            a = np.linalg.solve(mat, img.affine)
            a[:3, 3] += a[:3, 2] * idx
            if list(img.shape[:2]) != r["size"] or not np.allclose(
                a, r["matrix"], atol=1e-6, rtol=0
            ):
                raise ValueError("Unexpected image")
            low, high = windows[key]
            view = img.data[:, :, idx].astype(float)
            if high <= low:
                raise ValueError("Constant image")
            pixels = np.uint8(np.clip((view - low) / (high - low), 0, 1) * 255 + 0.5)
            data.append(
                {
                    **r,
                    "inverse": np.linalg.inv(a).tolist(),
                    "pixels": compressed(pixels.T.tobytes()),
                }
            )
        info["window"] = "Per-stack 0.1–99.9 percentiles, display only"
    else:
        path = out / (tag + ".npz")
        info["model"] = verify_sidecar(path)
        parts = read(path)
        poly = {k: to_polydata(m) for k, m in parts.items()}
        checks = []
        curves = {}
        for i, row in enumerate(rows, 1):
            a = np.array(row["matrix"])
            plane = Plane(np.empty(row["size"], dtype="u1"), a, row["thickness"])
            paths = defaultdict(list)
            for key, m in parts.items():
                control = list(intersect(poly[key], a))
                if tag == "v7":
                    paths[key] = contours(m, plane)
                    xyz = [plane.place(c) for c in paths[key]]
                    if xyz or control:
                        length, gap = compare_paths(xyz, control)
                        checks.append(
                            {
                                "index": i,
                                "part": key,
                                "length_error_mm": length,
                                "vertex_gap_mm": gap,
                            }
                        )
                    for j, curve in enumerate(xyz):
                        curves[f"{i}__{key}__{j}"] = curve.astype("<f4")
                else:
                    paths[key] = [plane.to_plane(line)[:, :2] for line in control]
            data.append(encode(paths))
        if tag == "v7":
            if not curves:
                raise ValueError("No sections")
            archive = out / "v7_cuts.npz"
            np.savez_compressed(archive, **curves)
            info["cuts"] = write_sidecar(archive)
            info["crosscheck"] = {
                "pairs": len(checks),
                "max_path_difference_mm": max(c["length_error_mm"] for c in checks),
                "max_vertex_gap_mm": max(c["vertex_gap_mm"] for c in checks),
            }
            write(out / "crosscheck.json", {"results": checks})
        info["polylines"] = sum(map(len, data))
    dest = out / (tag + ".pack")
    dest.write_text(compressed(json.dumps(data, separators=(",", ":")).encode()))
    info["packed"] = write_sidecar(dest)
    write(out / (tag + "_planes.json"), info)
    print(tag, info, flush=True)


if __name__ == "__main__":
    extract(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
