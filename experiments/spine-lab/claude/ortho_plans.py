"""Named private experiments, in the order they were run. Each returns plain numbers.

The docstrings say what each one asked. The README records what each one found.
`confirm` is the frozen recipe. The others led to it and stay for the record.
"""

import numpy as np
import ortho_local as ol

GAUSS = {"scale": 0.03, "nu": np.inf, "rounds": 1, "inner": 80}
STUDENT = {"scale": 0.03, "nu": 2.0, "rounds": 6, "inner": 50}
FROZEN = {**GAUSS, "scale": 0.08, "inner": 200, "tol": 1e-6, "axes": (0.1, 0.1, 1.0), "passes": 2}
SETS = {
    "sagittal": ("source",),
    "sagittal+axial": ("source", "ax3", "ax4", "ax5"),
    "sagittal+coronal": ("source", "cross"),
    "all": ("source", "cross", "ax3", "ax4", "ax5"),
}


def first(stacks, window, planes, steps, out, log=print):
    """Which stacks and which prior predict withheld reference planes best?"""
    results = {}
    for label, keep in SETS.items():
        for prior, options in (("gauss", GAUSS), ("student", STUDENT)):
            log(f"{label} / {prior}")
            score, *_ = ol.holdout(
                stacks, "source", {"source": planes}, window, steps, options, keep
            )
            results[f"{label}/{prior}"] = score["source"]
            log(
                f"  model {np.round(score['source']['model'], 5)} linear {np.round(score['source']['linear'], 5)}"
            )
    return results


def diagnose(stacks, window, planes, steps, out, log=print):
    """How well does the reference alone explain each other stack, before and after a rigid fit?"""
    import ortho_core as oc

    small, grid, blocks, _ = ol.prepare(stacks, "source", {}, window, steps)
    fit = oc.solve(blocks[:1], grid, **GAUSS)
    results = {}
    for b in blocks[1:]:
        oc.fit_gain(b, fit.x)
        p = b.predict(fit.x)
        order = np.argsort(p)
        bins = np.array_split(order, 10)
        curve = [(float(np.median(p[i])), float(np.median(b.y[i]))) for i in bins]
        _move, before, after, params = oc.register(small[b.name], grid, fit.x, seed=1)
        results[b.name] = {
            "correlation": float(np.corrcoef(p, b.y)[0, 1]),
            "rms": float(np.sqrt(np.mean((p - b.y) ** 2))),
            "curve": curve,
            "register_rms": [before, after],
            "rotation_deg": np.degrees(params[:3]).tolist(),
            "translation_mm": params[3:].tolist(),
        }
        log(
            b.name,
            "corr",
            round(results[b.name]["correlation"], 4),
            "rms",
            round(results[b.name]["rms"], 4),
            "register",
            round(before, 4),
            "->",
            round(after, 4),
            "rot",
            np.round(np.degrees(params[:3]), 2),
            "shift",
            np.round(params[3:], 2),
        )
        log("   curve", [(round(a, 3), round(c, 3)) for a, c in curve])
    return results


def _case(job):
    stacks, window, steps, target, (label, keep, options, thickness, sigma) = job
    motion = isinstance(sigma, str) and sigma.endswith("+motion")
    sigma = sigma[: -len("+motion")] if motion else sigma
    score, *_ = ol.holdout(
        stacks,
        "source",
        target,
        window,
        steps,
        options,
        keep,
        thickness,
        log=lambda *_: None,
        sigma=sigma,
        motion=motion,
    )
    return label, score


def sweep(stacks, window, planes, steps, cases, log=print, hidden=None, workers=4):
    from multiprocessing import Pool

    target = hidden or {"source": planes}
    cases = [(*c, None) if len(c) == 4 else c for c in cases]
    results = {}
    with Pool(workers) as pool:
        for label, score in pool.imap(_case, [(stacks, window, steps, target, c) for c in cases]):
            results[label] = score
            log(label, {k: np.round(v["model"], 5).tolist() for k, v in score.items()}, flush=True)
    return results


def blur_or_slab(stacks, window, planes, steps, out, log=print):
    """Does in-plane smoothing or the slab model explain the loss against linear interpolation?"""
    import ortho_core as oc

    s = stacks["source"]
    d = oc.deinterpolate(s)
    back = np.stack([oc.reinterpolate(d.data[:, :, k], s.data.shape) for k in (3, 8)], -1)
    unit = np.percentile(s.data, 99.8)
    log("round trip mean abs", float(np.abs(back - s.data[:, :, [3, 8]]).mean() / unit), flush=True)
    cases = []
    for scale in (0.03, 0.1, 0.3):
        for thickness in (4.0, 1.0):
            for inner in (150, 600):
                cases.append(
                    (
                        f"sag scale {scale} t {thickness} its {inner}",
                        SETS["sagittal"],
                        {**GAUSS, "scale": scale, "inner": inner, "tol": 1e-7},
                        thickness,
                    )
                )
    for scale in (0.1, 0.3):
        for name in ("sagittal+axial", "sagittal+coronal", "all"):
            cases.append(
                (
                    f"{name} scale {scale}",
                    SETS[name],
                    {**GAUSS, "scale": scale, "inner": 300, "tol": 1e-7},
                    None,
                )
            )
    return sweep(stacks, window, planes, steps, cases, log)


def coupling(stacks, window, planes, steps, out, log=print):
    """How much in-plane coupling should the prior carry across a gap?"""
    cases = []
    for name in ("sagittal", "all"):
        for scale in (0.03, 0.1):
            for inplane in (0.0, 0.01, 0.05, 0.2):
                options = {
                    **GAUSS,
                    "scale": scale,
                    "inner": 300,
                    "tol": 1e-6,
                    "axes": (inplane, inplane, 1.0),
                }
                cases.append(
                    (f"{name} scale {scale} in-plane {inplane}", SETS[name], options, None)
                )
    return sweep(stacks, window, planes, steps, cases, log)


def flat_error(stacks, window, planes, steps, out, log=print):
    """Give the other stacks the disagreement measured on intersection bars as their error."""
    cases = []
    for sigma in (0.03, 0.055, 0.09):
        for scale in (0.03, 0.06):
            options = {
                **GAUSS,
                "scale": scale,
                "inner": 200,
                "tol": 1e-6,
                "axes": (0.05, 0.05, 1.0),
                "passes": 2,
            }
            cases.append((f"all sigma {sigma} scale {scale}", SETS["all"], options, None, sigma))
    options = {
        **GAUSS,
        "scale": 0.03,
        "inner": 200,
        "tol": 1e-6,
        "axes": (0.05, 0.05, 1.0),
        "passes": 2,
    }
    cases.append(("sagittal+axial sigma 0.055", SETS["sagittal+axial"], options, None, 0.055))
    cases.append(("sagittal+coronal sigma 0.055", SETS["sagittal+coronal"], options, None, 0.055))
    return sweep(stacks, window, planes, steps, cases, log)


def flat_error_grid(stacks, window, planes, steps, out, log=print):
    """One flat error for the other stacks against the prior scale and the in-plane coupling."""
    cases = []
    for sigma in (0.055, 0.09, 0.13):
        for scale in (0.06, 0.1, 0.16):
            for inplane in (0.02, 0.1):
                options = {
                    **GAUSS,
                    "scale": scale,
                    "inner": 200,
                    "tol": 1e-6,
                    "axes": (inplane, inplane, 1.0),
                    "passes": 2,
                }
                cases.append(
                    (
                        f"all sigma {sigma} scale {scale} in-plane {inplane}",
                        SETS["all"],
                        options,
                        None,
                        sigma,
                    )
                )
    return sweep(stacks, window, planes, steps, cases, log, workers=6)


def bar_error(stacks, window, planes, steps, out, log=print):
    """Local error from the bars, with and without a heavy-tailed residual model."""
    cases = []
    base = {**GAUSS, "inner": 200, "tol": 1e-6, "axes": (0.1, 0.1, 1.0), "passes": 2}
    for scale in (0.06, 0.1):
        cases.append((f"bars scale {scale}", SETS["all"], {**base, "scale": scale}, None, "bars"))
        for robust in (2.0, 5.0):
            options = {**base, "scale": scale, "robust": robust, "rounds": 4, "inner": 120}
            cases.append(
                (f"bars scale {scale} robust {robust}", SETS["all"], options, None, "bars")
            )
            cases.append(
                (f"flat 0.055 scale {scale} robust {robust}", SETS["all"], options, None, 0.055)
            )
    return sweep(stacks, window, planes, steps, cases, log, workers=5)


def look(stacks, window, planes, steps, out, log=print):
    """Save one withheld plane, its linear estimate and the model estimate for inspection."""
    import ortho_core as oc

    options = {
        **GAUSS,
        "scale": 0.06,
        "inner": 200,
        "tol": 1e-6,
        "axes": (0.1, 0.1, 1.0),
        "passes": 2,
    }
    hidden = {"source": planes}
    small, grid, blocks, (_lo, unit) = ol.prepare(
        stacks, "source", hidden, window, steps, sigma=0.055
    )
    fit = oc.reconstruct(blocks, grid, start=oc.linear_start(small["source"], grid), **options)
    native = stacks["source"]
    box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
    keep = {}
    for p in planes:
        shown, _ = ol.predict_plane(small["source"], native.data.shape, grid, fit.x, None, p)
        keep[f"model{p}"] = shown[box].astype("f")
        keep[f"target{p}"] = (native.data[box][:, :, p] / unit).astype("f")
        keep[f"linear{p}"] = (
            0.5 * (native.data[box][:, :, p - 1] + native.data[box][:, :, p + 1]) / unit
        ).astype("f")
    np.savez_compressed(out / "look.npz", **keep)
    np.savez_compressed(out / "field.npz", x=fit.x.astype("f"), affine=grid.affine)
    return {}


def tails_and_width(stacks, window, planes, steps, out, log=print):
    """Heavy-tailed depth prior, in-plane coupling and slice width, all with bar-calibrated error."""
    base = {**GAUSS, "scale": 0.08, "inner": 200, "tol": 1e-6, "axes": (0.1, 0.1, 1.0), "passes": 2}
    cases = [("gauss", SETS["all"], base, None, "bars")]
    for nu, scale in ((2.0, 0.045), (4.0, 0.045), (4.0, 0.08), (10.0, 0.06)):
        options = {**base, "nu": nu, "scale": scale, "rounds": 5, "inner": 120}
        cases.append((f"student nu {nu} scale {scale}", SETS["all"], options, None, "bars"))
    for inplane in (0.03, 0.3):
        cases.append(
            (
                f"gauss in-plane {inplane}",
                SETS["all"],
                {**base, "axes": (inplane, inplane, 1.0)},
                None,
                "bars",
            )
        )
    for thickness in (3.0, 5.0):
        cases.append((f"gauss thickness {thickness}", SETS["all"], base, thickness, "bars"))
    return sweep(stacks, window, planes, steps, cases, log, workers=5)


def rival(stacks, window, planes, steps, out, log=print):
    """Fusion 16 on its own withheld planes and on two other sets."""
    import ortho_rival

    results = {}
    for first in (1, 2, 3):
        hide = list(range(first, stacks["source"].data.shape[2] - 1, 3))
        estimate, target = ortho_rival.predict(stacks, window, hide)
        results[str(hide)] = ol.scores(estimate, target, stacks["source"].spacing)
        log(hide, np.round(results[str(hide)], 5), flush=True)
    return results


def shading_and_motion(stacks, window, planes, steps, out, log=print):
    """Shading fitted on bars, and a translation for each plane of the other stacks."""
    cases = [
        ("bars", SETS["all"], FROZEN, None, "bars"),
        ("bars+gain", SETS["all"], FROZEN, None, "bars+gain"),
        ("bars+motion", SETS["all"], FROZEN, None, "bars+motion"),
        ("bars+gain+motion", SETS["all"], FROZEN, None, "bars+gain+motion"),
    ]
    return sweep(stacks, window, planes, steps, cases, log, workers=4)


def confirm(stacks, window, planes, steps, out, log=print):
    """Frozen recipe and its ablations on the development planes and on two other sets."""
    results = {}
    count = stacks["source"].data.shape[2]
    for first in (1, 2, 3):
        hide = list(range(first, count - 1, 3))
        cases = [
            ("sagittal only", SETS["sagittal"], FROZEN, None, None),
            ("fused, thermal noise", SETS["all"], FROZEN, None, None),
            ("fused, bars", SETS["all"], FROZEN, None, "bars+gain"),
            ("sagittal and axial, bars", SETS["sagittal+axial"], FROZEN, None, "bars+gain"),
        ]
        found = sweep(stacks, window, hide, steps, cases, log=lambda *a, **k: None, workers=4)
        found["linear"] = {"source": {"model": found["sagittal only"]["source"]["linear"]}}
        results[str(hide)] = {k: v["source"]["model"] for k, v in found.items()}
        log(hide, {k: np.round(v, 5).tolist() for k, v in results[str(hide)].items()}, flush=True)
    return results


def stack(stacks, window, planes, steps, out, log=print):
    """Does a fixed blend of Claude Ortho and Fusion 16 beat both on planes that did not set it?

    The blend is one affine map of the two estimates, fitted on the first set of
    withheld planes. Claude Ortho alone gets the same kind of map, so that the
    comparison is not decided by the intensity scale.
    """
    import ortho_core as oc
    import ortho_rival

    native = stacks["source"]
    box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
    sets = {}
    for first in (1, 2, 3):
        hide = list(range(first, native.data.shape[2] - 1, 3))
        small, grid, blocks, _ = ol.prepare(
            stacks, "source", {"source": hide}, window, steps, sigma="bars+gain"
        )
        fit = oc.reconstruct(blocks, grid, start=oc.linear_start(small["source"], grid), **FROZEN)
        mine = np.stack(
            [
                ol.predict_plane(small["source"], native.data.shape, grid, fit.x, None, p)[0][box]
                for p in hide
            ],
            axis=2,
        )
        theirs, target = ortho_rival.predict(stacks, window, hide)
        sets[str(hide)] = (mine, theirs, target)
        log(hide, "ready", flush=True)

    def design(*columns):
        return np.stack([c.ravel() for c in columns] + [np.ones(columns[0].size)], axis=1)

    mine, theirs, target = next(iter(sets.values()))
    both = np.linalg.lstsq(design(mine, theirs), target.ravel(), rcond=None)[0]
    single = np.linalg.lstsq(design(mine), target.ravel(), rcond=None)[0]
    results = {"blend_weights": both.tolist(), "single_weights": single.tolist(), "sets": {}}
    for name, (mine, theirs, target) in sets.items():
        results["sets"][name] = {
            "fusion 16": ol.scores(theirs, target, native.spacing),
            "claude ortho": ol.scores(
                (design(mine) @ single).reshape(target.shape), target, native.spacing
            ),
            "blend": ol.scores(
                (design(mine, theirs) @ both).reshape(target.shape), target, native.spacing
            ),
        }
        log(
            name, {k: np.round(v, 5).tolist() for k, v in results["sets"][name].items()}, flush=True
        )
    return results


def run(plan, stacks, window, planes, steps, out):
    return globals()[plan](stacks, window, planes, steps, out)
