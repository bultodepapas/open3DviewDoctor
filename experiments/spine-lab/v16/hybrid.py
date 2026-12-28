"""Independent local hybrid trials. Each agent sees one brief and only its own session."""

import argparse
import base64
import io
import json
import os
from functools import partial
from hashlib import sha256
from pathlib import Path

from controls import CODES, HERE, affine_of, combine, matching, previous_context
from feedback import axial, ballot, candidates, cues, permitted, shape_index
from loft import preview
from session import crop, inputs, probe, replay, sheet, tool_def

from trasluz.agent.config import ProviderConfig
from trasluz.agent.providers.standin import StandIn
from trasluz.app.spine_trials import HYBRIDS

CHOICES = {
    "F": {"bands": "array", "waists": "array", "review": "string"},
    "G": {"profiles": "string", "depths": "string", "walls": "string", "review": "string"},
    "H": {"votes": "string", "weights": "array", "review": "string"},
}
METHODS = {
    "F": """Start from scratch. Return the control design in the drawing skill below. Call project with your independent draft first. Next call profile 1 to 3 times to test uncertain boundaries and then project with your correction. Compare these stages before sending the final text design. Keep the same number of complete bands in all stages.""",
    "G": """You combine existing control designs in a common coordinate frame. Call survey before designing. A is an image-only drawing, B uses signed profiles, C a surface artist's cage, D an iterative proposal, X its penultimate checkpoint and E a multi-contrast proposal. No previous scores are supplied. The Z column of the contact sheet is the median, for orientation only.
Choose end faces and footprint independently per disc, then intervening walls per body. Profiles supply a,b,upper and lower controls and rim. Depths supply z,w,p,skew,roll,bow and sweep. Walls supply front/back indentations. Call project twice with the full choice. Freeze the profiles at first, then test a different depth strategy on the same faces. Compare both projections before the final choice. Do not average away a local dark rim.
Use exactly {"profiles":"...","depths":"...","walls":"...","review":"..."} in both tool and final designs. Each string of choices contains one uppercase A,B,C,D,X or E per slot in top-to-bottom order, without spaces. Use at least two distinct sources overall. There is one fewer wall than bands.""",
    "H": """Act as a blind reviewer. Call survey before designing. Each numbered row has six candidate profiles I through N, anonymised independently at each level, and Z, the coordinate-wise median of the five independent source designs. A repeated letter in two rows does not identify the same contributor. One extra candidate is an intermediate revision. Use the contours and axial support rather than maximising a score. High contrast could indicate a neighbouring edge.
Call project twice. First choose one candidate per level. Then challenge it with shrinkage toward Z or another candidate. Keep uncertain levels close to Z, especially when a score changes with depth or covered sections change. The same median wall controls apply throughout. Choose locally after reviewing both trials.
Use exactly {"votes":"...","weights":[...],"review":"..."} for tool and final designs. The vote string contains one uppercase I,J,K,L,M,N or Z per band in top-to-bottom order, without spaces. Weights are the fraction of that candidate mixed with the median. Use 0 for Z and only 0.25,0.5,0.75,1 for other choices. Give local decisions and limitations in English.""",
}
COMMON = """Design a separate illustrative Blender lumbar stack from the supplied MR sections. No diagnosis, measurements, patient information, side claims or clinical interpretation. Do not run code or consult external files. The application builds the geometry. Tool results contain evidence only. Keep all designs independent of reference segmentations.
The sagittal T2 sheet shows S-4, S-2, S0, S+2, S+4. The four transverse T2 panels cover lower bands only and the last two cover the same region. When a tool reports contrast, sag is the mean absolute intensity difference across each projected disc contour on the five sagittal panels in order. Ax averages the available axial cuts at minus one quarter interval, centre and plus one quarter interval in order. Null means insufficient coverage. No value proves tissue identity or accuracy.
Use one tool call per turn and exactly two successful project calls. After the second projection return your final design in a single text block containing only the specified JSON object. No Markdown. Save your evidence and any reversions in review. Check the actual images, including both flanks and the lower axial rim. Do not expose reasoning traces.
"""


def brief(code):
    recipe = HYBRIDS[CODES.index(code)]
    text = COMMON + "\n" + "\n".join(i.en for i in recipe.instructions) + "\n"
    skill = (HERE.parent / "v15/SKILL.md").read_text()
    if code == "F":
        text += skill + "\n"
    elif code == "G":
        text += "Control definitions only\n" + skill.split('* "bands"')[1].split('* "review"')[0]
    if code != "F":
        text += (
            "\nReading guide. Do not follow links.\n"
            + (HERE.parent / "v12/skills/mr-field-review/disc-boundaries.md").read_text()
        )
    return text + "\nRequired method and output\n" + METHODS[code]


def toolset(code):
    def spec(name, desc, fields):
        return {
            "name": name,
            "description": desc,
            "input_schema": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in fields.items()},
                "required": list(fields),
                "additionalProperties": False,
            },
        }

    tools = (
        tool_def("B")
        if code == "F"
        else [
            spec(
                "survey",
                "Inspect candidate controls or anonymous ballots against the training views.",
                {},
            )
        ]
    )
    return [
        *tools,
        spec(
            "project",
            "Freeze this proposal and return sagittal and axial contours for visual correction.",
            CHOICES[code],
        ),
    ]


def run(base, out, code, provider_class=StandIn, *, previous):
    old = previous_context(base, previous)
    cards = inputs(base)
    views = permitted(base, cards)
    mat = affine_of(cards)
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    path = out / "standin"
    provider = provider_class(
        ProviderConfig(kind="standin", model="gpt-6.3-astra", exchange_dir=path, vision=True)
    )
    provider.ready()

    def image(im, initial=False):
        b = io.BytesIO()
        im.save(b, format="PNG")
        blob = b.getvalue()
        if initial:
            name = "picture-" + sha256(blob).hexdigest()[:16] + ".png"
            (path / name).write_bytes(blob)
            return {"type": "image", "source": {"type": "file", "name": name}}
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": base64.b64encode(blob).decode(),
            },
        }

    def text(data):
        return {"type": "text", "text": json.dumps(data, ensure_ascii=False, allow_nan=False)}

    def save(name, data):
        with (out / name).open("x") as f:
            json.dump(data, f, indent=2, allow_nan=False)

    save("recipe.json", HYBRIDS[CODES.index(code)].model_dump(mode="json"))
    turns = [
        {
            "role": "user",
            "content": [
                text("Build your illustrative model using the assigned method."),
                image(sheet(base, cards), True),
                image(axial(views), True),
            ],
        }
    ]
    body = {
        "system": brief(code),
        "tools": toolset(code),
        "model": "gpt-6.3-astra",
        "max_tokens": 16000,
        "messages": turns,
    }
    projects = probes = 0
    surveyed = False
    try:
        for step in range(10):
            reply = provider.send(json.dumps(body).encode())
            if not reply.calls:
                if projects != 2:
                    raise ValueError("Missing projections")
                choice = json.loads(reply.text)
                design = combine(code, choice, old)
                save("step-final.json", choice)
                save("design.json", design)
                print(code, projects, probes, flush=True)
                return
            if len(reply.calls) != 1:
                raise ValueError("One tool call at a time")
            call = reply.calls[0]
            args = json.loads(call.arguments)
            turns.append({"role": "assistant", "content": reply.native})
            try:
                if call.name == "survey" and not surveyed and not args and code in "GH":
                    table = shape_index(old) if code == "G" else ballot(old, cards, views)
                    result = [text(table), image(candidates(old, cards, views, code == "H"))]
                    surveyed = True
                elif call.name == "profile" and code == "F" and projects == 1 and probes < 3:
                    from session import VISIBLE

                    if args["s"] not in VISIBLE:
                        raise ValueError("Unavailable section")
                    result = [text(probe(crop(base, cards, args["s"]), **args))]
                    probes += 1
                    save(f"step-probe-{probes}.json", args)
                elif call.name == "project" and projects < 2:
                    if code != "F" and not surveyed:
                        raise ValueError("Survey first")
                    if code == "F" and projects == 1 and not probes:
                        raise ValueError("Probe first")
                    design = combine(code, args, old)
                    lines, wire = preview(design)
                    mesh = matching(design, mat)
                    result = [
                        text({"checkpoint": projects + 1, "contrast": cues(mesh, views)}),
                        image(sheet(base, cards, lines)),
                        image(axial(views, mesh)),
                    ]
                    if code == "G":
                        result.append(image(wire))
                    projects += 1
                    save(f"step-{projects}.json", args)
                else:
                    raise ValueError("Invalid tool or stage. Follow the specified procedure.")
            except (ValueError, TypeError, KeyError) as err:
                result = [text({"rejected": str(err)[:150]})]
            turns.append(
                {
                    "role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": call.id, "content": result}],
                }
            )
        raise ValueError("Session budget exhausted")
    finally:
        provider.close()


def reproduce(base, root, code, previous):
    return replay(base, root / code, code, runner=partial(run, previous=previous))


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("base", type=Path)
    p.add_argument("previous", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("code", choices=CODES)
    a = p.parse_args()
    run(a.base, a.root / a.code, a.code, previous=a.previous)
