"""Bounded local selection from development signals, with a small plateau margin."""

import json
import sys
from pathlib import Path

from jsonschema import validate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_api import choice, obj, reject
from round3_fit import clone, dump

from trasluz.agent.config import ProviderConfig
from trasluz.agent.messages import Request, UserTurn
from trasluz.agent.providers import make_provider
from trasluz.core.hashing import verify_sidecar, write_sidecar


def shortlist(dev):
    valid = [k for k, v in dev.items() if v["eligible"]]
    if not valid:
        raise ValueError("No valid model")
    best = max(dev[k]["difference"] for k in valid)
    return [k for k in valid if dev[k]["difference"] >= best - 0.0025]


def decide(out, exchange):
    verify_sidecar(out / "development.json")
    table = json.loads((out / "development.json").read_text())
    valid = shortlist(table)
    schema = obj(method=choice(*valid), reason=choice("plateau", "development", "preservation"))
    cfg = ProviderConfig("standin", "gpt-6.3-astra", exchange_dir=exchange)
    api = make_provider(cfg)
    verify_sidecar(out / "phantom.json")
    phantom = json.loads((out / "phantom.json").read_text())["mean"]
    txt = """Choose one eligible disc correction. Rank the permitted near-ties by robustness to 
misregistration, retention of automatic mask overlap (dice) and development signal. 
Methods within 0.0025 of the best eligible difference are allowed. Difference is the average 
of two T1 development scores (area, sections) minus their displaced controls. Higher is better.
Previous is unchanged. Continue extends a finite-thickness profile solver. Consensus vetoes 
conflicting profiles and downweights isolated observations. Strict uses corroborated observations 
only. Retreat also partly reverses prior steps where orientations disagree. Pose variants change 
one development registration temporarily and use consensus. All have shared volume-constrained 
smooth deformation. No independent evaluation series disclosed. Public simulations start with 
a known shift, apply two prior passes and then apply the candidate. The misaligned simulation 
injects a registration error in one orientation. Lower normal_mm (mean absolute normal error) and 
higher dice are better. Public synthetic images are a stress test only. Return exactly one tool 
call without text or diagnoses.\n""" + json.dumps({"development": table, "simulations": phantom})
    request = Request(
        "You select bounded settings for an offline model. Only the supplied tool is allowed.",
        [{"name": "choose", "description": "Pick a development candidate", "input_schema": schema}],
        (UserTurn(texts=(txt,)),),
    )
    try:
        answer = api.send(api.encode(request))
        if len(answer.calls) != 1 or answer.calls[0].name != "choose":
            raise ValueError("One tool call required")
        args = json.loads(answer.calls[0].arguments, parse_constant=reject)
        validate(args, schema)
        dump(out / "selection.json", {"model": cfg.model, "allowed": valid, "arguments": args})
        write_sidecar(out / "selection.json")
        print(args)
    finally:
        api.close()


def freeze(out):
    verify_sidecar(out / "development.json")
    table = json.loads((out / "development.json").read_text())
    verify_sidecar(out / "selection.json")
    verify_sidecar(out / "development_full.json")
    method = json.loads((out / "selection.json").read_text())["arguments"]["method"]
    if method not in shortlist(table):
        raise ValueError("Rejected candidate")
    if (
        verify_sidecar(out / (method + ".npz"))
        != json.loads((out / "development_full.json").read_text())[method]["sha256"]
    ):
        raise ValueError("Geometry changed after evaluation")
    clone(out / (method + ".npz"), out / "final.npz")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        decide(*map(Path, sys.argv[1:]))
    else:
        freeze(Path(sys.argv[1]))
