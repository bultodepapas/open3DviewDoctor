"""The bench as functions a language model can call, and the one place where its calls are read."""

from __future__ import annotations

import json

from pydantic import ValidationError

from trasluz.bench.recipe import Recipe
from trasluz.bench.session import Bench, Refused

_RECIPE = Recipe.model_json_schema()
_RECIPE.pop("title", None)
for _p in _RECIPE["properties"].values():
    _p.pop("title", None)

TOOLS = [
    {
        "name": "survey",
        "description": "Image analysis of the study, before any modelling. Per series: direction, "
        "pixel and slice interval, grain, and how the person had moved against the home series. Per "
        "structure and series: how many slices cross it, how much of the segmentation model's "
        "outline lies on an edge of the image (on_edge, against by_chance), which way that edge "
        "goes (brighter_outside), and hints. Call it first.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "build",
        "description": "Make a variant of one or more structures with a recipe, and get its "
        "numbers. Nothing is kept by this. A series that is not in 'views' has no part in the "
        "variant and judges it: only a judge's 'net' is evidence, and a 'difference' below "
        "'counts_from' is none. 'farthest_from_measured' is the largest change and its place, which "
        "an average hides. A judge is shown on half of its slices; the other half is "
        "held back for the verdict of 'keep'. The home series always has a part. Up to 12 "
        "variants per structure.",
        "parameters": {
            "type": "object",
            "properties": {
                "structures": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "name": {"type": "string", "pattern": "^[a-z0-9-]{1,24}$"},
                "recipe": _RECIPE,
            },
            "required": ["structures", "name", "recipe"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compare",
        "description": "Every variant of one structure in a short table, the measured one "
        "included. 'against' names the variant that the others are weighed against (default: "
        "measured): use your best one so far, to see whether a new idea beats it. 'differences' "
        "gives each witness's difference, on the slices that both surfaces reach, and from what size it "
        "counts.",
        "parameters": {
            "type": "object",
            "properties": {"structure": {"type": "string"}, "against": {"type": "string"}},
            "required": ["structure"],
            "additionalProperties": False,
        },
    },
    {
        "name": "keep",
        "description": "Choose the variant of a structure that goes into the model. 'measured' is "
        "the pipeline's own surface and stays when you keep nothing. A variant that left what the "
        "segmentation model outlined is refused, with the reasons. The answer is the verdict on "
        "the slices of the judges that were held back: unless they show the variant to be better, "
        "also when it is shifted and turned by what the registration does not know, the measured "
        "surface stays. You may keep at most three times per structure.",
        "parameters": {
            "type": "object",
            "properties": {"structure": {"type": "string"}, "name": {"type": "string"}},
            "required": ["structure", "name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "inspect",
        "description": "Where a variant and a series disagree most. Per slice of that series: how "
        "far the cut of the variant lies from the outline traced on that slice (apart_mean_mm), "
        "worst first, and on which side (variant_outside_by_mm: positive, the variant is larger "
        "than the outline there). A slice that only grazes the structure is flagged and listed "
        "last. For a judging series this is a second opinion from another image. The worst slices "
        "are also written as pictures: 'sheets' lists them.",
        "parameters": {
            "type": "object",
            "properties": {
                "structure": {"type": "string"},
                "name": {"type": "string"},
                "series": {"type": "string"},
            },
            "required": ["structure", "name", "series"],
            "additionalProperties": False,
        },
    },
    {
        "name": "parts",
        "description": "Two variants of a structure, part by part. For every series that judges "
        "both: its 'net' on the slices of the home series and between them, and on the walls that "
        "face the next slice (which no slice of the home series outlines) and those that lie "
        "within a slice. 'says' is better, worse or no_difference for 'name' against 'against'. "
        "Use it when an average hides whether filling helps one part and harms another.",
        "parameters": {
            "type": "object",
            "properties": {
                "structure": {"type": "string"},
                "name": {"type": "string"},
                "against": {"type": "string", "description": "Default: measured."},
            },
            "required": ["structure", "name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "finish",
        "description": "End the sitting. Say in 'notes' what you chose per structure and why, in "
        "two or three sentences, with the numbers that decided it.",
        "parameters": {
            "type": "object",
            "properties": {"notes": {"type": "string"}},
            "required": ["notes"],
            "additionalProperties": False,
        },
    },
]


def call(bench: Bench, name: str, arguments: dict) -> dict:
    """The answer to one call. A call that cannot be carried out is answered, never raised."""
    try:
        if name == "survey":
            return bench.survey()
        if name == "build":
            recipe = Recipe.model_validate(arguments.get("recipe") or {})
            return {"variants": bench.build(list(arguments["structures"]), str(arguments["name"]), recipe)}
        if name == "compare":
            return {"variants": bench.compare(str(arguments["structure"]), str(arguments.get("against") or "measured"))}
        if name == "keep":
            asked = sum(1 for x in bench.log if x["do"] == "keep" and x["structure"] == arguments["structure"])
            if asked >= 3:
                return {"refused": "no_more_keeps", "kept": bench.kept.get(str(arguments["structure"]), "measured")}
            return bench.keep(str(arguments["structure"]), str(arguments["name"]))
        if name == "inspect":
            return bench.inspect(str(arguments["structure"]), str(arguments["name"]), str(arguments["series"]))
        if name == "parts":
            return bench.parts(
                str(arguments["structure"]), str(arguments["name"]), str(arguments.get("against", "measured"))
            )
        if name == "finish":
            bench.log.append({"do": "finish", "notes": str(arguments.get("notes", ""))[:2000]})
            return {"finished": True, "kept": dict(bench.kept)}
        return {"refused": "unknown_tool"}
    except Refused as e:
        return {"refused": e.code} | e.said
    except ValidationError as e:
        return {"refused": "invalid_recipe", "errors": json.loads(e.json(include_url=False, include_input=False))[:5]}
    except (KeyError, TypeError) as e:
        return {"refused": "invalid_arguments", "missing_or_wrong": str(e)[:200]}
