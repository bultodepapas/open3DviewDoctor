"""The only route from a frozen visual request to bounded, evaluated surface corrections."""

import json
import sys
from collections import defaultdict

import numpy as np
from first11 import (
    check,
    copy_cards,
    folder,
    put,
    read,
    save,
    score,
    verified,
    verify_sidecar,
    volume,
)

# isort: split
from choose10 import differences
from fit9 import LIMIT, clearance, constrain, guidance
from support_map import aggregate, observe, surface_data

from trasluz.core.hashing import sha256_file, write_sidecar


def strict_object(rows):
    data = dict(rows)
    if len(data) != len(rows):
        raise ValueError("Duplicate review key")
    return data


def validate_review(req, digest, doc):
    if req.get("state") != "PAUSED_FOR_VISUAL_REVIEW" or req.get("version") != 11:
        raise ValueError("Expected a pending V11 request")
    if (
        set(doc) != {"request", "views", "challenge", "falsifier", "parts"}
        or doc["request"] != digest
    ):
        raise ValueError("Wrong review envelope")
    if not isinstance(doc["parts"], dict) or set(doc["parts"]) != set(req["targets"]):
        raise ValueError("Every target needs an explicit decision")
    if not isinstance(doc["views"], dict) or set(doc["views"]) != set(req["sheets"]):
        raise ValueError("Every sheet needs an observation")
    text = [doc["challenge"], doc["falsifier"], *doc["views"].values()]
    seen = {k for s in req["sheets"].values() for r in s["samples"] for k in r["parts"]}
    for k, row in doc["parts"].items():
        if set(row) != {"action", "reason"} or row["action"] not in ("keep", "repeat", "cross"):
            raise ValueError("Unknown action or extra parameters")
        if k not in seen and row["action"] != "keep":
            raise ValueError("An unseen part must remain fixed")
        text.append(row["reason"])
    if not all(isinstance(t, str) and 12 <= len(t.strip()) <= 1800 for t in text):
        raise ValueError("Brief written evidence is required")


def authorize(out, req):
    path = out / "review.json"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 120000:
        raise ValueError("PAUSED. A local visual review is required")
    before = sha256_file(path)
    doc = json.loads(path.read_text(), object_pairs_hook=strict_object)
    validate_review(req, verify_sidecar(out / "request.json"), doc)
    if path.with_name("review.json.sha256").exists():
        bound = verify_sidecar(path)
    else:
        bound = write_sidecar(path)
    if before != bound:
        raise ValueError("Review changed")
    return doc, bound


def evidence(rows):
    """A repeated contrast can authorize a small trial. It never becomes a second angle."""
    d = np.stack([v for _, v, _ in rows])
    valid = np.isfinite(d)
    lo = np.min(np.where(valid, d, np.inf), axis=0)
    hi = np.max(np.where(valid, d, -np.inf), axis=0)
    code, _ = aggregate(rows)
    bad = ((lo < 0) & (hi > 0)) | ((hi - lo) > 0.45) | (code == 3)
    paired = np.zeros(d.shape[1], bool)
    for i, (name, _, axis) in enumerate(rows):
        for j, (other, _, axis2) in enumerate(rows[:i]):
            # Same orientation and same contrast, including oblique sub-stacks, cannot vote twice.
            if (
                name != other
                and abs(axis @ axis2) > 0.766
                and name.split("/")[-1] != other.split("/")[-1]
            ):
                paired |= valid[i] & valid[j]
    cross = (code == 2) & ~bad
    repeat = paired & ~bad & ~cross
    target = np.zeros_like(lo)
    keep = cross | repeat
    target[keep] = 0.5 * (lo[keep] + hi[keep])
    return target, cross, repeat, bad


def proposals(first, origin, evidence_rows, source, actions):
    models = {tag: {} for tag in ("v8", "cross", "gentle", "local")}
    stats = {}
    start = 0
    for k in actions:
        mesh = first[k]
        stop = start + len(mesh.points)
        local = [(name, delta[start:stop], axis) for name, delta, axis in evidence_rows]
        start = stop
        target, cross, repeat, bad = evidence(local)
        action = actions[k]["action"]
        d = {
            "action": action,
            "cross": int(cross.sum()),
            "repeat": int(repeat.sum()),
            "conflict": int(bad.sum()),
            "trials": {},
        }
        stats[k] = d
        models["v8"][k] = mesh
        if action == "keep" or not (cross.any() or (action == "repeat" and repeat.any())):
            continue
        gap = clearance(k, first)
        u = source.patient_to_index(mesh.points)
        endcap = np.min(np.minimum(u, np.array(source.shape) - 1 - u), axis=1) < 1
        # Never spend the cumulative 0.16 mm budget twice. Ignore cap and close neighbours.
        budget = np.maximum(0, LIMIT - np.linalg.norm(mesh.points - origin[k].points, axis=1))
        veto = bad | endcap | (gap <= 0.6) | (budget <= 1e-6)
        d["pinned"] = int(veto.sum())
        for name, gain in [("cross", 1.0), ("gentle", 0.5), ("local", 1.0)]:
            if action == "cross" and name == "local":
                continue
            permitted = cross.copy()
            if action == "repeat" and name != "cross":
                permitted |= repeat
            weight = np.where(cross, 1.0, 0.4) * permitted
            pinned = ~permitted | veto
            if pinned.all():
                continue
            normals, guard, q = guidance(mesh, np.stack([target, weight, pinned, gap]))
            # Only supported vertices may move, and only toward the measured residual.
            max_step = np.minimum(np.minimum(budget, abs(target) * 0.55), 0.12)
            delta = np.where(q * target > 0, np.clip(gain * q, -max_step, max_step), 0)
            candidate, meta = constrain(mesh, delta, guard, normals)
            moved = np.linalg.norm(candidate.points - mesh.points, axis=1)
            if np.any(moved[pinned] > 1e-9) or np.any(moved > budget + 1e-8):
                raise ValueError("Local pin or total budget violated")
            if meta["moved"] < 1 or meta["roughness_pct"] > 4:
                continue
            if any(
                k in ms and np.allclose(ms[k].points, candidate.points, atol=1e-7, rtol=0)
                for ms in models.values()
            ):
                continue
            models[name][k] = candidate
            d["trials"][name] = meta
    return models, stats


def choose(training, reg, k, info):
    """Use development-only, matched centre and two depth measurements."""
    scores = {}
    best = 0.0
    choice = "v8"
    for tag, meta in info["trials"].items():
        changes = differences(training, k, tag)
        groups = defaultdict(list)
        for sid, values in changes.items():
            r = reg["stacks"][sid]
            groups[(r["orientation"], r["seq"])].append(values)
        if len(groups) < 2:
            continue
        a = np.stack([np.mean(v, axis=0) for v in groups.values()])
        w = a @ np.array([0.6, 0.2, 0.2])
        value = 0.75 * w.mean() + 0.25 * w.min() - 0.2 * meta["mean_mm"]
        allowed = bool(
            np.isfinite(a).all()
            and a[:, 0].mean() > 0
            and a.mean() > 0
            and w.min() >= -0.05
            and np.count_nonzero(w > 0) >= 2
            and value > 0.002
        )
        scores[tag] = {"score": float(value), "eligible": allowed, "changes": changes}
        if allowed and value > best:
            choice = tag
            best = value
    return {"choice": "keep" if choice == "v8" else choice, "trials": scores}


def correct(out):
    req, source = check(out)
    doc, bound = authorize(out, req)
    if (out / "candidate.npz").exists():
        raise FileExistsError("Frozen candidate")
    first = read(out / "baseline.npz")
    origin = read(source / "baseline.npz")
    reg = verified(out / "registration.json")
    home = volume(source, reg["home"], 0)
    keys = req["targets"]
    vertices = np.vstack([first[k].points for k in keys])
    normals = np.vstack([surface_data(first[k])[0] for k in keys])
    rows = []
    info = {}
    for sid in req["policy"]["review"]:
        r = reg["stacks"][sid]
        im = volume(source, sid, 0)
        offsets, axis, detail = observe(im, np.array(r["matrix"]), vertices, normals)
        rows.append((r["orientation"] + "/" + r["seq"], offsets, axis))
        info[sid] = detail
    actions = {k: doc["parts"][k] for k in keys}
    models, meta = proposals(first, origin, rows, home, actions)
    training = score(source, reg, req["policy"]["review"], models, 0)
    result = dict(first)
    decisions = {}
    for k in keys:
        row = choose(training, reg, k, meta[k])
        decisions[k] = row
        if row["choice"] != "keep":
            result[k] = models[row["choice"]][k]
    if verify_sidecar(out / "review.json") != bound:
        raise ValueError("Changed review")
    frozen = save(out / "candidate.npz", result)
    put(
        out / "pass2.json",
        {
            "state": "FROZEN_BEFORE_AUDIT",
            "first": req["mesh"],
            "review": bound,
            "request": verify_sidecar(out / "request.json"),
            "second": frozen,
            "views": info,
            "parts": meta,
            "decisions": decisions,
            "training": training,
        },
    )
    print("FROZEN", {k: v["choice"] for k, v in decisions.items()}, flush=True)


def audit(out):
    req, source = check(out)
    data = verified(out / "pass2.json")
    if (
        data["state"] != "FROZEN_BEFORE_AUDIT"
        or data["first"] != req["mesh"]
        or any(
            data[key] != verify_sidecar(out / name)
            for key, name in (
                ("second", "candidate.npz"),
                ("request", "request.json"),
                ("review", "review.json"),
            )
        )
    ):
        raise ValueError("Inconsistent frozen assembly")
    if (out / "audit.json").exists():
        raise FileExistsError("Existing audit")
    first = read(out / "baseline.npz")
    final = read(out / "candidate.npz")
    other = read(source / "candidate.npz")
    models = {
        tag: {k: ms[k] for k in req["targets"]}
        for tag, ms in (("v8", first), ("second", final), ("v10", other))
    }
    reg = verified(out / "registration.json")
    rows = score(source, reg, req["policy"]["review"] + req["policy"]["reserve"], models, 1)
    result = {}
    for k in req["targets"]:
        delta = differences(rows, k, "second")
        against = differences(rows, k, "second", "v10")
        margins = []
        for sid, batch in rows.items():
            if k not in batch:
                continue
            if set(batch[k]["slices"]) & set(
                data["training"].get(sid, {}).get(k, {}).get("slices", [])
            ):
                raise ValueError("Slice leakage")
            margins.extend(r[0] for r in batch[k]["values"]["second"])
        motion = np.linalg.norm(final[k].points - first[k].points, axis=1)
        changed = bool(np.any(motion > 1e-7))
        if changed != (data["decisions"][k]["choice"] != "keep"):
            raise ValueError("Decision replay failed")
        supported = len(delta) >= 2 and min(margins) > 0 and all(min(v) > 0 for v in delta.values())
        result[k] = {
            "decision": ("check" if supported else "hold") if changed else "unchanged",
            "delta": delta,
            "vs_v10": against,
            "max_mm": float(motion.max()),
            "moved": int((motion > 1e-5).sum()),
            "worst_margin": min(margins, default=None),
        }
    for k, m in first.items():
        if not np.array_equal(m.triangles, final[k].triangles) or (
            k not in result and not np.array_equal(m.points, final[k].points)
        ):
            raise ValueError("Unexpected context or topology change")
    copy_cards(source, out)
    put(
        out / "audit.json",
        {
            "state": "RETROSPECTIVE_REVIEW_ONLY",
            "parent": verify_sidecar(out / "pass2.json"),
            "validation": rows,
            "parts": result,
        },
    )
    print(
        "AUDIT",
        [(k, r["decision"]) for k, r in result.items() if r["decision"] != "unchanged"],
        flush=True,
    )


if __name__ == "__main__":
    {"correct": correct, "audit": audit}[sys.argv[1]](folder(sys.argv[2]))
