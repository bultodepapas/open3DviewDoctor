"""Show only the training views. Contrast is a local cue, never a tissue label."""

import numpy as np
from controls import ALIASES, DECK, KEYS, SOURCES, N, affine_of, matching, median
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import map_coordinates
from session import VISIBLE, image_at

from trasluz.simulate.section import Plane, contours, resampled


def training(cards):
    for name in ("source", "ax3", "ax4", "ax5"):
        n = sum(k == name for k, i in cards)
        offsets = VISIBLE if name == "source" else ((-1, 1) if name == "ax5" else (0,))
        for s in offsets:
            yield (name, 1 + n // 2 + s)


def permitted(base, cards):
    result = {}
    for name, i in training(cards):
        im = image_at(base, cards, name, i)
        m = np.asarray(cards[name, i]["matrix"])
        result[name, i] = Plane(np.asarray(im, dtype=float).T, m, float(np.linalg.norm(m[:3, 2])))
    return result


def axial(views, meshes=None):
    canvas = Image.new("RGB", (4 * 320, 350), "#101920")
    dr = ImageDraw.Draw(canvas)
    for j, ((name, i), plane) in enumerate((k, v) for k, v in views.items() if k[0] != "source"):
        im = Image.fromarray(plane.image.T.astype("uint8")).resize((316, 316)).convert("RGB")
        if meshes is not None:
            pen = ImageDraw.Draw(im)
            for mesh in meshes.values():
                for xy in contours(mesh, plane):
                    pen.line(
                        [tuple(q) for q in ((xy + 0.5) * 316 / plane.image.shape - 0.5)],
                        fill="#ffbc62",
                        width=2,
                    )
        canvas.paste(im, (j * 320, 0))
        dr.text(
            (j * 320 + 10, 320),
            f"T2 axial {j + 1}",
            font=ImageFont.load_default(size=15),
            fill="#9ddace",
        )
    return canvas


def contrast(mesh, plane, shift=0):
    # Absolute difference across an outline on displayed greys. No score from absent sections.
    samples = []
    for line in contours(mesh, plane, shift):
        points, normal = resampled(line, plane.pitch, 0.65)
        delta = 0.8 * normal / plane.pitch
        a, b = points + delta, points - delta
        good = np.all(
            (np.minimum(a, b) >= 0) & (np.maximum(a, b) < np.asarray(plane.image.shape) - 1), axis=1
        )
        vals = [map_coordinates(plane.image, x[good].T, order=1) for x in (a, b)]
        samples.extend(abs(vals[0] - vals[1]))
    return round(float(np.mean(samples)), 1) if len(samples) >= 16 else None


def cues(meshes, views):
    rows = []
    for k in KEYS:
        mesh = meshes[k]
        sag = [contrast(mesh, p) for (name, _), p in views.items() if name == "source"]
        axial = []
        for h in (-0.25, 0, 0.25):
            vals = [contrast(mesh, p, h) for (name, _), p in views.items() if name != "source"]
            available = [v for v in vals if v is not None]
            axial.append(round(float(np.mean(available)), 1) if available else None)
        rows.append({"sag": sag, "ax": axial})
    return rows


def ballot(lib, cards, views):
    affine = affine_of(cards)
    scores = {k: cues(matching(doc, affine), views) for k, doc in {**lib, "Z": median(lib)}.items()}
    return [
        {key: scores["Z" if key == "Z" else DECK[i][key]][i] for key in ALIASES + "Z"}
        for i in range(N)
    ]


def shape_index(lib):
    # Only offer numerical controls in local file-mediated tool results.
    return {k: {"bands": lib[k]["bands"], "waists": lib[k]["waists"]} for k in SOURCES}


def candidates(lib, cards, views, blind):
    """Contact sheet of central profiles. Keep the deck stable within each level."""
    docs = {**lib, "Z": median(lib)}
    affine = affine_of(cards)
    planes = [p for (k, _), p in views.items() if k == "source"]
    centre = planes[len(planes) // 2]
    cuts = {k: [contours(m, centre) for m in matching(d, affine).values()] for k, d in docs.items()}
    keys = (ALIASES if blind else SOURCES) + "Z"
    sheet = Image.new("RGB", (245 * len(keys), 132 * N), "#101920")
    draw = ImageDraw.Draw(sheet)
    for i in range(N):
        lines = [a for d in cuts.values() for a in d[i]]
        if not lines:
            continue
        lo, hi = np.vstack(lines).min(0) - 6, np.vstack(lines).max(0) + 6
        scale = min(240 / (hi[0] - lo[0]), 105 / (hi[1] - lo[1]))
        for j, k in enumerate(keys):
            name = DECK[i][k] if blind and k != "Z" else k
            left, top = j * 245, i * 132
            im = (
                Image.fromarray(centre.image.T.astype("uint8"))
                .transform(
                    (240, 105),
                    Image.Transform.AFFINE,
                    (1 / scale, 0, lo[0], 0, 1 / scale, lo[1]),
                    Image.Resampling.BILINEAR,
                )
                .convert("RGB")
            )
            pen = ImageDraw.Draw(im)
            for line in cuts[name][i]:
                pen.line([tuple((p - lo) * scale) for p in line], fill="#ffc572", width=2)
            sheet.paste(im, (left, top + 22))
            draw.text(
                (left + 6, top + 1),
                f"{i + 1}    {k}",
                font=ImageFont.load_default(size=16),
                fill="#8cedda",
            )
    return sheet
