"""Offline native contours, checked studio job and review seal for the frozen endpoints."""

import argparse
import base64
import json
import os
from pathlib import Path

import companion
import consensus
import cross
import fusion
import hybrid
import margins
import numpy as np
import patch_risk
import twin
import unanimous
from assess import frozen, private_output
from branches import CAP as BRANCH_CAP
from branches import Peaks, assign, candidates
from conditional import CAP, strength, supported_components, tail_probability
from elastic import Evidence, agree, graph
from inputs import CORE, FIT, LAB, TEST, document, registered, sealed
from margin_trace import trace
from reference import put
from report_shell import report
from review.pack import encode_image, sections
from stress_gray import neighbours
from weak_surface import CAP as WEAK_CAP
from weak_surface import Estimate, coherent, uncertainty

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.mesh import TriangleMesh

HERE = Path(__file__).resolve().parent
NAMES = {
    "source": "Sagital T2",
    "t1": "Sagital T1",
    "cross": "Coronal T2",
    "stir": "Sagital STIR",
    **{f"ax{i}": f"Axial T2 · serie {i}" for i in (3, 4, 5)},
    **{f"fit{i}": f"Axial T1 · serie {i}" for i in (3, 4, 5)},
}


def encode(array, dtype="<f4"):
    return base64.b64encode(np.asarray(array, dtype=dtype).tobytes()).decode("ascii")


def support_map(votes, protected, allowed, adjacent=None, distinct=None):
    """Recheck the permission mask and distinguish geometric locks from abstentions."""
    if (
        votes.shape != (len(FIT), 2, len(allowed))
        or not np.isfinite(votes).all()
        or (votes[:, 1] < 0).any()
    ):
        raise ValueError("Invalid profile evidence")
    active = (votes[:, 1] > 0).sum(0)
    usable = agree([Evidence(*v) for v in votes]).weight > 0
    eligible = usable & ~protected
    if adjacent is not None:
        eligible &= adjacent
    excluded = np.zeros_like(eligible)
    if distinct is not None:
        excluded = eligible & ~distinct
        eligible &= distinct
    if not np.array_equal(allowed, eligible):
        raise ValueError("Permission inconsistent with acquired votes")
    return np.select(
        [protected, active < 2, ~usable, allowed, excluded], [0, 1, 2, 3, 5], default=4
    )


def check_controls(mesh, votes, protected, adjacent, controls, rank):
    evidence = [Evidence(*v) for v in votes]
    expected = tail_probability(controls, strength(evidence))
    if not np.array_equal(expected, rank):
        raise ValueError("Unmatched control ranks")
    eligible = adjacent & ~protected & (agree(evidence).weight > 0)
    # Only connectivity is used here. Face indexing is identical to the origin.
    return supported_components(graph(mesh), eligible & (rank <= 0.15))


def check_branches(mesh, fields, key, method):
    """Reconstruct the choice of transition from the stored unassigned fits."""
    edges = graph(mesh)
    dual = fields[key + "__dual"]
    raw = fields[key + "__peaks"]
    if (
        raw.shape != (len(FIT), 3, len(mesh.points))
        or not np.isfinite(raw).all()
        or np.any(raw[:, 0] > raw[:, 1])
    ):
        raise ValueError("Invalid ordered profiles")
    votes = [assign(Peaks(*row, flags, flags), edges) for row, flags in zip(raw, dual, strict=True)]
    score = tail_probability(fields[key + "__controls"], strength(votes))
    adjacent = neighbours(edges, votes)
    if (
        not np.array_equal(np.stack([(v.shift, v.weight) for v in votes]), fields[key + "__votes"])
        or not np.array_equal(adjacent, fields[key + "__adjacent"])
        or not np.array_equal(score, fields[key + "__rank"])
    ):
        raise ValueError("Inconsistent transition choice")
    eligible = adjacent & ~fields[key + "__protected"] & (agree(votes).weight > 0)
    patch = supported_components(edges, eligible & (score <= 0.12))
    rule = "revisit" if method == "mixed" else method
    distinct = patch & candidates(
        rule, votes, dual, fields[key + "__old"], fields[key + "__parent"]
    )
    two = np.sum(dual & (np.stack([v.weight for v in votes]) > 0), axis=0) >= 2
    # Colour only successful fits. Distinguish accepted pairs from withheld pairs.
    layer = np.select([two & eligible & distinct, two, dual.any(0)], [3, 2, 1], default=0)
    return distinct, encode(layer, "u1")


def check_weak(mesh, fields, key):
    """Recompute the two-scale dispersion, signed patch rule and display layer."""
    edges = graph(mesh)
    raw = fields[key + "__votes"]
    sd, drift, sign = (
        fields[key + "__" + suffix] for suffix in ("spread", "sensitivity", "polarity")
    )
    shape = (len(FIT), len(mesh.points))
    if (
        raw.shape != (len(FIT), 2, len(mesh.points))
        or not np.isfinite(raw).all()
        or any(x.shape != shape or not np.isfinite(x).all() for x in (sd, drift, sign))
        or not np.isin(sign, (-1, 0, 1)).all()
        or not np.array_equal(sign != 0, raw[:, 1] > 0)
        or (sd < 0).any()
        or (drift < 0).any()
        or ((sign != 0) & ((sd >= 0.52) | (drift >= 0.33) | (np.abs(raw[:, 0]) >= 1.45))).any()
    ):
        raise ValueError("Invalid weak evidence")
    votes = [Evidence(*v) for v in raw]
    estimates = [Estimate(*row) for row in zip(votes, sd, drift, sign, strict=True)]
    spread = uncertainty(estimates)
    adjacent = neighbours(edges, votes)
    if not np.array_equal(spread, fields[key + "__uncertainty"]) or not np.array_equal(
        adjacent, fields[key + "__adjacent"]
    ):
        raise ValueError("Inconsistent weak support")
    ok = (agree(votes).weight > 0) & ~fields[key + "__protected"]
    distinct = coherent(edges, estimates, ok & adjacent & (spread <= 0.50))
    # Show dispersion even at withheld sites, only when a consensus exists.
    layer = np.select([~ok, spread > 0.50, spread > 0.30], [0, 2, 1], default=3)
    return distinct, encode(layer, "u1")


def check_interval(mesh, fields, key):
    """Replay the view-wise constraints and the separate area veto."""
    sites = fields[key + "__sites"]
    strong = fields[key + "__admitted"]
    fixed = fields[key + "__protected"]
    prior = fields[key + "__prior"]
    votes = [Evidence(*v) for v in fields[key + "__strong"]]
    lower, upper = unanimous.interval(votes, prior)
    use = sites & (unanimous.coverage(mesh, sites) >= 0.08)
    accepted = strong & ~fixed & (upper > lower)
    if (
        (sites & (strong | fixed)).any()
        or not np.array_equal(use, fields[key + "__use"])
        or not np.array_equal(fields[key + "__lower"], np.where(accepted, lower, 0))
        or not np.array_equal(fields[key + "__upper"], np.where(accepted, upper, 0))
        or not np.array_equal(
            fields[key + "__votes"][:, :, ~sites], fields[key + "__strong"][:, :, ~sites]
        )
    ):
        raise ValueError("Inconsistent view interval")
    layer = np.select([accepted, use, strong & ~fixed], [3, 1, 2], default=0)
    return accepted | use, encode(layer, "u1")


def check_patch(before, after, fields, key, rule):
    """Rebuild local decisions from archived votes, then check the exported motion."""
    if rule not in patch_risk.RULES:
        raise ValueError("Unexpected local rule")
    origin, start = (
        TriangleMesh(fields[key + "__" + k], before.triangles) for k in ("origin", "start")
    )
    state = patch_risk.Patch(
        (origin, start, before),
        *(fields[key + "__" + k] for k in ("votes", "admitted", "weak", "protected")),
    )
    decision = state.edit(rule)
    for name, value in (
        ("center", state.center),
        ("scatter", state.scatter),
        ("adjacent", state.support),
        ("lower", decision.lower),
        ("upper", decision.upper),
        ("allowed", decision.allowed),
        ("rollback", decision.rollback),
    ):
        if not np.array_equal(value, fields[key + "__" + name]):
            raise ValueError("Inconsistent local decision")
    # Earlier ancestors can only damp a proposed step, never widen its interval.
    patch_risk.verify(state, decision, fields[key + "__shell"])
    patch_risk.verify(state, decision, after.points - before.points, 1e-4)
    layer = np.select([decision.rollback, decision.direct, state.free], [1, 3, 2], default=0)
    return decision.allowed, encode(layer, "u1")


def paired_views(test, active, rule):
    """Identify the two contributing acquisitions for each direct veto."""
    locked = twin.lock(test, active, rule)
    contributing = np.zeros_like(active)
    ids = np.flatnonzero(locked)
    if len(ids):
        scores = test[:, ids, :2]
        top = np.argsort(scores, axis=0, kind="stable")[-2:]
        values = np.take_along_axis(scores, top, axis=0)
        direction = np.where(values[0] > 0, values.sum(0), 0).argmax(1)
        views = top[:, np.arange(len(ids)), direction]
        contributing[views, ids] = True
    if np.any(contributing & ~active) or not np.array_equal(contributing.sum(0), 2 * locked):
        raise ValueError("Unmatched paired veto")
    return contributing


def check_margin(
    before,
    after,
    fields,
    key,
    rule,
    markers=None,
    twin_mode=False,
    cross_mode=False,
    fusion_mode=False,
    hybrid_mode=False,
    consensus_mode=False,
):
    """Rebuild all grant decisions from the two archived slice-profile fits."""
    hybrid_mode = hybrid_mode or consensus_mode
    combined = consensus if consensus_mode else hybrid
    fusion_mode = fusion_mode or hybrid_mode
    cross_mode = cross_mode or fusion_mode
    twin_mode = twin_mode or cross_mode
    rules = (
        combined.RULES
        if hybrid_mode
        else fusion.RULES
        if fusion_mode
        else cross.RULES
        if cross_mode
        else twin.RULES
        if twin_mode
        else companion.RULES
    )
    if (twin_mode and markers is None) or rule not in (margins.RULES if markers is None else rules):
        raise ValueError("Unknown margin rule")
    origin = TriangleMesh(fields[key + "__origin"], before.triangles)
    refs = (origin, before)
    dual, fixed = fields[key + "__dual"], fields[key + "__protected"]
    profiles = fields[key + "__profiles"]
    if len(profiles) != len(FIT):
        raise ValueError("Missing original profiles")
    if markers is None:
        decision = margins.edit(refs, profiles, rule, fixed, dual)
        pair = margins.ambiguous(graph(origin), dual)
    else:
        extra = fields[key + "__extra"]
        thin = np.zeros_like(dual)
        score = extra[:, :, 0]
        if twin_mode:
            test = fields[key + "__test"]
            local_rule = "detail" if cross_mode else rule
            decision = twin.edit(refs, profiles, dual, extra, test, local_rule, fixed)
            if cross_mode:
                prior = decision
                info = cross.context(prior, fields[key + "__chart"], fields[key + "__axes"])
                if not np.array_equal(info, fields[key + "__context"]):
                    raise ValueError("Unmatched cross-sectional prediction")
                if fusion_mode:
                    model = fusion.Model(
                        refs,
                        profiles,
                        dual,
                        extra,
                        test,
                        fixed,
                        fields[key + "__chart"],
                        fields[key + "__axes"],
                    )
                    if not np.array_equal(
                        model.geometric, fields[key + "__geometric"]
                    ) or not np.array_equal(model.auxiliary, fields[key + "__auxiliary"]):
                        raise ValueError("Unmatched geometric or held-centre prediction")
                    decision = combined.edit(model, rule) if hybrid_mode else model.edit(rule)
                else:
                    decision = cross.edit(refs, prior, info, rule)
                    margins.verify(refs, prior, after.points - before.points, 1e-4)
            _, _, _, rival, active = twin.readings(profiles, dual, extra, fixed)
            thin = paired_views(test, active, local_rule)
            score = np.where(thin, twin.strength(test, active), score)
        else:
            decision = companion.edit(refs, profiles, dual, extra, rule, fixed)
            _, _, rival = companion.localize(profiles, extra, companion.RULES[rule])
        pair = companion.competing(graph(origin), dual, rival) | thin.any(0)
        direct = (dual | rival | thin) & ~fixed & ~decision.allowed
        marker = (before.points, direct, rival, score)
        markers.append((*marker, thin) if twin_mode else marker)
    votes = np.stack([(v.shift, v.weight) for v in decision.votes])
    for name, value in (
        ("votes", votes),
        ("adjacent", decision.adjacent),
        ("support", decision.support),
        ("lower", decision.lower),
        ("upper", decision.upper),
        ("allowed", decision.allowed),
    ):
        if not np.array_equal(value, fields[key + "__" + name]):
            raise ValueError("Inconsistent margin decision")
    margins.verify(refs, decision, fields[key + "__shell"])
    margins.verify(refs, decision, after.points - before.points, 1e-4)
    layer = np.select(
        [decision.allowed, pair & ~fixed, (votes[:, 1] > 0).any(0) & ~fixed],
        [3, 2, 1],
        default=0,
    )
    if hybrid_mode:
        layer = np.select(
            [model.edit("sharp").allowed, decision.allowed, prior.support], [3, 2, 1], default=0
        )
    elif fusion_mode:
        layer = np.select([decision.allowed, decision.support, prior.support], [3, 2, 1], default=0)
    elif cross_mode:
        _, sd, available, both, crossing = info.T
        used = (available > 0) & (sd < 0.36) & ((both + crossing) > 0)
        layer = np.select([used & (both * crossing > 0), used, prior.allowed], [3, 2, 1], default=0)
    return decision.allowed, encode(layer, "u1")


def corners(image, k):
    w, h, _ = image.shape
    return image.index_to_patient(
        np.array([[x - 0.5, y - 0.5, k] for x, y in ((0, 0), (w, 0), (w, h), (0, h))])
    )


def jump_point(before, after, spacing):
    """Largest midpoint-to-polyline change on this plane, for navigation only."""
    if before is None or after is None or np.array_equal(before, after):
        return None
    best = 1e-4
    point = None
    for source, target in ((before, after), (after, before)):
        # Drop identical segments before the all-pairs projection.
        unchanged = {row.tobytes() for row in target}
        ids = [i for i, row in enumerate(source) if row.tobytes() not in unchanged]
        start = target[:, 0] * spacing
        tangent = target[:, 1] * spacing - start
        norm = np.maximum(np.sum(tangent**2, axis=1), 1e-16)
        for offset in range(0, len(ids), 64):
            xy = source[ids[offset : offset + 64]].mean(axis=1)
            diff = xy[:, None] * spacing - start
            t = (np.sum(diff * tangent, axis=2) / norm).clip(0, 1)
            dist = np.linalg.norm(diff - t[:, :, None] * tangent, axis=2).min(axis=1)
            j = int(np.argmax(dist))
            if dist[j] > best:
                best, point = float(dist[j]), (xy[j] + 0.5).tolist()
    return [best, *point] if point is not None else None


def stack(key, image, models, navigation=False, profiles=False):
    w, h, depth = image.shape
    if not np.isfinite(image.data).all():
        raise ValueError("Invalid signal")
    low, high = np.percentile(image.data, [0.05, 99.98])
    if not np.isfinite([low, high]).all() or high <= low:
        raise ValueError("Unusable display contrast")
    roles = {"before": models[0], "after": models[1]}
    lines = {
        name: [dict(sections(parts[k], image, np.eye(4))) for k in CORE]
        for name, parts in roles.items()
    }
    pages = []
    for i in range(depth):
        if not any(i in cuts for layer in lines.values() for cuts in layer):
            continue
        pages.append(
            {
                "number": i + 1,
                "image": encode_image(image.data[:, :, i], low, high),
                "corners": corners(image, i).tolist(),
                **{
                    name: [encode(cuts[i] + 0.5) if i in cuts else "" for cuts in layer]
                    for name, layer in lines.items()
                },
            }
        )
        if navigation:
            pages[-1]["jumps"] = [
                jump_point(a.get(i), b.get(i), np.asarray(image.spacing[:2]))
                for a, b in zip(lines["before"], lines["after"], strict=True)
            ]
            if profiles:
                pages[-1]["traces"] = [
                    trace(image, i, spot, a.get(i), b.get(i))
                    for spot, a, b in zip(
                        pages[-1]["jumps"], lines["before"], lines["after"], strict=True
                    )
                ]
    if not pages:
        raise ValueError("No intersections in the acquired stack")
    i = pages[len(pages) // 2]["number"] - 1
    pixels = np.clip((image.data[:, :, i].T.astype(float) - low) / (high - low), 0, 1)
    return {
        "name": NAMES[key],
        "role": "fit" if key in FIT else "audit",
        "w": w,
        "h": h,
        "depth": depth,
        "sx": image.spacing[0],
        "sy": image.spacing[1],
        "slices": pages,
    }, (i, pixels.astype("f"), (corners(image, i) / 1000).tolist())


def rejected_sites(group, image, thickness, view, markers):
    """Index one directly vetoed vertex per displayed plane and part in a fit view."""
    pages = {page["number"] - 1: page for page in group["slices"]}
    sites = []
    for part, (xyz, direct, rival, score, *layers) in enumerate(markers):
        thin = layers[0] if layers else np.zeros_like(direct)
        ids = np.flatnonzero(direct[view])
        if not len(ids):
            continue
        q = image.patient_to_index(xyz[ids])
        plane = np.rint(q[:, 2]).astype(int)
        if (np.abs(q[:, 2] - plane) * image.spacing[2] > thickness / 2 + 1e-6).any():
            raise ValueError("Veto marker outside observed slab")
        # Prefer the new opposing-transition veto, then its largest signed score.
        order = np.lexsort((-score[view, ids], ~rival[view, ids], ~thin[view, ids]))
        seen = set()
        for j in order:
            k = int(plane[j])
            if k in seen or k not in pages or not pages[k]["after"][part]:
                continue
            xy = q[j, :2] + 0.5
            if np.any(xy < 0) or np.any(xy > image.shape[:2]):
                raise ValueError("Projection outside image")
            sites.append(
                {
                    "part": part,
                    "slice": k + 1,
                    "vertex": int(ids[j]),
                    "xy": xy.tolist(),
                    "extra": bool(rival[view, ids[j]]),
                    **(
                        {
                            "thin": bool(thin[view, ids[j]]),
                            "sources": np.flatnonzero(thin[:, ids[j]]).tolist(),
                        }
                        if layers
                        else {}
                    ),
                }
            )
            seen.add(k)
    return sorted(sites, key=lambda v: (not v.get("thin"), not v["extra"]))


def run(manifest, volumes, base, out):
    data, table, models = frozen(manifest, base, out)
    sources = {}
    parts, stacks, cards, links = [], [], [], []
    markers = []
    with np.load(out / "fields.npz", allow_pickle=False) as masks:
        for k in CORE:
            a, b = [m[k] for m in models]
            allowed = masks[k + "__allowed"]
            votes = masks[k + "__votes"]
            protected = masks[k + "__protected"]
            adjacent = masks[k + "__adjacent"] if "guard" in data else None
            distinct = None
            transitions = None
            if data.get("method") in ("rank", "rank-short"):
                distinct = check_controls(
                    a, votes, protected, adjacent, masks[k + "__controls"], masks[k + "__rank"]
                )
            elif data.get("method") in ("extend", "revisit", "mixed"):
                distinct, transitions = check_branches(a, masks, k, data["method"])
            elif data.get("method") in ("stable", "short"):
                distinct, transitions = check_weak(a, masks, k)
            elif data.get("method") == "unanimous":
                distinct, transitions = check_interval(a, masks, k)
            elif data.get("method") == "patch":
                distinct, transitions = check_patch(a, b, masks, k, data["rule"])
            elif data.get("method") == "margin":
                distinct, transitions = check_margin(a, b, masks, k, data["rule"])
            elif data.get("method") in (
                "companion",
                "twin",
                "cross",
                "fusion",
                "hybrid",
                "consensus",
            ):
                distinct, transitions = check_margin(
                    a,
                    b,
                    masks,
                    k,
                    data["rule"],
                    markers,
                    data["method"] == "twin",
                    data["method"] == "cross",
                    data["method"] == "fusion",
                    data["method"] == "hybrid",
                    data["method"] == "consensus",
                )
            support = support_map(votes, protected, allowed, adjacent, distinct)
            if not np.array_equal(a.points[~allowed], b.points[~allowed]):
                raise ValueError("Changed locked vertex")
            parts.append(
                {
                    "name": table.by_key(k).name_es
                    + (" · parcial" if data["decisions"][k]["clipped"] else ""),
                    "kind": "disc" if k.startswith("intervertebral_disc_") else "bone",
                    "before": encode(a.points),
                    "after": encode(b.points),
                    "tri": encode(a.triangles, "<u4"),
                    "allowed": encode(allowed, "u1"),
                    "support": encode(support, "u1"),
                    "transitions": transitions,
                }
            )
    files = {"model.glb": sealed(out / "model.glb")}
    for k in FIT + TEST:
        sources[k] = sealed(volumes / (k + ".nii.gz"))
        _, local = registered(manifest, volumes, [k])
        group, (i, pixels, position) = stack(
            k,
            local[k][0],
            models,
            data.get("method")
            in (
                "stable",
                "short",
                "unanimous",
                "patch",
                "margin",
                "companion",
                "twin",
                "cross",
                "fusion",
                "hybrid",
                "consensus",
            ),
            data.get("method")
            in ("margin", "companion", "twin", "cross", "fusion", "hybrid", "consensus"),
        )
        if data.get("method") in ("companion", "twin", "cross", "fusion", "hybrid", "consensus"):
            image, thickness = local[k]
            group["thickness"] = float(thickness)
            group["sites"] = (
                rejected_sites(group, image, thickness, FIT.index(k), markers) if k in FIT else []
            )
        stacks.append(group)
        if k in ("source", "cross", "ax4"):
            name = f"card{len(cards)}.npy"
            with (out / name).open("xb") as f:
                np.save(f, pixels, allow_pickle=False)
            files[name] = write_sidecar(out / name)
            links.append({"series": k, "slice": i + 1})
            cards.append(position)
    if data.get("method") in (
        "margin",
        "companion",
        "twin",
        "cross",
        "fusion",
        "hybrid",
        "consensus",
    ) and data["acquisitions"] != {k: sources[k] for k in FIT}:
        raise ValueError("Changed original acquisitions")
    files["plan.json"] = put(
        out / "plan.json",
        {
            "studio": {
                "layout": "groups",
                "material": "atlas",
                "frame_percent": 119,
                "slices": len(cards),
                "views": ["anterior", "posterior", "left", "superior"],
                "looks": [],
            },
            "cards": cards,
            "projection": False,
            "slice_only": False,
            "notice": [
                "Experimental illustration. Estimated contours and levels. No diagnostic use.",
                "Ilustración experimental. Contornos y niveles estimados. Sin uso diagnóstico.",
            ],
        },
    )
    template = (HERE / "review.html").read_text()
    if template.count("/*DATA*/") != 1:
        raise ValueError("Invalid template")
    method = data.get("method")
    cap = {
        "rank": CAP,
        "rank-short": 0.12,
        "stable": WEAK_CAP,
        "short": 0.12,
        "unanimous": WEAK_CAP,
        "patch": patch_risk.CAP,
        "margin": margins.CAP,
        "companion": companion.CAP,
        "twin": twin.CAP,
        "cross": cross.CAP,
        "fusion": fusion.CAP,
        "hybrid": hybrid.CAP,
        "consensus": consensus.CAP,
    }.get(method)
    if method in ("extend", "revisit", "mixed"):
        cap = BRANCH_CAP
    related = {}
    if method in ("cross", "fusion", "hybrid", "consensus"):
        import fusion_build
        import weave_build

        companion_dir = out.parent / (
            "fusion-16" if method in ("fusion", "hybrid", "consensus") else "weave-15"
        )
        if companion_dir.is_dir():
            side = (
                fusion_build if method in ("fusion", "hybrid", "consensus") else weave_build
            ).check(companion_dir)
            if side["parent"] == data["parent"] and all(
                sources[k] == v for k, v in side["inputs"].items()
            ):
                related["interpolation"] = True
    payload = json.dumps(
        {"parts": parts, "stacks": stacks, "method": method, "editCap": cap, **related},
        separators=(",", ":"),
        allow_nan=False,
    )
    with (out / "review.html").open("x") as f:
        f.write(template.replace("/*DATA*/", payload.replace("<", r"\u003c")))
    files["review.html"] = write_sidecar(out / "review.html")
    files["frozen.json"] = sealed(out / "frozen.json")
    files["scene-inputs.json"] = put(
        out / "scene-inputs.json",
        {
            "files": files,
            "cards": links,
            "sources": sources,
            "names": {k: table.by_key(k).name_es for k in CORE},
            "exporter": sha256_file(LAB.parents[1] / "studio/scene_export.py"),
        },
    )
    with (out / "scene-inputs.sha256").open("x") as f:
        for name, digest in files.items():
            f.write(f"{digest}  {name}\n")


def seal(out):
    private_output(out)
    meta = document(out / "scene-inputs.json")
    if (
        not (out / "checked").is_file()
        or (out / "checked").is_symlink()
        or meta["exporter"] != sha256_file(LAB.parents[1] / "studio/scene_export.py")
        or any(sealed(out / k) != v for k, v in meta["files"].items())
        or (out / "scene.blend").stat().st_size == 0
    ):
        raise ValueError("Missing studio readback or changed inputs")
    scene_digest = sealed(out / "scene.blend")
    info = document(out / "audit.json")
    if info["frozen"] != sealed(out / "frozen.json") or meta["sources"] != {
        k: v["hash"] for k, v in info["series"].items()
    }:
        raise ValueError("Recheck frozen inputs")
    frozen_data = document(out / "frozen.json")
    if any(sealed(out / k) != v for k, v in frozen_data["files"].items()):
        raise ValueError("Changed mesh")
    with (out / "informe.html").open("x") as f:
        f.write(report(info, frozen_data, meta["names"], NAMES))
    put(
        out / "checked.json",
        {
            "blender_reopened": True,
            "source": frozen_data["inputs"]["source"],
            "checks": {"passed": frozen_data["final_contacts"]["passed"]},
            "inputs": {
                **frozen_data["files"],
                **meta["files"],
                "scene-inputs.json": sealed(out / "scene-inputs.json"),
                "scene.blend": scene_digest,
                "informe.html": write_sidecar(out / "informe.html"),
                "audit.json": sealed(out / "audit.json"),
            },
        },
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    build = sub.add_parser("build")
    for name in ("manifest", "volumes", "base", "out"):
        build.add_argument(name, type=Path)
    sub.add_parser("seal").add_argument("out", type=Path)
    args = vars(parser.parse_args())
    (run if args.pop("operation") == "build" else seal)(**args)
