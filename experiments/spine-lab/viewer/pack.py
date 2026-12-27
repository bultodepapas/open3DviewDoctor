"""Pack two sets of LPS meshes into a private, offline HTML comparison."""

import argparse
import base64
import gzip
import json
import re
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
THREE = ROOT / "web/vendor/three"
DESIGN = ROOT / "design"
KEY = re.compile(
    r"vertebrae_[CTL]\d+|intervertebral_disc_[CTL]\d+_[CTLS]\d+|sacrum|spinal_canal|spinal_cord"
)


def compressed(binary: bytes) -> str:
    return base64.b64encode(gzip.compress(binary, compresslevel=3, mtime=0)).decode("ascii")


def model(path: Path) -> dict:
    """Leave coordinates and winding untouched. Only package known parts, never source metadata."""
    parts = {}
    with np.load(path, allow_pickle=False) as arrays:
        for name in sorted(arrays.files):
            key = name.removesuffix("__v")
            if not name.endswith("__v"):
                continue
            if not KEY.fullmatch(key):
                raise ValueError("Unexpected part name")
            v = arrays[name].astype("<f4")
            f = arrays[key + "__f"]
            s = arrays.get(key + "__s")
            if v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.isfinite(v).all():
                raise ValueError(f"Invalid LPS coordinates for {key}")
            if (
                f.ndim != 2
                or f.shape[1] != 3
                or not len(f)
                or f.dtype.kind not in "iu"
                or f.min() < 0
                or f.max() >= len(v)
            ):
                raise ValueError(f"Invalid triangles for {key}")
            if s is not None and (s.shape != (len(v),) or not np.isin(s, [0, 1, 2]).all()):
                raise ValueError(f"Invalid slice support for {key}")
            # Group like bytes to compress without quantising the original float32 positions.
            raw = v.T.copy().view("u1").reshape(-1, 4).T.tobytes()
            raw += np.diff(f.astype("<i4").ravel(), prepend=np.int32(0)).astype("<i4").tobytes()
            if s is not None:
                raw += s.astype("u1").tobytes()
            parts[key] = {
                "n": len(v),
                "m": len(f),
                "support": s is not None,
                "buffer": compressed(raw),
            }
    if not parts:
        raise ValueError("No spine meshes found")
    return parts


def pack(base: Path, result: Path, output: Path):
    if output.suffix.lower() != ".html":
        raise ValueError("Output must be an HTML file")
    modules = [
        compressed((THREE / file).read_bytes())
        for file in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    html = (HERE / "viewer.html").read_text()
    html = html.replace("/*TOKENS*/", (DESIGN / "tokens.css").read_text())
    html = html.replace("<!--ICONS-->", (DESIGN / "icons.svg").read_text())
    html = html.replace("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->")
    html = html.replace("/*MODULES*/", json.dumps(modules))
    html = html.replace("/*VIEWER*/", (HERE / "viewer.js").read_text())
    payload = json.dumps([model(base), model(result)], separators=(",", ":"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=output.parent, encoding="utf-8", delete=False) as f:
        f.write(html.replace("<!--MODELS-->", payload))
    Path(f.name).replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pack(args.base, args.result, args.output)
