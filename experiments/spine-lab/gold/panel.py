"""Anonymous offline image review. Ballots can abstain. They never supply geometry."""

import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from propose import OPTIONS, read_options
from reference import BONES, DISCS, check, document, put, sealed

from trasluz.agent.config import ProviderConfig
from trasluz.agent.providers.standin import StandIn
from trasluz.core.hashing import write_sidecar
from trasluz.simulate.section import Plane, contours

CODES = "JKLM"
VIEWS = {"sag": ("source", (-2, 0, 2)), "echo": ("t1", (-2, 0, 2)), "rim": ("source", (-3, 3))}
BRIEF = """You are a blinded 3D contour reviewer for a private illustration. Each numbered row shows the original image crop and four whole-disc outline options J K L M in mint. Faint sand lines on sagittal panels mark neighbouring bone model sections. The columns are shuffled independently on each row but remain consistent between sheets for the same numbered row in this session. Compare the candidate silhouettes to the unmarked image and one another. Look for stable disc extent over adjacent sections. A dark rim may continue beyond the bright interior. Darkness cannot prove tissue identity. Do not reward a contour for filling all space, touching bone or following a stronger edge in a neighbour. Avoid leakage past a supported outline. Reject sharp artefacts and check posterior reach. Abstain on an unresolved level.
Output only one JSON object {"votes":"......","review":["...", "...", "...", "...", "...", "..."]}. Votes is exactly six characters in numbered row order with one of J,K,L,M for preferred outline or ? for abstain. Give a short English geometric observation per row. No patient information, laterality, diagnosis, findings, measurements or hidden reasoning. Do not run code or access other pictures or files."""
HINTS = {
    "sag": "Use the T2 sagittal centre and two adjacent flanks. Focus on both attachment margins.",
    "echo": "Use the T1 sagittal centre and both flanks. Look for edges that cut across visible texture or overshoot the thin dark rim.",
    "rim": "Use off-centre sagittal T2 and transverse T2 sections. Axial views cover only the last three rows. Prioritize lower perimeter, partial-volume ambiguity and irregular turns. An absent contour is not automatically an error.",
}


def deck(name, index):
    order = np.random.default_rng(1072 + list(VIEWS).index(name) * 37 + index).permutation(OPTIONS)
    return dict(zip(CODES, order.tolist(), strict=True))


def panel(out, models, cards, name, indexes, axial, offset):
    h, w = (288, 298) if axial else (180, 320)
    canvas = Image.new("RGB", (5 * w, len(indexes) * (h + 28)), "#0b131d")
    draw = ImageDraw.Draw(canvas)
    for j, i in enumerate(indexes):
        key = DISCS[i]
        series = f"ax{i}" if axial else VIEWS[name][0]
        rows = sorted(
            [r for r in cards if r["series"] == series and r["accepted"]], key=lambda r: r["slice"]
        )
        row = rows[len(rows) // 2 + offset]
        plane = Plane(np.zeros((1, 1)), np.asarray(row["matrix"]), 1.0)
        parts = models["original"]
        native = plane.to_plane(parts[key].points)[:, :2]
        centre = (native.max(0) + native.min(0)) / 2
        scale = min(np.array([w - 9, h - 6]) / (np.ptp(native, axis=0) + 20))
        lo = centre - np.array([w, h]) / scale / 2
        with Image.open(out / row["file"]) as im:
            patch = (
                im.convert("L")
                .transform(
                    (w - 5, h),
                    Image.Transform.AFFINE,
                    (1 / scale, 0, lo[0], 0, 1 / scale, lo[1]),
                    Image.Resampling.BILINEAR,
                )
                .convert("RGB")
            )
        for c, (code, choice) in enumerate([("MR", None), *deck(name, i).items()]):
            origin = (c * w, j * (h + 28))
            tile = patch.copy()
            ink = ImageDraw.Draw(tile)
            if choice:
                for k in [key] if axial else [BONES[i], BONES[i + 1], key]:
                    for line in contours(models[choice][k], plane):
                        ink.line(
                            [tuple((pt + 0.5 - lo) * scale - 0.5) for pt in line],
                            fill="#61ffdf" if k == key else "#e1b06f",
                            width=2 if k == key else 1,
                        )
            draw.text(
                (origin[0] + 6, origin[1] + 3),
                f"{i + 1}   {code}",
                font=ImageFont.load_default(size=17),
                fill="#cdddea",
            )
            canvas.paste(tile, (origin[0], origin[1] + 24))
    return canvas


def prepare(out):
    check(out)
    models = read_options(out)
    cards = document(out / "cards.json")
    for name, (_, offsets) in VIEWS.items():
        folder = out / name
        folder.mkdir(mode=0o700)
        files = {}
        for axial, steps in [(False, offsets), (True, (-1, 0, 1) if name == "rim" else ())]:
            for i in steps:
                img = panel(out, models, cards, name, range(3, 6) if axial else range(6), axial, i)
                path = folder / (("axial" if axial else "sagittal") + f"{i:+}.png")
                img.save(path)
                files[path.name] = write_sidecar(path)
        put(
            folder / "sheet.json",
            {
                "files": files,
                "models": {
                    k: sealed(out / ((k if k != "original" else "assembly") + ".npz"))
                    for k in OPTIONS
                },
            },
        )


def vote(out, name):
    folder = out / name
    imgs = document(folder / "sheet.json")["files"]
    contents = []
    for f, digest in imgs.items():
        if Path(f).name != f or sealed(folder / f) != digest:
            raise ValueError("Changed panel")
        contents.extend(
            [{"type": "text", "text": f}, {"type": "image", "source": {"type": "file", "name": f}}]
        )
    req = {
        "system": BRIEF + " " + HINTS[name],
        "messages": [{"role": "user", "content": contents}],
        "tools": [],
        "model": "gpt-6.3-astra",
        "max_tokens": 2000,
    }
    provider = StandIn(
        ProviderConfig(kind="standin", model=req["model"], exchange_dir=folder, vision=True)
    )
    if (folder / "request-0001.json").exists():
        raise ValueError("Existing exchange")
    try:
        reply = provider.send(json.dumps(req).encode())
        decision = json.loads(reply.text)
        if (
            reply.calls
            or set(decision) != {"votes", "review"}
            or not isinstance(decision["votes"], str)
            or len(decision["votes"]) != 6
            or set(decision["votes"]) - set(CODES + "?")
            or not isinstance(decision["review"], list)
            or len(decision["review"]) != 6
            or not all(isinstance(m, str) for m in decision["review"])
        ):
            raise ValueError("Invalid ballot")
        decoded = [deck(name, i).get(c) for i, c in enumerate(decision["votes"])]
        bindings = {
            f: write_sidecar(folder / f)
            for f in ("request-0001.json", "response-0001.json", "sheet.json")
        }
        put(folder / "result.json", dict(decision, decoded=decoded, inputs=bindings))
        print(name, decoded)
    finally:
        provider.close()


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 2:
        prepare(Path(sys.argv[1]))
    else:
        vote(Path(sys.argv[1]), sys.argv[2])
