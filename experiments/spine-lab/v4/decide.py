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


def shortlist(dev):
    valid = [k for k, v in dev.items() if v["eligible"]]
    if not valid:
        raise ValueError("No valid model")
    best = max(dev[k]["difference"] for k in valid)
    return [k for k in valid if dev[k]["difference"] >= best - 0.0025]


def decide(out, exchange):
    table = json.loads((out / "development.json").read_text())
    valid = shortlist(table)
    schema = obj(method=choice(*valid), reason=choice("plateau", "development", "preservation"))
    cfg = ProviderConfig("standin", "gpt-6.3-astra", exchange_dir=exchange)
    api = make_provider(cfg)
    txt = """Choose one eligible recipe for a 3D spine experiment. The allowed methods fall within
0.0025 of the best on-edge minus displaced development score. Previous is unchanged. Plane1 is a
control using no slice thickness. Gauss1 uses one adjustment with a Gaussian slice profile. Box1,
box2 and box3 use successively more passes of correction with a rectangular slice profile.
The image guide is the shift between the predicted partial-volume boundary gradient and a local
MR gradient. No evaluation series scores are disclosed. Prefer finite thickness, fewer passes
and keeping the original automatic mask overlap (dice) for close ties. Use the plateau rule to
avoid chasing noise. Return a single tool call without text or diagnoses.\n""" + json.dumps(table)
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
        print(args)
    finally:
        api.close()


def freeze(out):
    table = json.loads((out / "development.json").read_text())
    method = json.loads((out / "selection.json").read_text())["arguments"]["method"]
    if method not in shortlist(table):
        raise ValueError("Rejected candidate")
    clone(out / (method + ".npz"), out / "final.npz")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        decide(*map(Path, sys.argv[1:]))
    else:
        freeze(Path(sys.argv[1]))
