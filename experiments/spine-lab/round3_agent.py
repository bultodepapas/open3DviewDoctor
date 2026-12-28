"""Two local tool calls for the contour fitting experiment, with no scan or raw data."""

import argparse
import json
from pathlib import Path

from jsonschema import validate
from operator_api import choice, obj, reject

from trasluz.agent.config import ProviderConfig
from trasluz.agent.messages import Request, UserTurn
from trasluz.agent.providers import make_provider

TRIALS = ("guarded", "balanced", "focused")
RECIPES = {
    "guarded": {"grid": 3.5, "spring": 0.26, "tether": 0.18, "limit": 0.38},
    "balanced": {"grid": 3.0, "spring": 0.14, "tether": 0.12, "limit": 0.55},
    "focused": {"grid": 2.5, "spring": 0.085, "tether": 0.09, "limit": 0.65},
}
SETTINGS = obj(
    axial_weight={"type": "number", "minimum": 0.7, "maximum": 2.0},
    disc_weight={"type": "number", "minimum": 0.5, "maximum": 1.1},
    cross_weight={"type": "number", "minimum": 0.4, "maximum": 1.0},
    search_mm={"type": "number", "minimum": 1.0, "maximum": 1.8},
    support=choice("single", "parallel_profiles"),
)
SELECTION = obj(
    method=choice(*TRIALS, "unchanged"),
    reason=choice("transfer", "preservation", "small_difference", "no_gain"),
)
SYSTEM = """Act as a Blender modelling agent. Return exactly one tool call, without text or executable
code. No clinical claims, no measurements of a person. You are designing a controlled comparison,
not editing a scan. The script always checks the results. You cannot elevate fidelity."""
PROMPTS = {
    "plan": """Choose one matched set of image forces for three levels of displacement regularisation
in an educational MR spine model. Old method rounded mesh vertices to nearest slice, searched for a
peak separately and averaged. New method samples exact triangle-plane intersections. Profiles
search outward and inward along the in-plane normal. 'parallel_profiles' adds two neighbouring
profiles tangent to the contour to discourage accidental responses. search_mm sets half-range.
Sagittal T2 carries weight 1, cross_weight multiplies the registered coronal T2, axial_weight applies
only to accepted axial T1. Axial views have sparse coverage, most disagreement is near the disc
rims, canal and vertebral flanks. disc_weight scales attraction of disc edges near competing tissue.
One continuous regularised displacement field drives all adjacent meshes. The three trial limits
are 0.38, 0.55, 0.65 mm. Prefer robust transfer to independent images over maximal fit.
No held-back data are exposed.""",
    "select": """Pick one of the predefined recipes using development controls only. Look for improved
on-edge minus displaced control on the sagittal T1 view, alongside behaviour on a separate public
synthetic perturbation test. The T1 view was used in earlier development. It does not establish
truth. Geometry change must be small. If no recipe seems useful choose unchanged, and never
choose a failed candidate. No scores from the axial T2 or STIR checks are available.
Return one tool call. Recipe details and aggregate evidence follow.""",
}


def ask(out, stage, exchange):
    schema = SETTINGS if stage == "plan" else SELECTION
    text = PROMPTS[stage]
    if stage == "select":
        text += "\n" + json.dumps(RECIPES) + "\n" + (out / "development.json").read_text()
    cfg = ProviderConfig("standin", "gpt-6.3-astra", exchange_dir=exchange)
    provider = make_provider(cfg)
    request = Request(
        SYSTEM,
        [
            {
                "name": stage,
                "description": "Design a bounded mesh adjustment",
                "input_schema": schema,
            }
        ],
        (UserTurn(texts=(text,)),),
    )
    path = out / (stage + ".json")
    if path.exists():
        raise FileExistsError(path)
    try:
        reply = provider.send(provider.encode(request))
        if len(reply.calls) != 1 or reply.calls[0].name != stage:
            raise ValueError("One matching tool call required")
        args = json.loads(reply.calls[0].arguments, parse_constant=reject)
        validate(args, schema)
        with path.open("x") as f:
            json.dump(
                {"provider": cfg.kind, "model": cfg.model, "arguments": args},
                f,
                indent=2,
                allow_nan=False,
            )
        print(args)
    finally:
        provider.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=PROMPTS)
    p.add_argument("folder", type=Path)
    p.add_argument("exchange", type=Path)
    a = p.parse_args()
    ask(a.folder, a.stage, a.exchange)
