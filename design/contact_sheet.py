"""The palette and the tier and state legend as one SVG picture. Standard library only."""

from __future__ import annotations

from html import escape

_CELL, _ROW, _LEFT = 92, 62, 212
_PER_ROW = 7
_HALF = _LEFT + _PER_ROW * _CELL + 20


def icon_shapes(shapes: list[dict], colour: str) -> str:
    out = []
    for s in shapes:
        dash = f' stroke-dasharray="{s["dash"]}"' if "dash" in s else ""
        fill = colour if s.get("fill") else "none"
        out.append(
            f'<path d="{s["d"]}" fill="{fill}" stroke="{colour}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
    return "".join(out)


def _text(x: float, y: float, body: str, fill: str, size: int = 11, weight: int = 400) -> str:
    return (
        f'<text x="{x:g}" y="{y:g}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}">{escape(body)}</text>'
    )


def _short(key: str) -> str:
    for long, brief in (("vertebrae_", "vert "), ("intervertebral", "intervert"), ("_", " ")):
        key = key.replace(long, brief)
    return key if len(key) <= 16 else key[:15] + "…"


def _hatch(pattern_id: str, angle: float, pitch: float, width: float, colour: str) -> str:
    return (
        f'<pattern id="{pattern_id}" width="{pitch:g}" height="{pitch:g}" '
        f'patternUnits="userSpaceOnUse" patternTransform="rotate({angle:g})">'
        f'<path d="M0 0H{pitch:g}" stroke="{colour}" stroke-width="{2 * width:g}"/></pattern>'
    )


def _palette(tokens: dict, theme: str, x0: float, y0: float) -> tuple[str, float]:
    anatomy, scene = tokens["anatomy"], tokens["scene"]
    ink, edge = scene["ink"][theme], scene["edge"][theme]
    out, y = [], y0
    for system, info in anatomy["systems"].items():
        rows = [k for k, v in anatomy["structures"].items() if v["system"] == system]
        out.append(f'<rect x="{x0 + 14}" y="{y}" width="26" height="26" rx="4" fill="{info["colour"]}" stroke="{edge}"/>')
        out.append(_text(x0 + 48, y + 12, info["label"]["en"], ink, 12, 600))
        out.append(_text(x0 + 48, y + 26, info["label"]["es"], ink, 11))
        for n, key in enumerate(rows):
            cx, cy = x0 + _LEFT + (n % _PER_ROW) * _CELL, y + (n // _PER_ROW) * _ROW
            colour = anatomy["structures"][key]["colour"]
            # Neighbours in a sequence are drawn touching: that is how they are seen.
            out.append(f'<rect x="{cx}" y="{cy}" width="{_CELL}" height="34" fill="{colour}" stroke="{edge}"/>')
            out.append(_text(cx + 2, cy + 47, _short(key), ink, 10))
        y += max(1, -(-len(rows) // _PER_ROW)) * _ROW + 6
    return "".join(out), y


def _sample(x: float, y: float, fill: str, overlay: str, extra: str = "") -> str:
    shape = f'cx="{x + 45}" cy="{y + 32}" rx="42" ry="28"'
    over = f'<ellipse {shape} fill="url(#{overlay})"/>' if overlay else ""
    return f'<ellipse {shape} {fill}/>{over}<ellipse {shape} fill="none" {extra}/>'


def _legend(tokens: dict, theme: str, x0: float, y0: float, phrases: dict) -> str:
    scene = tokens["scene"]
    ink, edge = scene["ink"][theme], scene["edge"][theme]
    base = tokens["anatomy"]["systems"]["urinary"]["colour"]
    plain = f'stroke="{edge}" stroke-width="{scene["edge"]["width_px"]}"'
    out = [_text(x0 + 14, y0, "Tier: the surface. State: the silhouette. Partial: the cut face.", ink, 13, 600)]
    y = y0 + 16
    for n, tier in enumerate("ABCD"):
        t = tokens["tier"][tier]
        surface, x = t["surface"], x0 + 14 + n * 212
        fill = f'fill="{surface.get("colour", base)}" fill-opacity="{surface["opacity"]}"'
        overlay = "" if tier == "A" else f"{surface['pattern']}-{theme}"
        out.append(_sample(x, y, fill, overlay, plain))
        out.append(f'<g transform="translate({x + 96},{y + 4})">{icon_shapes(tokens["icons"][t["icon"]], ink)}</g>')
        out.append(_text(x + 126, y + 21, f"Tier {tier}", ink, 12, 600))
        out.append(_text(x, y + 78, phrases["tier"][tier][0], ink, 10))
        out.append(_text(x, y + 92, phrases["tier"][tier][1], ink, 10))
    y += 116
    for n, key in enumerate(("consistent", "check_with_care", "not_reliable", "partial")):
        x = x0 + 14 + n * 212
        spec = tokens["partial"] if key == "partial" else tokens["state"][key]
        if key == "not_reliable":
            out.append(_text(x + 12, y + 36, "(nothing drawn)", ink))
        elif key == "partial":
            cut = f"M{x + 60} {y + 6.4}A42 28 0 1 0 {x + 60} {y + 57.6}z"
            out.append(f'<path d="{cut}" fill="{base}" {plain}/>')
            out.append(f'<ellipse cx="{x + 60}" cy="{y + 32}" rx="9" ry="25.6" fill="{base}"/>')
            width = spec["cut_edge"]["width_px"]
            out.append(f'<ellipse cx="{x + 60}" cy="{y + 32}" rx="9" ry="25.6" fill="url(#cut_hatch-{theme})" stroke="{ink}" stroke-width="{width}"/>')
        else:
            line, s = plain, spec["silhouette"]
            if s:
                dash = " ".join(f"{v:g}" for v in s["dash_px"])
                line = f'stroke="{ink}" stroke-width="{s["width_px"]}" stroke-dasharray="{dash}"'
            out.append(_sample(x, y, f'fill="{base}"', "", line))
        out.append(f'<g transform="translate({x + 96},{y + 4})">{icon_shapes(tokens["icons"][spec["icon"]], ink)}</g>')
        out.append(_text(x, y + 78, phrases["state"][key][0], ink, 10))
        out.append(_text(x, y + 92, phrases["state"][key][1], ink, 10))
    return "".join(out)


def _patterns(tokens: dict, theme: str) -> str:
    ink = tokens["scene"]["ink"]["light"]
    p = tokens["pattern"]
    lines = p["slice_lines"]
    out = _hatch(f"slice_lines-{theme}", 0, lines["min_spacing_px"], lines["width_px"], ink)
    for name in ("diagonal_hatch", "cut_hatch"):
        out += _hatch(f"{name}-{theme}", p[name]["angle_deg"], p[name]["pitch_px"], p[name]["width_px"], ink)
    cross = p["cross_hatch"]
    pitch, width = cross["pitch_px"], 2 * cross["width_px"]
    # On the dark background a tier D surface is mostly background, so its lines are light.
    line = tokens["scene"]["ink"][theme]
    return out + (
        f'<pattern id="cross_hatch-{theme}" width="{pitch}" height="{pitch}" '
        f'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<path d="M0 0H{pitch}M0 0V{pitch}" stroke="{line}" stroke-width="{width:g}"/></pattern>'
    )


def contact_sheet(tokens: dict, phrases: dict) -> str:
    """``phrases`` maps tier and state keys to their (English, Spanish) labels."""
    body, height = [], 0.0
    for n, theme in enumerate(("light", "dark")):
        x0 = n * _HALF
        cells, y = _palette(tokens, theme, x0, 54)
        legend = _legend(tokens, theme, x0, y + 24, phrases)
        height = y + 270
        body.append((x0, theme, cells + legend))
    background = tokens["scene"]["background"]
    size = f'width="{2 * _HALF}" height="{height:g}" viewBox="0 0 {2 * _HALF} {height:g}"'
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" {size} font-family="system-ui, sans-serif">',
        "<title>Palette, tiers and states on the light and the dark scene background</title>",
        "<defs>" + "".join(_patterns(tokens, t) for t in ("light", "dark")) + "</defs>",
    ]
    for x0, theme, content in body:
        out.append(f'<rect x="{x0}" y="0" width="{_HALF}" height="{height:g}" fill="{background[theme]}"/>')
        out.append(_text(x0 + 14, 30, f"Structure colours, {theme} background", tokens["scene"]["ink"][theme], 18, 600))
        out.append(content)
    return "\n".join([*out, "</svg>"]) + "\n"
