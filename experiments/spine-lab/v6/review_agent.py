"""Read-only tools for local agents. Return a compact JSON answer for one explicit task."""

import argparse
import json
from pathlib import Path

import numpy as np
from bench_prompts import oracle
from stage6 import verified, verify_sidecar

HERE = Path(__file__).resolve().parent


def coverage(planes, point):
    answer = {}
    for index, row in enumerate(planes, 1):
        a = np.array(row["matrix"])
        u, v, k = np.linalg.solve(a[:3, :3], point - a[:3, 3])
        w, h = row["size"]
        family = "axial" if row["key"].startswith("ax") else row["key"]
        answer.setdefault(family, {"status": "outside_field"})
        if not (-0.5 <= u < w - 0.5 and -0.5 <= v < h - 0.5):
            continue
        d = float(abs(k) * np.linalg.norm(a[:3, 2]))
        if d >= answer[family].get("plane_distance_mm", float("inf")):
            continue
        answer[family] = {"series": row["key"], "plane_distance_mm": d, "status": "gap"}
        if d <= row["thickness"] / 2 + 1e-5:
            answer[family].update(
                status="covered", plane=index, pixel_zero_based=[float(u), float(v)]
            )
    return answer


def vertex(out, key, idx):
    support = verified(out / "support.json")
    distance = verified(out / "distances.json")
    digest = verify_sidecar(out / "v5.npz")
    if key not in support["parts"] or key not in distance["parts"]:
        raise ValueError("Unknown structure")
    if (
        not digest == support["model_sha256"] == distance["inputs"]["new"]
        or verify_sidecar(out / "v4.npz") != distance["inputs"]["old"]
    ):
        raise ValueError("Incompatible geometry")
    if (
        verify_sidecar(out / "distances.npz") != distance["field_sha256"]
        or verify_sidecar(out / "support.npz") != support["support_sha256"]
    ):
        raise ValueError("Stale annotations")
    with (
        np.load(out / "v5.npz", allow_pickle=False) as v,
        np.load(out / "support.npz", allow_pickle=False) as s,
        np.load(out / "distances.npz", allow_pickle=False) as d,
    ):
        gaps = d[key]
        if idx is None:
            idx = int(gaps.argmax())
        if not 0 <= idx < len(gaps):
            raise ValueError("Invalid vertex ID")
        point = v[key + "__v"][idx]
        code = int(s[key][idx])
        return {
            "part": key,
            "vertex": idx,
            "gap_to_previous_mm": float(gaps[idx]),
            "evidence": support["classes"][code],
            "signed_edge_offset_mm": float(s[key + "__shift"][idx]) if code == 2 else None,
            "coverage": coverage(verified(out / "planes.json"), point),
        }


def calibrated(grid, planes):
    """Recheck the measurements even if a preflight file exists."""
    return (
        bool(planes)
        and grid["planes"] == len(planes)
        and all(0 <= grid[k] <= 0.0002 for k in ("max_card_mm", "max_vertex_mm"))
    )


def matched(series, tags, poses, indices):
    """The stress scorer uses a single plane list per part for all poses and meshes."""
    if not series.get("parts") or not poses:
        return False
    for part in series["parts"].values():
        ids = part["planes_zero_based"]
        if not ids or len(set(ids)) != len(ids) or not set(ids).issubset(indices):
            return False
        metrics = part["metrics"]
        if set(metrics) != set(tags) or any(len(m) != len(poses) for m in metrics.values()):
            return False
    return True


def review(out):
    frozen = verified(out / "frozen.json")["inputs"]
    scene = verified(out / "preflight.json")
    health = verified(out / "quality.json")
    stress = verified(out / "stress.json")
    if not frozen == stress["inputs"] == scene["inputs"] or any(
        verify_sidecar(out / (tag + ".npz")) != v for tag, v in frozen.items()
    ):
        raise ValueError("Audit digests disagree")
    planes = verified(out / "planes.json")
    support = verified(out / "support.json")
    if support["model_sha256"] != frozen["v5"] or set(health) != set(frozen):
        raise ValueError("Unexpected baseline or candidates")
    expected = {"stir"} | {r["key"] for r in planes if r["key"].startswith("ax")}
    calibration_ok = calibrated(scene["grid"], planes)
    overlap = sorted(expected.intersection(support["views"]))
    missing = [
        name
        for name in sorted(expected)
        if not matched(
            stress["series"].get(name, {}),
            frozen,
            stress["poses_lps_mm"],
            {r["k"] - 1 for r in planes if r["key"] == name},
        )
    ]
    records = {}
    for tag, v in health.items():
        if tag in ["v4", "v5"]:
            continue
        nominal = []
        minimum = []
        offset = []
        deficits = [name + " unmatched planes or poses" for name in missing]
        deficits.extend(name + " also used for fitting" for name in overlap)
        if not calibration_ok:
            deficits.append("Invalid calibration")
        for name in sorted(expected):
            row = stress["series"].get(name, {}).get("summary", {}).get(tag)
            if not row:
                deficits.append(name + " missing")
                continue
            low = row["delta_vs_v5"]["low"] * 100
            ctr = row["advantage"]["low"] * 100
            nominal.append(row["delta_vs_v5"]["nominal"] * 100)
            minimum.append(low)
            offset.append(ctr)
            if low <= 0:
                deficits.append(name + " gain unstable or absent")
            if ctr <= 0:
                deficits.append(name + " offset control not beaten throughout")
        facts = {
            "topology_ok": v["topology_ok"] and v["motion"]["passed"] and not v["shared_voxels"],
            "intersections": int(not scene["contacts"][tag]["passed"]),
            "digest_ok": True,
            "calibrated": calibration_ok,
            "motion_max_mm": v["motion"]["max_mm"],
            "matched_planes": not missing,
            "partial": not any(n.startswith("ax") for n in expected),
            "required_series": len(expected),
            "fitting_overlap": bool(overlap),
            "nominal_delta_pp": nominal,
            "min_delta_pp": minimum,
            "min_margin_over_offset_pp": offset,
        }
        records[tag] = {"action": oracle(facts), "issues": deficits, "checks": facts}
    return {
        "scope": "Disc contrasts only. Aggregated by accepted series. Check local coverage separately before any edits.",
        "series": sorted(expected),
        "candidates": records,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    modes = p.add_subparsers(dest="command", required=True)
    modes.add_parser("triage")
    point = modes.add_parser("vertex")
    point.add_argument("mesh")
    point.add_argument("--id", type=int)
    skill = modes.add_parser("skill")
    skill.add_argument(
        "name", choices=sorted(f.name for f in (HERE / "skills").iterdir() if f.is_dir())
    )
    args = p.parse_args()
    if args.command == "vertex":
        result = vertex(args.out, args.mesh, args.id)
    elif args.command == "skill":
        result = {"text": (HERE / "skills" / args.name / "SKILL.md").read_text()}
    else:
        result = review(args.out)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
