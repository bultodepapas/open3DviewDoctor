"""Two bounded tool calls via the app's stand-in and one independent final API call."""

import argparse
import json
import os
from pathlib import Path

from jsonschema import validate

from trasluz.agent.config import ProviderConfig
from trasluz.agent.messages import Request, UserTurn
from trasluz.agent.providers import make_provider

SYSTEM = """You are the experimental surface modeller for an educational Blender spine scene.
Call the one offered tool exactly once. No prose. Never infer diagnoses, physical sizes or side.
All bodies and discs are estimates. Decisions change the geometry of copies only. A script checks
the result. No number can establish true anatomy. Use the most faithful plan that also tames
voxel terraces, keeps thin connections and avoids intersections."""
TRIALS = ("native", "fusion", "anchored")
GROUPS = ("vertebrae", "discs", "sacrum", "spinal")


def obj(**fields):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": fields,
        "required": list(fields),
    }


def choice(*items):
    return {"type": "string", "enum": list(items)}


SCULPT = obj(
    native_sigma={"type": "number", "minimum": 0.65, "maximum": 1.15},
    fusion_sigma={"type": "number", "minimum": 0.75, "maximum": 1.4},
    cross_weight={"type": "number", "minimum": 0.15, "maximum": 0.50},
    edge_gain={"type": "number", "minimum": 0.35, "maximum": 1.0},
    relax_passes={"type": "integer", "minimum": 1, "maximum": 5},
)
ASSEMBLE = obj(**{g: choice(*TRIALS) for g in GROUPS})
FINISH = obj(
    relax_passes={"type": "integer", "minimum": 1, "maximum": 4},
    relax_factor={"type": "number", "minimum": 0.10, "maximum": 0.4},
    view=choice("three_quarter", "lateral", "posterior"),
)
TASK = {
    "sculpt": (
        SCULPT,
        """Design a matched experiment. Native uses the original isotropic 1 mm
AI label lattice with gaussian regularization (sigma in mm), a curvature correction and a very
small clearance at boundaries. Fusion uses a second registered orthogonal segmentation with
limited influence in agreement zones. Anchored adds bounded, locally coherent attraction to
in-plane gradients to fusion (edge_gain is the multiplier, not a distance). Choose smoothness
for native and fusion, maximum weight of the second view, edge gain and common mesh fairing
passes. Thin structures use a smaller scale automatically. The primary goal is fidelity.""",
    ),
    "assemble": (
        ASSEMBLE,
        """Select a tried recipe for each class. The table gives mean quality
indicators on a development contrast. Higher edge agreement above the displaced control helps,
higher mask Dice reflects the original AI labels only. Lower roughness and fewer disconnected
pieces are desirable. Avoid chasing small changes in edge agreement. The final independent
series remain hidden. Select one tool call to assemble the Blender input.""",
    ),
    "finish": (
        FINISH,
        """Supply the final Blender sculpt and camera settings for a reusable
educational rendering preset. An implicit surface has already been regularized and fitted to
two views. A bounded Laplacian pass in Blender can move a vertex by at most 0.12 mm in total,
with collision checks. Pick a conservative pass count and factor to avoid shrinkage near narrow
attachments. The hero view should show vertebral bodies and the posterior elements together.
No study data are available to you. Return just the tool call.""",
    ),
}


def ask(stage, folder, exchange=None):
    schema, message = TASK[stage]
    if stage == "finish":
        # Only the fixed text and fixed schema above ever reach the external provider.
        cfg = ProviderConfig("deepseek", "deepseek-v4-pro", api_key=os.environ["DEEPSEEK_API_KEY"])
    else:
        cfg = ProviderConfig("standin", "gpt-6.3-astra", exchange_dir=exchange)
        if stage == "assemble":
            message += "\n" + (folder / "development.json").read_text()
    provider = make_provider(cfg)
    spec = {"name": stage, "description": "Choose settings to execute locally"}
    tool = (
        dict(**spec, input_schema=schema)
        if provider.tool_format == "anthropic"
        else {"type": "function", "function": dict(**spec, parameters=schema)}
    )
    body = provider.encode(Request(SYSTEM, [tool], (UserTurn(texts=(message,)),)))
    try:
        reply = provider.send(body)
        if len(reply.calls) != 1 or reply.calls[0].name != stage:
            raise ValueError("Expected a single modelling tool")
        args = json.loads(reply.calls[0].arguments, parse_constant=reject)
        validate(args, schema)
        doc = {
            "provider": cfg.kind,
            "model": reply.model or cfg.model,
            "stage": stage,
            "arguments": args,
            "tokens": reply.tokens,
        }
        with (folder / f"{stage}.json").open("x") as out:
            json.dump(doc, out, indent=2, allow_nan=False)
        print(doc)
    finally:
        if hasattr(provider, "close"):
            provider.close()


def reject(_):
    raise ValueError("Non finite parameter")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=TASK)
    p.add_argument("folder", type=Path)
    p.add_argument("--exchange", type=Path)
    a = p.parse_args()
    ask(a.stage, a.folder, a.exchange)
