"""Private runs of Claude Ortho on several exams of one person. Keep every output in the lab.

Exam P is a pelvis exam and exam M a lumbar exam of the same day, both read
from single-frame series. Exam L is the lumbar exam the model was built on,
read from its registration table. Each plan returns plain numbers. The README
records what each one found.
"""

import argparse
import json
import os
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import ortho_build as ob
import ortho_core as oc
import ortho_dicom as od
import ortho_local as ol
import ortho_union as ou
from ortho_plans import FROZEN

_STATE = {}


def t2(stacks):
    return {k: s for k, s in stacks.items() if s.contrast == "T2"}


def pick(stacks, facing, contrast="T2"):
    """The stack with the most planes that faces a given way."""
    found = [s for s in stacks.values() if s.contrast == contrast and f"-{facing}-" in s.name]
    return max(found, key=lambda s: s.data.shape[2])


def hidden_sets(stack):
    count = stack.data.shape[2]
    return [list(range(first, count - 1, 3)) for first in (1, 2, 3)]


def _trial(job):
    reference, planes, window, steps, label, keep, sigma = job
    stacks = _STATE["stacks"]
    t0 = time.time()
    small, grid, blocks, (_, unit) = ol.prepare(
        stacks, reference, {reference: planes}, window, steps, keep=keep, sigma=sigma
    )
    fit = oc.reconstruct(blocks, grid, start=oc.linear_start(small[reference], grid), **FROZEN)
    native = stacks[reference]
    box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
    estimate = np.stack(
        [
            ol.predict_plane(small[reference], native.data.shape, grid, fit.x, None, p)[0][box]
            for p in planes
        ],
        axis=2,
    )
    note = {
        "seconds": round(time.time() - t0),
        "lattice": list(grid.shape),
        "gain": {b.name: round(float(b.gain.mean()), 3) for b in blocks},
        "sigma": {b.name: round(float(np.mean(b.sigma)), 4) for b in blocks},
    }
    return label, estimate.astype("f"), unit, note


def compare(stacks, reference, window, steps, cases, masks, workers=4, sets=None, log=print):
    """Score every case on every withheld set, on the whole window and on named regions.

    `cases` are (label, names kept, sigma rule). `masks` maps a region name to
    the stacks whose slab defines it.
    """
    native = stacks[reference]
    box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
    results = {}
    _STATE["stacks"] = stacks
    for planes in sets or hidden_sets(native):
        target = native.data[box][:, :, planes]
        linear = 0.5 * (
            native.data[box][:, :, [p - 1 for p in planes]]
            + native.data[box][:, :, [p + 1 for p in planes]]
        )
        regions = {"whole window": np.ones(target.shape, bool)}
        for name, others in masks.items():
            regions[name] = ou.covered(native, planes, window, [stacks[o] for o in others])
        jobs = [(reference, planes, window, steps, *case) for case in cases]
        with Pool(workers) as pool:
            found = pool.map(_trial, jobs, chunksize=1)
        entry = {}
        for name, region in regions.items():
            use = [k for k in range(len(planes)) if region[:, :, k].sum() >= 2000]
            if not use:
                continue
            valid = region[:, :, use]
            unit = found[0][2]
            row = {
                "pixels": int(valid.sum()),
                "linear": ol.scores(
                    linear[:, :, use] / unit, target[:, :, use] / unit, native.spacing, valid
                ),
            }
            for label, estimate, unit, _ in found:
                row[label] = ol.scores(
                    estimate[:, :, use], target[:, :, use] / unit, native.spacing, valid
                )
            entry[name] = row
            log(reference, planes, name, row["pixels"], flush=True)
            for label, value in row.items():
                if label != "pixels":
                    log(f"    {label:34s} {np.round(value, 4).tolist()}", flush=True)
        entry["notes"] = {label: note for label, _, _, note in found}
        results[str(planes)] = entry
    return results


# -------------------------------------------------------------------- plans


def alone(exams, args, out, log=print):
    """Does the frozen recipe hold on another exam, another scanner and another body part?"""
    results = {}
    p, m = t2(exams["P"]), t2(exams["M"])
    for label, stacks in (("P", p), ("M", m)):
        for facing in ("ax", "cor", "sag"):
            try:
                reference = pick(stacks, facing)
            except ValueError:
                continue
            others = [k for k in stacks if k != reference.name]
            crossing = [k for k in others if ol.ox.crosses(reference, stacks[k])]
            if not crossing or reference.data.shape[2] < 12:
                continue
            everything = (reference.name, *others)
            cases = [
                ("reference only", (reference.name,), None),
                ("fused, thermal noise", everything, None),
                ("fused, bars", everything, "bars+gain"),
            ]
            window = ou.tissue_window(reference)
            log(f"== exam {label}, reference {reference.name}, window {window}", flush=True)
            results[f"{label}/{reference.name}"] = compare(
                stacks,
                reference.name,
                window,
                args.steps,
                cases,
                {"crossed": crossing},
                args.workers,
                log=log,
            )
    return results


def picture(path, panels):
    from PIL import Image

    rows = []
    for panel in panels:
        cells = []
        for image in panel:
            lo, hi = np.percentile(image[image > 0], [0.5, 99.5]) if (image > 0).any() else (0, 1)
            cells.append(np.clip((image - lo) / max(hi - lo, 1e-9), 0, 1))
        rows.append(np.concatenate(cells, axis=1))
    width = max(r.shape[1] for r in rows)
    rows = [np.pad(r, ((0, 0), (0, width - r.shape[1]))) for r in rows]
    Image.fromarray((np.concatenate(rows, axis=0) * 255).astype("u1")).save(path)


def checker(a, b, size=32):
    i, j = np.indices(a.shape)
    return np.where(((i // size) + (j // size)) % 2 == 0, a, b)


def register(exams, args, out, log=print):
    """Rigid moves of exams M and L into the frame of exam P, judged by intersection bars."""
    p = t2(exams["P"])
    fixed = [pick(p, "ax"), pick(p, "cor")]
    results, moves = {}, {}
    for label in ("M", "L"):
        stacks = t2(exams[label])
        sag = pick(stacks, "sag")
        moving = [sag, pick(stacks, "cor")]
        t0 = time.time()
        identity = ou.bar_score(ou.bar_table(fixed, moving))
        start, score, share = ou.coarse(fixed[0], sag)
        log(f"== {label}: scanner frames as they are: bar correlation {identity}", flush=True)
        log(f"   coarse: correlation {score:.3f}, overlap {share:.2f}, {time.time() - t0:.0f} s")
        log(f"   coarse bars {ou.bar_score(ou.bar_table(fixed, [s.moved(start) for s in moving]))}")
        move, before, after = ou.refine(fixed, moving, start, log=log)
        log(f"   refined: bar correlation {before:.4f} -> {after:.4f}, {time.time() - t0:.0f} s")
        moved = [s.moved(move) for s in moving]
        results[label] = {
            "frames_as_they_are": identity,
            "coarse": [score, share],
            "bar_correlation": [before, after],
            "bars": ou.bar_report(fixed, moved),
            "seconds": round(time.time() - t0),
        }
        for pair, found in results[label]["bars"].items():
            log(f"   {pair}: { ({k: round(v, 4) for k, v in found.items()}) }", flush=True)
        moves[label] = move.tolist()
        panels = []
        middle = moved[0].data.shape[2] // 2
        for plane in (middle - 3, middle, middle + 3):
            there, inside = ou.on_plane(fixed[0], moved[0], plane)
            own = np.where(inside, moved[0].data[:, :, plane], 0)
            there = there * (np.percentile(own, 99) / max(np.percentile(there, 99), 1e-9))
            panels.append([own[::2, ::2], there[::2, ::2], checker(own, there, 48)[::2, ::2]])
        picture(out / f"register-{label}.png", panels)
    own = ou.bar_report(fixed[:1], fixed[1:])
    results["P with itself"] = own
    log(f"== P with itself: {own}")
    (out / "moves.json").write_text(json.dumps(moves, indent=1) + "\n")
    return results


def frames(exams, moves, home):
    """Every T2 stack of every exam in the frame of exam `home`, on that exam's number range."""
    to_p = {"P": np.eye(4), **{k: np.array(v) for k, v in moves.items()}}
    like = float(np.nanpercentile(pick(t2(exams[home]), "ax").data, 99))
    out = {}
    for label, stacks in exams.items():
        move = np.linalg.inv(to_p[home]) @ to_p[label]
        out.update(ou.renamed(t2(stacks), label, None if label == home else move, like))
    return out


def _union_trial(job):
    reference, own, guests, planes, window, steps, label, doubt = job
    stacks = _STATE["stacks"]
    t0 = time.time()
    made = ou.prepare(
        stacks,
        (reference, own),
        guests,
        steps,
        hidden=planes,
        window=window,
        extend=False,
        doubt=doubt,
    )
    small, grid, blocks = made["small"], made["grid"], made["blocks"]
    fit = oc.reconstruct(blocks, grid, start=made["start"], **FROZEN)
    native = stacks[reference]
    box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
    estimate = np.stack(
        [
            ol.predict_plane(small[reference], native.data.shape, grid, fit.x, None, p)[0][box]
            for p in planes
        ],
        axis=2,
    )
    note = {
        "seconds": round(time.time() - t0),
        "lattice": list(grid.shape),
        "gain": {b.name: round(float(np.mean(b.gain)), 3) for b in blocks if len(b.y)},
        "sigma": {b.name: round(float(np.mean(b.sigma)), 4) for b in blocks if len(b.y)},
        "guests": made["notes"],
    }
    return label, estimate.astype("f"), made["unit"], note


def parties(stacks, home):
    """The home reference, its own other stacks and every guest exam's stacks, inner reference first."""
    labels = sorted({k.split("/")[0] for k in stacks})
    names = {x: [k for k in stacks if k.startswith(f"{x}/")] for x in labels}
    facing = "ax" if home == "P" else "sag"
    reference = pick({k: stacks[k] for k in names[home]}, facing).name
    own = [k for k in names[home] if k != reference]
    guests = {x: ou.guest_order(stacks, reference, names[x]) for x in labels if x != home}
    return reference, own, guests, names


def home_window(stacks, reference, home, args):
    if home != "L":
        return ou.tissue_window(stacks[reference])
    crop = json.loads(Path(args.crop).read_text())
    return ol.crop_bounds(stacks[reference], crop["crop_affine"], crop["crop_shape"])


def union_scores(stacks, home, cases, args, path, log=print):
    """Score union cases on every withheld set of the home reference.

    `cases` takes the guests of the home exam and returns (label, guests kept,
    doubt) for each case.
    """
    reference, own, guests, names = parties(stacks, home)
    window = home_window(stacks, reference, home, args)
    masks = {f"inside exam {g}": names[g] for g in guests}
    log(f"== home {home}, reference {reference}, window {window}", flush=True)
    native = stacks[reference]
    box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
    _STATE["stacks"] = stacks
    results = {}
    for planes in hidden_sets(native):
        jobs = [
            (reference, own, kept, planes, window, args.steps, label, doubt)
            for label, kept, doubt in cases(guests)
        ]
        with Pool(args.workers) as pool:
            found = pool.map(_union_trial, jobs, chunksize=1)
        target = native.data[box][:, :, planes]
        linear = 0.5 * (
            native.data[box][:, :, [p - 1 for p in planes]]
            + native.data[box][:, :, [p + 1 for p in planes]]
        )
        regions = {"whole window": np.ones(target.shape, bool)}
        for name, others in masks.items():
            regions[name] = ou.covered(native, planes, window, [stacks[o] for o in others])
        entry = {}
        for name, region in regions.items():
            use = [k for k in range(len(planes)) if region[:, :, k].sum() >= 2000]
            if not use:
                continue
            valid, unit = region[:, :, use], found[0][2]
            row = {
                "pixels": int(valid.sum()),
                "linear": ol.scores(
                    linear[:, :, use] / unit, target[:, :, use] / unit, native.spacing, valid
                ),
            }
            for label, estimate, unit, _ in found:
                row[label] = ol.scores(
                    estimate[:, :, use], target[:, :, use] / unit, native.spacing, valid
                )
            entry[name] = row
            log(home, planes, name, row["pixels"], flush=True)
            for label, value in row.items():
                if label != "pixels":
                    log(f"    {label:20s} {np.round(value, 4).tolist()}", flush=True)
        entry["notes"] = {label: note for label, _, _, note in found}
        results[str(planes)] = entry
        path.write_text(json.dumps(results, indent=1) + "\n")
    return results


def mix(exams, args, out, log=print):
    """Does a second exam lower the error on withheld planes of the first?"""
    moves = json.loads((out / "moves.json").read_text())

    def cases(guests):
        return [
            ("own exam", {}, 1.0),
            *[(f"with exam {g}", {g: guests[g]}, 1.0) for g in guests],
            ("with both", guests, 1.0),
        ]

    return {
        home: union_scores(frames(exams, moves, home), home, cases, args, out / f"mix-{home}.json")
        for home in (args.only.split(",") if args.only else ["P", "M", "L"])
    }


def doubt(exams, args, out, log=print):
    """Does a second exam help once its error between exams counts several times over?"""
    moves = json.loads((out / "moves.json").read_text())
    best = {"P": "M", "M": "P", "L": "P"}
    results = {}
    for home in args.only.split(",") if args.only else ["P", "M", "L"]:

        def cases(guests, g=best[home]):
            return [(f"exam {g}, doubt {k}", {g: guests[g]}, float(k)) for k in (2, 4, 8, 16)]

        results[home] = union_scores(
            frames(exams, moves, home), home, cases, args, out / f"doubt-{home}.json"
        )
    return results


def _beyond_trial(job):
    reference, own, guests, name, planes, steps, label, follow, doubt = job
    stacks = _STATE["stacks"]
    t0 = time.time()
    made = ou.prepare(stacks, (reference, own), guests, steps, hidden={name: planes}, doubt=doubt)
    small, grid = made["small"], made["grid"]
    options = dict(FROZEN)
    if follow:
        options["weights"] = ou.prior_weights(made["lead"], FROZEN["scale"], FROZEN["axes"])
    fit = oc.reconstruct(made["blocks"], grid, start=made["start"], **options)
    native = stacks[name]
    found = [ol.predict_plane(small[name], native.data.shape, grid, fit.x, None, p) for p in planes]
    slope = made["notes"][name.split("/")[0]]["slope"]
    estimate = slope * np.stack([f[0] for f in found], axis=2)
    cover = np.stack([f[1] for f in found], axis=2)
    lead = {str(a): int((made["lead"] == a).sum()) for a in range(3)}
    note = {"seconds": round(time.time() - t0), "lattice": list(grid.shape), "lead": lead}
    return label, estimate.astype("f"), cover, made["unit"], note


def beyond(exams, args, out, log=print):
    """Outside the home exam, should the prior follow the stack that measured there?

    Withhold planes of the guest's inner reference and score them where the
    home reference did not measure.
    """
    moves = json.loads((out / "moves.json").read_text())
    guest = args.only or "M"
    stacks = frames({k: v for k, v in exams.items() if k in ("P", guest)}, moves, "P")
    reference, own, guests, _ = parties(stacks, "P")
    name = guests[guest][0]
    native = stacks[name]
    whole = (np.array([0, 0]), np.array(native.data.shape[:2]))
    cases = [("prior of the home reference", False), ("prior of the leading stack", True)]
    _STATE["stacks"] = stacks
    results = {}
    for planes in hidden_sets(native)[: args.sets]:
        jobs = [
            (reference, own, guests, name, planes, args.steps, label, follow, args.doubt)
            for label, follow in cases
        ]
        with Pool(min(args.workers, len(jobs))) as pool:
            found = pool.map(_beyond_trial, jobs, chunksize=1)
        target = native.data[:, :, planes]
        linear = 0.5 * (
            native.data[:, :, [p - 1 for p in planes]] + native.data[:, :, [p + 1 for p in planes]]
        )
        unit = found[0][3]
        outside = ~ou.covered(native, planes, whole, [stacks[reference]])
        valid = outside & np.logical_and.reduce([f[2] for f in found])
        tissue = target > 0.05 * np.percentile(native.data, 99)
        entry = {}
        for region, mask in (("beyond the home exam", valid), ("tissue there", valid & tissue)):
            row = {
                "pixels": int(mask.sum()),
                "linear": ol.scores(linear / unit, target / unit, native.spacing, mask),
            }
            for label, estimate, *_ in found:
                row[label] = ol.scores(estimate, target / unit, native.spacing, mask)
            entry[region] = row
            log(name, planes, region, row["pixels"], flush=True)
            for label, value in row.items():
                if label != "pixels":
                    log(f"    {label:30s} {np.round(value, 4).tolist()}", flush=True)
        entry["notes"] = {f[0]: f[4] for f in found}
        results[str(planes)] = entry
        (out / f"beyond-P{guest}.json").write_text(json.dumps(results, indent=1) + "\n")
    return results


def _withheld(stacks, reference, own, guests, planes, window, args, seed):
    """Errors on withheld home planes beside the draw spread and the travel term."""
    made = ou.prepare(
        stacks,
        (reference, own),
        guests,
        args.steps,
        hidden=planes,
        window=window,
        extend=False,
        doubt=args.doubt,
    )
    small, grid, blocks, unit = made["small"], made["grid"], made["blocks"], made["unit"]
    fit = oc.reconstruct(blocks, grid, start=made["start"], **FROZEN)
    sref = small[reference]
    spread = ob.draw_spread(blocks, grid, fit, args.draws, args.workers, sref.thickness, seed=seed)
    whole = oc.deinterpolate(stacks[reference], oc.acquired_matrix(stacks[reference].data))
    index = oc.voxels(sref, planes).astype(float)
    a, ok = oc.rows(sref, grid, index)
    a, index = a[ok], index[ok].astype(int)
    to_grid = np.linalg.inv(grid.affine) @ sref.affine
    node = np.rint(index @ to_grid[:3, :3].T + to_grid[:3, 3]).astype(int)
    slope = np.abs(np.gradient(fit.x, grid.spacing[2], axis=2))
    return {
        "error": whole.data[tuple(index.T)] / unit - a @ fit.x.ravel(),
        "spread": spread[tuple(node.T)],
        "travel": (a @ slope.ravel()) * sref.spacing[2],
        "noise": float(blocks[0].sigma),
    }


def calibrate(exams, args, out, log=print):
    """Fit the stated deviation on one withheld set of exam P and check it on two others."""
    moves = json.loads((out / "moves.json").read_text())
    wanted = args.only.split(",") if args.only else ["M"]
    stacks = frames({k: v for k, v in exams.items() if k in ("P", *wanted)}, moves, "P")
    reference, own, guests, _ = parties(stacks, "P")
    window = ou.tissue_window(stacks[reference])
    runs = []
    for i, planes in enumerate(hidden_sets(stacks[reference])):
        t0 = time.time()
        runs.append(_withheld(stacks, reference, own, guests, planes, window, args, 100 * (i + 1)))
        log(f"withheld {planes} {time.time() - t0:.0f} s", flush=True)
    model = ob.spread_model(runs[0])
    record = {
        "exams": ["P", *wanted],
        "draws": args.draws,
        "model": model,
        "fitted_on": ob.check(model, runs[0]),
        "checked_on": [ob.check(model, r) for r in runs[1:]],
    }
    log(json.dumps(record, indent=1), flush=True)
    (out / ("deviation-" + "".join(["P", *wanted]) + ".json")).write_text(
        json.dumps(record, indent=1) + "\n"
    )
    return record


def along(volume, grid, stack):
    """Absolute slope of a lattice volume along the plane normal of a stack, per millimetre."""
    axes = grid.affine[:3, :3] / grid.spacing
    normal = stack.affine[:3, 2] / stack.spacing[2]
    total = np.zeros(grid.shape, "f")
    for i in range(3):
        if abs(axes[:, i] @ normal) > 1e-6:
            total += (axes[:, i] @ normal) * np.gradient(volume, grid.spacing[i], axis=i)
    return np.abs(total)


def travel(volume, made, reference):
    """Through-plane slope times the distance to the nearest measured plane.

    On the home lattice the planes are those of the home reference. Elsewhere
    they are those of the stack that leads at each node, the same stack that
    shapes the prior there. Nodes that no stack reaches return zero.
    """
    grid, small = made["grid"], made["small"]
    home = np.zeros(grid.shape, bool)
    home[:, :, made["home"]] = True
    parts = [(small[reference], home)]
    parts += [(small[name], made["leader"] == n) for n, name in enumerate(made["leaders"])]
    steps = np.ogrid[: grid.shape[0], : grid.shape[1], : grid.shape[2]]
    out = np.zeros(grid.shape, "f")
    for stack, where in parts:
        if not where.any():
            continue
        row = (np.linalg.inv(stack.affine) @ grid.affine)[2].astype("f")
        depth = row[0] * steps[0] + row[1] * steps[1] + row[2] * steps[2] + row[3]
        planes = np.flatnonzero(np.isfinite(stack.data).all(axis=(0, 1)))
        j = np.clip(np.searchsorted(planes, depth), 1, len(planes) - 1)
        gap = np.minimum(np.abs(depth - planes[j - 1]), np.abs(depth - planes[j]))
        out[where] = (along(volume, grid, stack) * gap * stack.spacing[2])[where]
    return out


def reach(exams, args, out, log=print):
    """Does the deviation model fitted inside exam P hold on guest planes beyond it?

    Withhold planes of the guest's inner reference, state a deviation for them
    with the model that `calibrate` fitted on exam P, and compare it with the
    errors where exam P did not measure.
    """
    moves = json.loads((out / "moves.json").read_text())
    guest = args.only or "M"
    model = json.loads((out / f"deviation-P{guest}.json").read_text())["model"]
    stacks = frames({k: v for k, v in exams.items() if k in ("P", guest)}, moves, "P")
    reference, own, guests, _ = parties(stacks, "P")
    name = guests[guest][0]
    native = stacks[name]
    results = {}
    for planes in hidden_sets(native)[: args.sets]:
        t0 = time.time()
        made = ou.prepare(
            stacks, (reference, own), guests, args.steps, hidden={name: planes}, doubt=args.doubt
        )
        grid, blocks, small = made["grid"], made["blocks"], made["small"]
        weights = ou.prior_weights(made["lead"], FROZEN["scale"], FROZEN["axes"])
        fit = oc.reconstruct(blocks, grid, start=made["start"], weights=weights, **FROZEN)
        thick = small[reference].thickness
        spread = ob.draw_spread(
            blocks, grid, fit, args.draws, args.workers, thick, seed=700, lead=made["lead"]
        )
        slope = made["notes"][guest]["slope"]
        whole = oc.deinterpolate(native, oc.acquired_matrix(native.data))
        index = oc.voxels(small[name], planes).astype(float)
        a, ok = oc.rows(small[name], grid, index)
        world = index @ small[name].affine[:3, :3].T + small[name].affine[:3, 3]
        ok &= ~ou.inside(stacks[reference], world)
        a, index = a[ok], index[ok].astype(int)
        to_grid = np.linalg.inv(grid.affine) @ small[name].affine
        node = np.rint(index @ to_grid[:3, :3].T + to_grid[:3, 3]).astype(int)
        node = np.clip(node, 0, np.array(grid.shape) - 1)
        run = {
            "error": whole.data[tuple(index.T)] / made["unit"] / slope - a @ fit.x.ravel(),
            "spread": spread[tuple(node.T)],
            "travel": (a @ along(fit.x, grid, small[name]).ravel()) * small[name].spacing[2],
            "noise": oc.noise(small[name].data) / slope,
        }
        results[str(planes)] = {"pixels": len(index), **ob.check(model, run)}
        log(f"withheld {name} {planes} {time.time() - t0:.0f} s", flush=True)
        log(json.dumps(results[str(planes)], indent=1), flush=True)
        (out / f"reach-P{guest}.json").write_text(json.dumps(results, indent=1) + "\n")
    return results


def union(exams, args, out, log=print):
    """One volume in the frame of exam P that also holds the guests named by --only."""
    import nibabel as nib
    from scipy.ndimage import binary_dilation

    moves = json.loads((out / "moves.json").read_text())
    wanted = args.only.split(",") if args.only else ["M"]
    tag = "".join(["P", *wanted])
    stacks = frames({k: v for k, v in exams.items() if k in ("P", *wanted)}, moves, "P")
    reference, own, guests, _ = parties(stacks, "P")
    t0 = time.time()
    made = ou.prepare(stacks, (reference, own), guests, args.steps, doubt=args.doubt)
    grid, blocks, small = made["grid"], made["blocks"], made["small"]
    log(f"prepared {grid.shape} in {time.time() - t0:.0f} s, {made['notes']}", flush=True)
    options = dict(FROZEN)
    if args.follow:
        options["weights"] = ou.prior_weights(made["lead"], FROZEN["scale"], FROZEN["axes"])
        tag += "-follow"
    fit = oc.reconstruct(blocks, grid, start=made["start"], **options)
    log(f"fit {time.time() - t0:.0f} s, iterations {fit.iterations}", flush=True)
    target = out / f"union-{tag}"
    target.mkdir(exist_ok=True)
    labels = ["P", *wanted]
    seen = ou.support(blocks, grid, labels)
    near = binary_dilation(seen > 0, iterations=4)
    volume = np.where(near, fit.x, 0).astype("f")
    np.save(target / "volume.npy", volume)
    np.save(target / "linear.npy", made["start"].astype("f"))
    np.save(target / "support.npy", seen)
    np.save(target / "affine.npy", grid.affine)
    ras = np.diag([-1.0, -1.0, 1.0, 1.0]) @ grid.affine
    nib.save(nib.Nifti1Image(volume * made["unit"], ras), target / "union.nii.gz")
    cards = {}
    for k, s in stacks.items():
        lo, hi = np.percentile(s.data, [0.25, 99.8])
        name = k.replace("/", "_")
        cards[f"{name}_image"] = (np.clip((s.data - lo) / (hi - lo), 0, 1) * 255).astype("u1")
        cards[f"{name}_affine"] = s.affine
        cards[f"{name}_thickness"] = s.thickness
    np.savez_compressed(target / "cards.npz", **cards)
    record = {
        "exams": labels,
        "doubt": args.doubt,
        "prior": "leading stack" if args.follow else "home reference",
        "shape": list(grid.shape),
        "spacing_mm": grid.spacing.tolist(),
        "unit": made["unit"],
        "guests": made["notes"],
        "stacks": {
            b.name: {
                "rows": len(b.y),
                "gain_mean": float(b.gain.mean()),
                "sigma_mean": float(np.mean(b.sigma)),
            }
            for b in blocks
        },
        "clinical_validation": False,
    }
    (target / "build.json").write_text(json.dumps(record, indent=1) + "\n")
    if args.draws:
        found = out / ("deviation-" + "".join(labels) + ".json")
        model = json.loads(found.read_text())["model"]
        sref = small[reference]
        spread = ob.draw_spread(
            blocks, grid, fit, args.draws, args.workers, sref.thickness, lead=made["lead"]
        )
        log(f"draws {time.time() - t0:.0f} s", flush=True)
        carry = travel(fit.x, made, reference)
        stated = model["factor"] * ob.deviation(model, spread, carry)
        stated = np.where(near, stated, np.nanmax(stated)).astype("f")
        np.save(target / "sd.npy", stated)
        np.save(target / "spread.npy", spread.astype("f"))
        nib.save(nib.Nifti1Image(stated * made["unit"], ras), target / "union-sd.nii.gz")
        record["sd_quantiles"] = np.quantile(stated[near], [0.05, 0.5, 0.95]).tolist()
    record["seconds"] = round(time.time() - t0)
    (target / "build.json").write_text(json.dumps(record, indent=1) + "\n")
    return record


PLANS = {
    "alone": alone,
    "register": register,
    "mix": mix,
    "doubt": doubt,
    "beyond": beyond,
    "reach": reach,
    "calibrate": calibrate,
    "union": union,
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("plan")
    p.add_argument("out")
    p.add_argument("--pelvis", required=True, help="folder of the pelvis exam's series")
    p.add_argument("--second", required=True, help="folder of the same-day lumbar exam's series")
    p.add_argument("--table", required=True)
    p.add_argument("--volumes", required=True)
    p.add_argument("--crop", required=True)
    p.add_argument("--steps", type=int, default=5)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--draws", type=int, default=0)
    p.add_argument("--only", default="")
    p.add_argument("--doubt", type=float, default=1.0)
    p.add_argument("--sets", type=int, default=3, help="how many withheld sets `beyond` runs")
    p.add_argument("--follow", action="store_true", help="prior follows the leading stack")
    args = p.parse_args()
    os.umask(0o077)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lumbar = ol.load(args.table, args.volumes)
    facing = {"source": "sag", "cross": "cor"}
    exams = {
        "P": od.read_study(args.pelvis),
        "M": od.read_study(args.second),
        "L": {
            f"{k}-{facing.get(k, 'ax')}-t2": oc.Stack(
                f"{k}-{facing.get(k, 'ax')}-t2", s.data, s.affine, s.thickness, "T2"
            )
            for k, s in lumbar.items()
        },
    }
    results = PLANS[args.plan](exams, args, out)
    (out / f"{args.plan}.json").write_text(json.dumps(results, indent=1) + "\n")


if __name__ == "__main__":
    main()
