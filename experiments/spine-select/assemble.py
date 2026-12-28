"""The surfaces that a judge would give each person, their numbers, and pictures at the worst places.

    python assemble.py <folder of starts.py> <folder of run_subjects.py> <out> --cases 52 --start spine \
        --judge J6b [--classes discs] [--pictures 4]

Per person: ``<case>-<start>.npz`` (one surface per structure), a row in ``summary.json`` and PNGs of the thick
sagittal slice nearest to the place where the reference or the selection is farthest from the truth. White:
truth; cyan: reference; orange: selection.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import _paths  # noqa: F401
import matplotlib
import numpy as np
from makers import TRAPS
from measures import REFERENCE
from report import gains, judged
from rules import JUDGES, Person
from run_subjects import surfaces_of
from subject import group, read_image, read_labels
from truths import goals, overlaps

from trasluz.simulate.section import contours, plane_of

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HALF_MM = 28.0


def picture(path: Path, image, at, surfaces, title: str) -> None:
    """One slice, cut out around ``at`` (LPS mm); the left half of the figure has no lines on it."""
    index = image.patient_to_index(np.array(at))
    k = int(np.clip(np.rint(index[2]), 0, image.shape[2] - 1))
    plane, pitch = plane_of(image, 2, k), np.array(image.spacing[:2])
    lo = np.maximum(np.floor(index[:2] - HALF_MM / pitch), 0).astype(int)
    hi = np.minimum(np.ceil(index[:2] + HALF_MM / pitch) + 1, image.shape[:2]).astype(int)
    part = plane.image[lo[0] : hi[0], lo[1] : hi[1]]
    # Head up, whatever way the pixel axes run.
    up = image.direction[2, 0] > 0
    fig, axes = plt.subplots(1, 2, figsize=(12, 6.4), dpi=130)
    for n, ax in enumerate(axes):
        ax.imshow(part, cmap="gray", vmin=np.percentile(part, 1), vmax=np.percentile(part, 99.5),
                  extent=(lo[1] - 0.5, hi[1] - 0.5, hi[0] - 0.5, lo[0] - 0.5), aspect=pitch[0] / pitch[1])  # fmt: skip
        if n:
            for mesh, colour, width in surfaces:
                for ring in contours(mesh, plane, 1.7e-6):
                    ax.plot(ring[:, 1], ring[:, 0], color=colour, lw=width)
            ax.plot(index[1], index[0], "+", color="red", ms=12)
        ax.set_xlim(lo[1] - 0.5, hi[1] - 0.5)
        ax.set_ylim(*((lo[0] - 0.5, hi[0] - 0.5) if up else (hi[0] - 0.5, lo[0] - 0.5)))
        ax.set_axis_off()
    fig.suptitle(title, fontsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("runs", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--start", default="spine")
    p.add_argument("--judge", required=True, help="J0 to J8, or the name of a candidate")
    p.add_argument("--classes", nargs="+", default=["vertebrae", "discs", "canal"])
    p.add_argument("--pictures", type=int, default=3)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    summary = []
    for case in a.cases:
        person = Person(json.loads((a.runs / f"{case}-{a.start}.json").read_text()))
        views = surfaces_of(a.runs / f"{case}-{a.start}.npz")
        chosen = {}
        for key, row in person.structures.items():
            name = JUDGES[a.judge](person, key)[0] if a.judge in JUDGES else a.judge
            allowed = row["group"] in a.classes and name in row["tags"] and name not in TRAPS
            chosen[key] = name if allowed else REFERENCE
        made = {k: views[t][k] for k, t in chosen.items()}
        np.savez_compressed(
            a.out / f"{case}-{a.start}.npz",
            **{f"{k}|p": m.points.astype("f4") for k, m in made.items()},
            **{f"{k}|t": m.triangles.astype("i4") for k, m in made.items()},
        )
        row = {"case": case, "start": a.start, "chosen": chosen, "classes": {}}
        for klass in ("vertebrae", "discs", "canal"):
            keys = judged(person, klass)
            if not keys:
                continue
            tags = person.structures
            row["classes"][klass] = {
                name: {
                    what: float(np.mean([tags[k]["tags"][taken[k]]["truth"][what] for k in keys]))
                    for what in ("mean", "p95", "max", "covered")
                }
                for name, taken in (("reference", dict.fromkeys(keys, REFERENCE)), ("selected", chosen))
            } | {"changed": sum(chosen[k] != REFERENCE for k in keys), "structures": len(keys),
                 "gain": float(np.mean([gains(person, k)[chosen[k]] for k in keys]))}  # fmt: skip
        for name, some in (("reference", views[REFERENCE]), ("selected", made)):
            found = [overlaps(k, m, some) for k, m in some.items()]
            row[f"overlap {name}"] = {
                "corners": sum(f["corners"] for f in found), "deepest_mm": max(f["deepest_mm"] for f in found)
            }  # fmt: skip
        summary.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "chosen"}), flush=True)

        image = read_image(a.root / case / "sag/image.nii.gz")
        drawn, names = read_labels(a.root / case / "sag" / a.start)
        truth = goals(a.root, case, image, drawn, {k: v for v, k in names.items() if k in made})
        worst = sorted(
            (k for k in made if k in truth),
            key=lambda k: -person.structures[k]["tags"][chosen[k]]["truth"]["max"],
        )
        first = [next((k for k in worst if group(k) == g), None) for g in ("vertebrae", "discs", "canal")]
        order = [k for k in first if k] + [k for k in worst if k not in first]
        for key in order[: a.pictures]:
            facts = person.structures[key]["tags"]
            is_ref = chosen[key] == REFERENCE
            lines = [(truth[key], "white", 1.4), (views[REFERENCE][key], "cyan", 1.2)]
            lines += [] if is_ref else [(made[key], "orange", 1.2)]
            old, new = facts[REFERENCE]["truth"], facts[chosen[key]]["truth"]
            title = f"SPIDER {case}, {key}, start {a.start}. reference {old['mean']:.2f} mm (largest {old['max']:.1f})"
            title += ", kept" if is_ref else f"; {chosen[key]} {new['mean']:.2f} mm (largest {new['max']:.1f})"
            picture(a.out / f"{case}-{a.start}-{key}.png", image, new["at"], lines, title)
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
