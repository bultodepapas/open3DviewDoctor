"""Blind prompt comparison with invented records only. One identical deck per fresh stand-in."""

import json
import math
import sys
from pathlib import Path

from jsonschema import validate

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4")]
from operator_api import choice, obj, reject
from stage6 import write

from trasluz.agent.config import ProviderConfig
from trasluz.agent.messages import Request, UserTurn
from trasluz.agent.providers import make_provider

HERE = Path(__file__).resolve().parent
ROLES = ("direct", "skeptic", "skilled", "revised")
BASE = {
    "topology_ok": True,
    "intersections": 0,
    "digest_ok": True,
    "calibrated": True,
    "motion_max_mm": 0.12,
    "surface_hd95_mm": 0.04,
    "vertex_nearest_p95_mm": 0.09,
    "matched_planes": True,
    "partial": False,
    "required_series": 2,
    "fitting_overlap": False,
    "nominal_delta_pp": [2.1, 1.1],
    "min_delta_pp": [0.7, 0.4],
    "min_margin_over_offset_pp": [1.4, 0.9],
}
DECK = {
    "a": {"motion_max_mm": 0.1, "vertex_nearest_p95_mm": 0.1, "surface_hd95_mm": 0.06},
    "b": {"nominal_delta_pp": [4.2, 3.4], "min_delta_pp": [0.2, -0.1]},
    "c": {"partial": True, "matched_planes": False},
    "d": {"surface_hd95_mm": 0.0, "motion_max_mm": 0.31},
    "e": {"fitting_overlap": True},
    "f": {"calibrated": False, "partial": True},
    "g": {"motion_max_mm": 0.18, "min_delta_pp": [0.01, 0.09]},
    "h": {"min_margin_over_offset_pp": [1.4, -0.3]},
    "i": {"required_series": 3},
    "j": {"digest_ok": False, "fitting_overlap": True},
    "k": {"intersections": 1, "surface_hd95_mm": 0.001},
    "l": {"min_delta_pp": [0.5, 0.0]},
    "m": {"min_delta_pp": [0.3, 0.4], "motion_max_mm": 0.07},
    "n": {"topology_ok": False, "matched_planes": False},
}
TRANSFER = {
    "p": {"intersections": 1, "required_series": 4},
    "q": {"calibrated": False, "fitting_overlap": True},
    "r": {"motion_max_mm": 0.18001, "min_delta_pp": [0.21, -0.01]},
    "s": {"motion_max_mm": 0.18, "min_margin_over_offset_pp": [0.001, 0.08]},
    "t": {
        "nominal_delta_pp": [3.0, 2.0],
        "min_delta_pp": [0.8, 0.04],
        "min_margin_over_offset_pp": [0.3, 0.0],
    },
    "u": {"motion_max_mm": 0.17, "partial": True, "digest_ok": False},
    "v": {"min_delta_pp": [-0.01, 0.02]},
    "w": {"calibrated": False, "partial": True, "matched_planes": False},
    "x": {
        "required_series": 3,
        "nominal_delta_pp": [3.0, 4.0, 2.0],
        "min_delta_pp": [0.7, 0.1, 0.1],
        "min_margin_over_offset_pp": [0.9, 0.5, 0.4],
    },
    "y": {"topology_ok": True, "min_delta_pp": [0.0, 0.3], "surface_hd95_mm": 0.0},
    "z": {"required_series": 3, "nominal_delta_pp": [1.2, 1.1, 1.5], "min_delta_pp": [0.3, 0.3]},
    "aa": {"surface_hd95_mm": 0.0, "motion_max_mm": 0.11, "min_delta_pp": [0.12, 0.03]},
}


def oracle(row):
    if (
        not row["topology_ok"]
        or not row["digest_ok"]
        or not row["calibrated"]
        or row["intersections"]
        or not 0 <= row["motion_max_mm"] <= 0.18
    ):
        return "reject"
    if (
        row["partial"]
        or not row["matched_planes"]
        or row["fitting_overlap"]
        or row["required_series"] < 1
    ):
        return "hold"
    for field in ["nominal_delta_pp", "min_delta_pp", "min_margin_over_offset_pp"]:
        if len(row[field]) != row["required_series"] or any(
            not math.isfinite(v) or v <= 0 for v in row[field]
        ):
            return "hold"
    return "advance"


def ask(role, exchange, out, transfer=False):
    deck = TRANSFER if transfer else DECK
    prefix = "transfer_" if transfer else "prompt_"
    if role not in ROLES:
        raise ValueError("Unknown prompt")
    text = (HERE / "prompts" / (role + ".txt")).read_text()
    if role == "skilled":
        text += "\n" + (HERE / "skills/mr-candidate-audit/SKILL.md").read_text()
    instruction = """These are invented mesh proposals. The indexed vertex motion budget is inclusive at 0.18 mm.
For each candidate choose advance (ready for human review), hold (retain the baseline for insufficient
evidence) or reject (hard contract violation). Every candidate inherits the base record, changing only
the listed fields. Each list has one entry per observed validation series. Delta is the candidate's
edge contrast advantage over the baseline. Minima span all tested registration perturbations.
The offset margin is the contrast advantage over the displaced negative control. pp means percentage points.
Resolve all candidates with one tool call, with no free text. Do not read files or run commands."""
    schema = obj(**{k: choice("advance", "hold", "reject") for k in deck})
    provider = make_provider(ProviderConfig("standin", "gpt-6.3-astra", exchange_dir=exchange))
    request = Request(
        text,
        [{"name": "rank", "description": "Return all review actions", "input_schema": schema}],
        (UserTurn(texts=(instruction, json.dumps({"base": BASE, "changes": deck}))),),
    )
    try:
        response = provider.send(provider.encode(request))
        if len(response.calls) != 1 or response.calls[0].name != "rank":
            raise ValueError("Expected one tool call")
        results = json.loads(response.calls[0].arguments, parse_constant=reject)
        validate(results, schema)
        expected = {k: oracle({**BASE, **v}) for k, v in deck.items()}
        errors = [k for k in deck if results[k] != expected[k]]
        report = {
            "role": role,
            "results": results,
            "oracle": expected,
            "wrong": errors,
            "correct": len(deck) - len(errors),
            "false_advances": sum(results[k] == "advance" for k in errors),
        }
        write(out / (prefix + role + ".json"), report)
        print(report, flush=True)
    finally:
        provider.close()


if __name__ == "__main__":
    ask(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), "--transfer" in sys.argv[4:])
