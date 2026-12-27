"""Write everything derived from design/tokens.json. Standard library only.

    python design/build.py           write the files
    python design/build.py --check   exit 1 if a file is missing or out of date

Written: design/tokens.css, design/icons.svg, design/palette.svg and the copy of the
tokens that ships inside the Python package.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from contact_sheet import contact_sheet, icon_shapes

HERE = Path(__file__).resolve().parent
PHRASES = HERE.parent / "src/trasluz/explain/resources/phrases.json"
PACKAGE_COPY = HERE.parent / "src/trasluz/design/resources/tokens.json"
FOCUS_RING = """\
/* The ring is two-tone so that it shows on any surface and on the images. */
:focus-visible {
  outline: var(--focus-ring-width) solid var(--ui-focus);
  outline-offset: var(--focus-ring-offset);
  box-shadow: 0 0 0 var(--focus-ring-casing) var(--ui-focus-casing);
}
"""
BANNER = "Generated from design/tokens.json by design/build.py. Do not edit."


def _name(*parts: str) -> str:
    return "--" + "-".join(p.replace("_px", "").replace("_", "-") for p in parts)


def _px(value: float) -> str:
    return f"{value:g}px"


def _dash(values: list[float] | None) -> str:
    return " ".join(f"{v:g}" for v in values) if values else "none"


def _items(mapping: dict):
    return ((k, v) for k, v in mapping.items() if not k.startswith("$"))


def _theme(tokens: dict, theme: str) -> dict[str, str]:
    ui, scene = tokens["ui"], tokens["scene"]
    out = {_name("ui", k): v for k, v in ui["colour"][theme].items()}
    out |= {_name("elevation", k): v for k, v in ui["elevation"][theme].items()}
    out["--scene-background"] = scene["background"][theme]
    out["--scene-background-edge"] = scene["background_edge"][theme]
    line = "_light" if theme == "light" else ""
    out["--scene-line"] = scene["selection"][f"line{line}"]
    out["--scene-casing"] = scene["selection"][f"casing{line}"]
    out["--scene-ink"] = scene["ink"][theme]
    out["--scene-edge"] = scene["edge"][theme]
    return out


def _fixed(tokens: dict) -> dict[str, str]:
    ui, scene, cut = tokens["ui"], tokens["scene"], tokens["slice"]
    out: dict[str, str] = {}
    for key, system in _items(tokens["anatomy"]["systems"]):
        out[_name("system", key)] = system["colour"]
    font = ui["font"]
    out |= {_name("font", k): v for k, v in font["family"].items()}
    out |= {_name("text", k): v for k, v in font["size"].items()}
    out |= {_name("line-height", k): str(v) for k, v in font["line_height"].items()}
    out |= {_name("weight", k): str(v) for k, v in font["weight"].items()}
    out["--measure"] = font["measure"]
    out |= {_name("body-size", k): f"var(--text-{v})" for k, v in font["body_size"].items()}
    out |= {_name("space", k): v for k, v in ui["space"].items()}
    out |= {_name("radius", k): v for k, v in ui["radius"].items()}
    out |= {_name("focus-ring", k): _px(v) for k, v in ui["focus_ring"].items()}
    out |= {_name("target", k): _px(v) for k, v in _items(ui["target"])}
    out |= {_name("layer", k): str(v) for k, v in ui["layer"].items()}
    sheet = ui["sheet"]
    out |= {"--sheet-peek": _px(sheet["peek_px"]), "--sheet-half": sheet["half"]}
    out["--sheet-full"] = sheet["full"]
    out |= {_name("panel", k): v for k, v in ui["panel"].items()}
    for name in ("selection", "hover"):
        s = scene[name]
        out |= {_name("scene", name, k): _px(v) if k.endswith("_px") else v for k, v in _items(s)}
    out["--slice-background"] = cut["background"]
    out["--slice-text"] = cut["text"]
    out["--slice-outline-width"] = _px(cut["outline"]["width_px"])
    out["--slice-outline-selected-width"] = _px(cut["outline_selected"]["width_px"])
    for key, state in _items(tokens["state"]):
        out[_name("state", key, "border-style")] = state["chip_border_style"]
        if state["silhouette"]:
            out[_name("state", key, "dash")] = _dash(state["silhouette"]["dash_px"])
    return out


def _motion(tokens: dict, reduced: bool) -> dict[str, str]:
    motion = tokens["ui"]["motion"]
    steps = ("fast", "base", "slow", "camera")
    out = {_name("motion", k): motion["reduced"] if reduced else motion[k] for k in steps}
    return out if reduced else out | {"--motion-easing": motion["easing"]}


def _block(selector: str, values: dict[str, str], indent: str = "") -> str:
    lines = "".join(f"{indent}  {k}: {v};\n" for k, v in values.items())
    return f"{indent}{selector} {{\n{lines}{indent}}}\n"


def css(tokens: dict) -> str:
    light, dark = _theme(tokens, "light"), _theme(tokens, "dark")
    scheme = {"color-scheme": "light"}, {"color-scheme": "dark"}
    root = _fixed(tokens) | _motion(tokens, False) | light | scheme[0]
    parts = [
        f"/* {BANNER} */\n",
        _block(":root", root),
        "@media (prefers-color-scheme: dark) {\n"
        + _block(':root:not([data-theme="light"])', dark | scheme[1], "  ")
        + "}\n",
        _block(':root[data-theme="dark"]', dark | scheme[1]),
        "@media (prefers-reduced-motion: reduce) {\n"
        + _block(":root", _motion(tokens, True), "  ")
        + "}\n",
        FOCUS_RING,
    ]
    return "\n".join(parts)


def icons(tokens: dict) -> str:
    symbols = "".join(
        f'  <symbol id="{key}" viewBox="0 0 24 24">{icon_shapes(shapes, "currentColor")}</symbol>\n'
        for key, shapes in _items(tokens["icons"])
    )
    return f'<svg xmlns="http://www.w3.org/2000/svg">\n  <!-- {BANNER} -->\n{symbols}</svg>\n'


def labels() -> dict[str, dict[str, tuple[str, str]]]:
    """Tier and state wording from the approved phrases, plus the mark for partial."""
    phrases = json.loads(PHRASES.read_text(encoding="utf-8"))
    out = {
        part: {k: (v["en"], v["es"]) for k, v in phrases[part].items()}
        for part in ("tier", "state")
    }
    out["state"]["partial"] = ("Continues beyond the scan", "Continúa más allá del estudio")
    return out


def outputs() -> dict[Path, str]:
    source = (HERE / "tokens.json").read_text(encoding="utf-8")
    tokens = json.loads(source)
    return {
        HERE / "tokens.css": css(tokens),
        HERE / "icons.svg": icons(tokens),
        HERE / "palette.svg": contact_sheet(tokens, labels()),
        PACKAGE_COPY: source,
    }


def main() -> int:
    stale = [
        p for p, t in outputs().items() if not p.is_file() or p.read_text(encoding="utf-8") != t
    ]
    if "--check" in sys.argv[1:]:
        for path in stale:
            print(f"out of date: {path}", file=sys.stderr)
        return 1 if stale else 0
    for path, text in outputs().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
