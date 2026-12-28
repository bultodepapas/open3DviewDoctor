"""Use the local file provider with a private copy of each isolated visual design task."""

import argparse
import base64
import io
import json
import os
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from loft import preview, stack
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter1d

from trasluz.agent.config import ProviderConfig
from trasluz.agent.providers.standin import StandIn
from trasluz.app.spine_trials import TRIALS
from trasluz.core.hashing import verify_sidecar

HERE = Path(__file__).resolve().parent
VISIBLE = (-4, -2, 0, 2, 4)
CODES = "ABCDE"
TOOLS = {
    "B": (
        "profile",
        "Probe image columns on a supplied S panel. Returns signed strongest y transitions per window. Choose columns and small search intervals yourself.",
        {"s": "integer", "x": "array", "windows": "array"},
    ),
    "C": (
        "cage",
        "Preview your proposed Blender control cage from an oblique angle and section it against the source.",
        {"bands": "array", "waists": "array"},
    ),
    "D": (
        "project",
        "Save a checkpoint, returning actual mesh cuts on the supplied S images. Call first with the draft, then after reviews 1 through 4. Send review 5 as the final text object.",
        {"bands": "array", "waists": "array", "review": "string"},
    ),
}


def inputs(base):
    def read(name):
        p = base / name
        verify_sidecar(p)
        return json.loads(p.read_bytes())

    manifest = read("manifest.json")
    cards = read("cards.json")
    if verify_sidecar(base / "cards.json") != manifest["files"]["cards.json"]:
        raise ValueError("Unbound image list")
    return {(c["series"], c["slice"]): c for c in cards if c["accepted"]}


def image_at(base, cards, series, s):
    name = cards[series, s]["file"]
    if not re.fullmatch(r"card[a-z0-9-]+\.png", name):
        raise ValueError("Unsafe input name")
    if (
        verify_sidecar(base / name)
        != json.loads((base / "manifest.json").read_bytes())["files"][name]
    ):
        raise ValueError("Changed image")
    return Image.open(base / name).convert("L")


def crop(base, cards, s):
    n = sum(k == "source" for k, i in cards)
    im = image_at(base, cards, "source", 1 + n // 2 + s)
    if im.width < 460 or im.height < 580:
        raise ValueError("Check the field of view")
    return im.crop((200, 0, 460, 580))


def sheet(base, cards, lines=None):
    scale = 1.5
    target = Image.new("RGB", (5 * 433, 930), "#101920")
    font = ImageFont.load_default(size=15)
    d = ImageDraw.Draw(target)
    for i, s in enumerate(VISIBLE):
        ox, oy = 433 * i + 33, 34
        im = crop(base, cards, s).resize((390, 870)).convert("RGB")
        draw = ImageDraw.Draw(im, "RGBA")
        for x in range(0, 260, 20):
            u = int(x * scale)
            d.text((ox + u, oy - 3), str(x), font=font, fill="#d7eae5", anchor="mb")
            draw.line((u, 0, u, 869), (155, 228, 255, 39))
        for y in range(0, 580, 20):
            v = int(y * scale)
            d.text((ox - 4, oy + v), str(y), font=font, fill="#d7eae5", anchor="rm")
            draw.line((0, v, 389, v), (155, 228, 255, 39))
        if lines:
            for line in lines(s):
                draw.line([tuple(x) for x in line * scale], (240, 181, 55, 215), width=2)
        target.paste(im, (ox, oy))
        d.text(
            (ox + 185, oy + 874), f"S{s:+d}" if s else "S0", anchor="mt", font=font, fill="#6ae3cf"
        )
    return target


def supplementary(base, cards):
    panels = Image.new("L", (4 * 360, 720))
    d = ImageDraw.Draw(panels)
    for i, series in enumerate(("t1", "stir", "cross", "cross", "ax3", "ax4", "ax5", "ax5")):
        available = sorted(s for k, s in cards if k == series)
        j = len(available) // 2 + {2: -2, 3: 2, 6: -1, 7: 1}.get(i, 0)
        im = image_at(base, cards, series, available[j]).resize((334, 334))
        x, y = i % 4 * 360, i // 4 * 360
        panels.paste(im, (x, y))
        d.text(
            (x + 4, y + 336),
            [
                "T1 sag",
                "STIR sag",
                "T2 cor A",
                "T2 cor B",
                "T2 axial A",
                "T2 axial B",
                "T2 axial C",
                "T2 axial D",
            ][i],
            font=ImageFont.load_default(size=16),
            fill=230,
        )
    return panels


def probe(im, s, x, windows):
    if s not in VISIBLE or not 1 <= len(x) <= 8 or not 1 <= len(windows) <= 10:
        raise ValueError("Check panel, 1-8 columns, 1-10 windows")
    a = np.asarray(im, dtype=float)
    result = {}
    for col in x:
        if type(col) is not int or not 2 <= col <= 257:
            raise ValueError("Invalid column")
        u = np.mean(a[:, col - 2 : col + 3], axis=1)
        grad = gaussian_filter1d(u, 1.4, order=1)
        result[col] = []
        for lo, hi in windows:
            if not 0 <= lo < hi <= 580 or hi - lo > 100:
                raise ValueError("Window outside limits")
            peaks = []
            for idx in np.argsort(-abs(grad[lo:hi])) + lo:
                if all(abs(int(idx) - y) > 4 for y, g in peaks):
                    peaks.append([int(idx), round(grad[idx], 1)])
                if len(peaks) == 5:
                    break
            result[col].append(sorted(peaks))
    return result


def tool_def(code):
    if code not in TOOLS:
        return []
    name, description, schema = TOOLS[code]
    if code == "B":
        description += " s is a visible integer offset, x is 1-8 pixel columns (2..257), windows is 1-10 [minY,maxY] pairs no wider than 100. Returns up to five [y,signed gradient] pairs per window per column. No labels."
    return [
        {
            "name": name,
            "description": description,
            "input_schema": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in schema.items()},
                "required": list(schema),
                "additionalProperties": False,
            },
        }
    ]


def brief(code, recipe):
    text = (
        (HERE / "SKILL.md").read_text()
        + "\nYour assignment\n"
        + "\n".join(step.en for step in recipe.instructions)
    )
    if code == "E":
        for f in [
            "v8/skills/mr-signal/references/field.md",
            "v8/skills/mr-bone-disc/references/field.md",
            "v12/skills/mr-field-review/disc-boundaries.md",
        ]:
            text += (
                "\nReference only. Do not open links or external files.\n"
                + (HERE.parent / f).read_text()
            )
    if code in "BCD":
        text += "\nUse only the supplied tool. Make exactly one call per tool turn. "
        text += {
            "B": "Use 1 to 3 turns.",
            "C": "Use 1 to 2 cage previews.",
            "D": "Make exactly five project calls with full updated designs, then a text-only final design after your fifth review.",
        }[code]
    return text


def run(base, out, code, provider_class=StandIn):
    recipe = TRIALS[CODES.index(code)]
    cards = inputs(base)
    exchange = out / "standin"
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    provider = provider_class(
        ProviderConfig(kind="standin", model="gpt-6.3-astra", exchange_dir=exchange, vision=True)
    )
    provider.ready()

    def picture(im):
        name = "picture-" + sha256(im.tobytes()).hexdigest()[:16] + ".png"
        im.save(exchange / name)
        return {"type": "image", "source": {"type": "file", "name": name}}

    def tool_image(im):
        buffer = io.BytesIO()
        im.save(buffer, format="PNG")
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": base64.b64encode(buffer.getvalue()).decode("ascii"),
            },
        }

    def text(value):
        return {"type": "text", "text": value}

    request = [
        text(
            "Design the stack using the attached reference. Return your design in the specified format."
        ),
        picture(sheet(base, cards)),
    ]
    if code == "E":
        request.append(picture(supplementary(base, cards)))
    tools = tool_def(code)
    turns = [{"role": "user", "content": request}]
    body = {
        "system": brief(code, recipe),
        "model": "gpt-6.3-astra",
        "messages": turns,
        "max_tokens": 16000,
    }
    if tools:
        body["tools"] = tools
    (out / "recipe.json").write_text(recipe.model_dump_json(indent=2))
    count = 0
    try:
        for step in range(9):
            reply = provider.send(json.dumps(body).encode())
            if not reply.calls:
                doc = json.loads(reply.text)
                if (
                    not isinstance(doc, dict)
                    or set(doc) != {"bands", "waists", "review"}
                    or not isinstance(doc["review"], str)
                ):
                    raise ValueError("Invalid reply schema")
                stack(doc)
                if (code == "D" and count != 5) or (tools and not count):
                    raise ValueError("Incomplete procedure")
                (out / "design.json").write_text(json.dumps(doc, indent=2))
                print("Saved", code, count)
                return
            if len(reply.calls) != 1 or not tools or reply.calls[0].name != tools[0]["name"]:
                raise ValueError("Invalid call")
            call = reply.calls[0]
            args = json.loads(call.arguments)
            turns.append({"role": "assistant", "content": reply.native})
            try:
                if count >= {"B": 3, "C": 2, "D": 5}[code]:
                    raise ValueError("Return final design now")
                if code == "B":
                    s = args["s"]
                    if s not in VISIBLE:
                        raise ValueError("Panel unavailable")
                    result = [text(json.dumps(probe(crop(base, cards, s), **args)))]
                else:
                    lines, wire = preview(args)
                    result = [
                        text(
                            f"Checkpoint {count + 1}. Gold lines trace sections of your disc surfaces."
                        ),
                        tool_image(sheet(base, cards, lines)),
                    ]
                    if code == "C":
                        result.append(tool_image(wire))
                count += 1
                (out / f"step-{count}.json").write_text(json.dumps(args, indent=2))
            except (ValueError, KeyError, TypeError) as exc:
                result = [text("Input rejected. " + str(exc)[:180])]
            turns.append(
                {
                    "role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": call.id, "content": result}],
                }
            )
        raise ValueError("Too many calls")
    finally:
        provider.close()


def replay(base, out, code, *, runner=run):
    """Re-create every request and its pictures locally before accepting a saved design."""
    saved = out / "standin"
    if not (saved / "SESSION-FINISHED").is_file():
        raise ValueError("Incomplete exchange")

    class Playback(StandIn):
        def _await(self, path):
            name = path.name.replace("response-", "request-")
            wanted = json.loads((self.folder / name).read_bytes())
            recorded = json.loads((saved / name).read_bytes())
            answer = json.loads((saved / path.name).read_bytes())
            if (
                recorded["request"] != wanted["request"]
                or recorded["answer_in"] != path.name
                or answer["request_id"] != recorded["request_id"]
            ):
                raise ValueError("Replay mismatch")
            answer["request_id"] = wanted["request_id"]
            return json.dumps(answer).encode()

    with TemporaryDirectory(dir=out) as scratch:
        copy = Path(scratch) / "trial"
        runner(base, copy, code, Playback)
        for pattern in (
            "standin/request-*.json",
            "standin/picture-*.png",
            "step-*.json",
            "design.json",
            "recipe.json",
        ):
            files = {f.relative_to(copy) for f in copy.glob(pattern)}
            if files != {f.relative_to(out) for f in out.glob(pattern)}:
                raise ValueError("Unexpected session inventory")
            for name in files:
                if (
                    not name.name.startswith("request-")
                    and (copy / name).read_bytes() != (out / name).read_bytes()
                ):
                    raise ValueError("Altered session content")
        return len(list((copy / "standin").glob("request-*.json")))


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument("base", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("code", choices=CODES)
    a = ap.parse_args()
    run(a.base, a.output / a.code, a.code)
