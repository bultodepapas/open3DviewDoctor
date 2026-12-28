"""Blind local retrieval and next-check exercise on invented lumbar MR review requests."""

import json
import sys
from pathlib import Path

from context8 import HERE, cards, compose
from jsonschema import validate

sys.path[:0] = [str(HERE.parent), str(HERE.parent / "v6"), str(HERE.parent / "v4")]
from operator_api import choice, obj, reject
from stage6 import write

from trasluz.agent.config import ProviderConfig
from trasluz.agent.messages import Request, UserTurn
from trasluz.agent.providers import make_provider

# Private key in the first two fields of each row. Send only the request and three options.
ITEMS = [
    (
        "M02",
        "B",
        (
            "Two seams compete for the outside edge of the deep muscle beside the spinous "
            "process. Which line should I try to follow on neighboring axial cuts?"
        ),
        "The line between longissimus and iliocostalis out to the rounded lateral contour.",
        "The line from the mammillary process toward the indentation at the back.",
        "The line along the superficial fascia beneath the subcutaneous fat.",
    ),
    (
        "S08",
        "C",
        (
            "The source stack shows a faint second copy of the abdominal wall crossing my "
            "lumbar contours, well away from the original. How do I test for a motion echo?"
        ),
        "Compare the readout axis with the displacement of opposing fat and water edges.",
        "Look for alternating narrow bands on both sides of a sharp intensity step.",
        "Compare the offset of repeated wall outlines with the phase encoding axis.",
    ),
    (
        "B10",
        "A",
        (
            "A short dark strip hugs the back of the canal. Before I give it a separate "
            "ligament overlay, which attachment should I try to verify across cuts?"
        ),
        "A connection between the laminae of successive vertebrae.",
        "A line along the posterior faces of successive bodies and discs.",
        "A connection from the body through the pedicle into the same vertebral arch.",
    ),
    (
        "N05",
        "A",
        (
            "At one disc I have two possible nerve tracks, one still inside the lateral "
            "recess and one in the opening. Which check tests whether my paths got swapped?"
        ),
        "Follow the two courses independently to their respective openings on successive cuts.",
        "Match the opening below the pedicle to its bright fat outline on parasagittal T1.",
        "Compare the apparent distances to the disc on a single intersecting axial cut.",
    ),
    (
        "B02",
        "C",
        (
            "The side cut of my vertebral body looks wider toward the canal than the mesh. "
            "How should I check whether the center of the back wall is also off?"
        ),
        "Compare both endplate widths on lateral cuts and use their common posterior limit.",
        "Track both pedicles from the body into the arch on neighboring axial sections.",
        "Follow the wall between endplates at midline and compare cuts at both lateral margins.",
    ),
    (
        "S09",
        "B",
        (
            "A thin displaced rim hugs the fat and water interface near the lumbar wall. "
            "Which comparison specifically tests whether chemical shift accounts for it?"
        ),
        "Compare the rim displacement with the phase encoding axis across the field.",
        "Check the opposite edge and compare displacement along readout on another sequence.",
        "Check how the width of the transition varies between center and offset slab cuts.",
    ),
    (
        "N01",
        "C",
        (
            "My wireframe follows the bright T2 pool inside the canal, but there is another "
            "rim outside it. How should I check which outline the wireframe represents?"
        ),
        "Follow the outer bony wall between endplates and compare its lateral extent.",
        "Follow the taper of the cord on adjacent sagittal views and check it axially.",
        "Compare paired T1 and T2 views and distinguish fluid, sac and canal where visible.",
    ),
    (
        "M08",
        "A",
        (
            "Bright threads run entirely inside a continuous posterior muscle outline. "
            "I have matched water and fat images. How should I audit the threads?"
        ),
        "Trace the envelope on water and inspect the same internal sites on the fat image.",
        "Outline the bright threads on fat and use each outline as an inner muscle border.",
        "Compare two masks with the posterior external fat band included and excluded.",
    ),
    (
        "N07",
        "B",
        (
            "I can follow the abdominal aorta down to a fork. One limb is clear and a nearby "
            "round profile could be the other. What would support showing the split?"
        ),
        "Verify that the isolated profile has the same signal as the clear limb in two series.",
        "Trace both branches back into the known trunk on neighboring sections.",
        "Confirm the position of the neighboring venous trunk and follow its confluence.",
    ),
    (
        "S06",
        "C",
        (
            "A registered point projects inside my lumbar axial image but might miss the "
            "acquired slice. The slices have gaps. What should I compare after projection?"
        ),
        "Check the normal distance from the slice center against half the center spacing.",
        "Check the in-plane distance from the nearest pixel center against half the pixel spacing.",
        "Check the normal distance from the slice center plane against half the nominal thickness.",
    ),
    (
        "M06",
        "B",
        (
            "Two fine lines run across the back of the posterior muscles. Which should I "
            "test as the muscle surfaces where the lines briefly separate?"
        ),
        "Follow the superficial thoracolumbar fascia across both compartments as one boundary.",
        "Follow the multifidus epimysium and erector aponeurosis separately from the superficial fascia.",
        "Follow the seam from the facet toward the indentation between the compartments.",
    ),
    (
        "B06",
        "A",
        (
            "An oblique cut makes the small joint behind the disc look fused. Which pairing "
            "should I recheck on axial and off-center sagittal views before smoothing?"
        ),
        "The lower articular process of the vertebra above and the upper process of the one below.",
        "The upper articular process of the vertebra above and the lower process of the one below.",
        "The upper and lower articular processes belonging to the same vertebral arch.",
    ),
]

TASK = """Review each independent synthetic operator request. Select the single most
specific field card ID for the question and the best next check among A, B and C.
Answer with one trace call covering every request. No other tools, files or prose."""


def score(answers, key):
    wrong = {
        field: [k for k in key if answers[k][field] != key[k][field]] for field in ("id", "action")
    }
    wrong["pair"] = [k for k in key if answers[k] != key[k]]
    scores = {field: len(key) - len(misses) for field, misses in wrong.items()}
    return {"answers": answers, "key": key, "wrong": wrong, "score": scores, "total": len(key)}


def ask(out):
    deck, key = {}, {}
    for i, (card, action, request, a, b, c) in enumerate(ITEMS, 1):
        k = f"t{i:02}"
        deck[k] = {"request": request, "A": a, "B": b, "C": c}
        key[k] = {"id": card, "action": action}
    response = obj(id=choice(*cards()), action=choice("A", "B", "C"))
    schema = obj(**dict.fromkeys(deck, response))
    validate(key, schema)
    exchange = out / "exchange" / "trace"
    exchange.mkdir(parents=True, exist_ok=False)
    provider = make_provider(ProviderConfig("standin", "gpt-6.3-astra", exchange_dir=exchange))
    tool = {
        "name": "trace",
        "description": "Select a card and check per request",
        "input_schema": schema,
    }
    req = Request(compose("reader"), [tool], (UserTurn(texts=(TASK, json.dumps(deck))),))
    try:
        result = provider.send(provider.encode(req))
        if len(result.calls) != 1 or result.calls[0].name != "trace":
            raise ValueError("One trace call required")
        answers = json.loads(result.calls[0].arguments, parse_constant=reject)
        validate(answers, schema)
        report = score(answers, key)
        write(out / "trace.json", report)
        print("trace", report["score"], report["wrong"])
    finally:
        provider.close()


if __name__ == "__main__":
    ask(Path(sys.argv[1]))
