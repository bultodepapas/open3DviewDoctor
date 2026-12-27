"""Package the two V4 renderers with fixed V5 inputs and an optional movement map."""

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "v4"), str(HERE.parent)]
from round3_fit import clone

from trasluz.core.hashing import verify_sidecar, write_sidecar


def patch(html, source, target):
    if source not in html:
        raise ValueError("Viewer template changed: " + source[:32])
    return html.replace(source, target)


def publish(path, html):
    path.write_text(html)
    write_sidecar(path)


def anatomy(out):
    from anatomy import pack

    with tempfile.TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        clone(out / "layers4.npz", folder / "previous.npz")
        clone(out / "combined.npz", folder / "combined.npz")
        pack(folder)
        html = (folder / "anatomia.html").read_text()
    for a, b in [
        ("Versión 4", "Versión 5"),
        ("Versión 3", "Versión 4"),
        ("Comparar V3 y V4", "Comparar"),
        ("V3 no incluye", "V4 no incluye"),
        ("</nav>", '<button id="motion" aria-pressed="false">Cambios</button></nav>'),
        (
            '<div id="screen">',
            """<div id="screen"><div id="scale" hidden>Movimiento V4 → V5 · mm
        <div style="height:6px;margin:6px 0 3px;background:linear-gradient(90deg,#314454,#1ec5bc,#ffcf61)"></div>
        <div style="display:flex;justify-content:space-between"><span>0</span><span>0,11</span><span>0,22</span></div></div>""",
        ),
        (
            "</style>",
            """#scale{position:absolute;z-index:3;bottom:.7rem;left:.7rem;padding:9px 12px;
        background:#0c1e2df2;color:white;font-size:12px;border-radius:8px;pointer-events:none}</style>""",
        ),
        (
            "  refresh();\n  layout();",
            (HERE / "movement.js").read_text() + "\n  refresh();\n  layout();",
        ),
    ]:
        html = patch(html, a, b)
    publish(out / "anatomia.html", html)


def project(base, out):
    from synthetic import pack

    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        for f in ["previous.npz", "acquisition.json", "blender5.npz"]:
            clone(out / f, work / ("blender4.npz" if f == "blender5.npz" else f))
        pack(base, work)
        file = work / "proyeccion.html"
        verify_sidecar(file)
        html = file.read_text()
        for a, b in [(">V4<", ">V5<"), (">V3<", ">V4<"), ('"V4" : "V3"', '"V5" : "V4"')]:
            html = patch(html, a, b)
        publish(out / file.name, html)
        publish(out / "projection.json", (work / "projection.json").read_text())


if __name__ == "__main__":
    {"anatomy": anatomy, "project": project}[sys.argv[1]](*map(Path, sys.argv[2:]))
