"""Perturb public disc geometries. Generate thick noisy frames from masks, independently of ray tracing."""

import sys
from pathlib import Path

import numpy as np
from fit import RECIPE, alternatives, deform, dump, gather, history, write_sidecar
from phantom import views
from retention import HELD_OUT, dice, load_mask, pieces, slices_last
from scipy import ndimage as nd
from surface import iso

from trasluz.mesh.surface import TriangleMesh
from trasluz.mesh.voxelise import revoxelise


def anatomical_order(vol):
    # Match dominant LPS axes before slicing. Reflections are retained in the affine.
    order = np.argmax(abs(vol.direction), axis=1).tolist()
    if len(set(order)) != 3:
        raise ValueError("Ambiguous phantom orientation")
    return type(vol)(vol.data.transpose(order), vol.affine[:, [*order, 3]])


def run(root, out, axes=False):
    # Development used a generic perturbation of the third stack (sagittal after slices_last).
    # The subsequent audit fixes anatomical axes and stresses each orientation separately.
    challenges = ("clean", "sagittal", "coronal", "axial") if axes else ("clean", "misaligned")
    rng = np.random.default_rng(3791)
    records = []
    key = "intervertebral_disc_test"
    for case in HELD_OUT:
        scan = load_mask(root, case, "t2_SPACE")
        # 'pieces' accepts interior labels 1-99. Map discs only into that range.
        discs = scan.with_data(np.where(scan.data > 200, scan.data - 200, 0).astype("B"))
        for label, truth in pieces(slices_last(discs, int(np.abs(scan.direction[0]).argmax()))):
            if axes:
                truth = anatomical_order(truth)
            surface = nd.gaussian_filter(truth.data.astype("f"), 0.55 / np.array(truth.spacing))
            target = iso(surface - 0.5, truth, np.zeros(3))
            delta = np.array([0.45, -0.4, 0.35]) * rng.choice([-1, 1], size=3)
            initial = {key: TriangleMesh((target.points + delta).astype("f"), target.triangles)}
            clean, slabs = views(truth, rng)
            for challenge in challenges:
                stack = clean.copy()
                if challenge != "clean":
                    idx = challenges.index(challenge) - 1 if axes else 2
                    name, img, mat = stack[idx]
                    mat = mat.copy()
                    mat[:3, 3] = -delta * 2.5
                    stack[idx] = (name, img, mat)

                def step(m, r, config):
                    return deform(m, r[r[:, 7] > 0], config, mode="strict")[0]

                m = initial
                for limit in [0.24, 0.15]:
                    m = step(
                        m,
                        gather(m, stack, slabs)[0],
                        {"grid": 3.0, "spring": 0.18, "tether": 0.16, "limit": limit},
                    )
                r, labels, src, _ = gather(m, stack, slabs)
                options, _, _ = alternatives(r, labels, src, history(r, labels, m, initial))
                models = {
                    "start": initial,
                    "previous": m,
                    **{tag: step(m, rows, RECIPE) for tag, rows in options.items()},
                }
                normals = target.point_normals()
                values = {
                    tag: {
                        "dice": float(dice(revoxelise(item[key], truth), truth.data)),
                        "normal_mm": float(
                            np.mean(abs(((item[key].points - target.points) * normals).sum(1)))
                        ),
                    }
                    for tag, item in models.items()
                }
                records.append(
                    {"case": case, "disc": label + 200, "challenge": challenge, "values": values}
                )
                print(case, label, challenge, flush=True)
    mean = {
        c: {
            tag: {
                field: float(
                    np.mean(
                        [item["values"][tag][field] for item in records if item["challenge"] == c]
                    )
                )
                for field in data
            }
            for tag, data in values.items()
        }
        for c in challenges
    }
    path = out / ("axis_audit.json" if axes else "phantom.json")
    dump(path, {"mean": mean, "pieces": records})
    write_sidecar(path)
    print(mean)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:3]), axes="--axes" in sys.argv[3:])
