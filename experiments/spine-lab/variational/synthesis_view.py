"""An offline comparison of the frozen recipe and previous estimates."""

import csv
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

import numpy as np
import synthesis_challenge as challenge
import synthesis_local as local
import synthesis_model as model
import synthesis_trial as trial
import ten_core
import ten_report
import ten_view
from inputs import sealed
from reference import put

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti

PANEL = local.HERE / "synthesis_evidence.html.in"
NAMES = {
    **ten_report.NAMES,
    "adaptive": "Adaptive 19",
    "average": "Equal average",
    "cubic": "Cubic contrast",
    "synthesis": "Synthesis 20",
}
NOTES = {
    **ten_report.NOTES,
    "adaptive": "Combine Gaussian mixture and tensor diffusion using local contrast.",
    "average": "Give the Gaussian mixture and tensor diffusion equal weight.",
    "cubic": "Apply three bounded contrast and residual updates.",
    "synthesis": "Correct Adaptive 19 with two scales of curvature, local contrast and agreement with the measured slabs.",
}
CASES = {
    **ten_report.CASES,
    "faint_parallel": "Faint ring · parallel",
    "faint_oblique": "Faint ring · oblique",
    "texture_parallel": "Texture · parallel",
    "texture_oblique": "Texture · oblique",
}

STYLE = """
:root{scroll-padding-top:1.5rem}
nav,.filters{display:flex;align-items:center;flex-wrap:wrap;gap:.5rem 1.25rem}
nav{margin:1rem 0 .75rem}nav a{font-size:.9rem}
#results{font-weight:600}.filters{margin:1.25rem 0}
.filters label{display:grid;gap:.3rem}
.resultgrid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:2.5rem}
.resultgrid h3{margin:0 0 .6rem;font-size:1.02rem}
.change{display:grid;grid-template-columns:1fr 1fr 5.2rem;align-items:center;gap:.5rem;min-height:2.3rem;font-size:.88rem;border-bottom:1px solid var(--line)}
.change span:first-child{color:var(--ink)}
.change span:last-child{text-align:right}
.track{height:100%;position:relative}
.track:before{content:"";position:absolute;left:50%;background:#8da3bb;height:100%;width:1px}
.track i{position:absolute;top:calc(50% - 4px);height:8px;background:currentColor;border-radius:1px}
.loss{color:#ffb580}.gain{color:#80dec7}
#bounds,.note{font-size:.85rem}.note{margin:.95rem 0 0}
#validation td,#validation th{padding:.33rem .5rem}
@media(max-width:1060px){.resultgrid{grid-template-columns:minmax(0,1fr);gap:1.25rem}}
@media(max-width:720px){.filters{display:grid;grid-template-columns: repeat(2,minmax(0,1fr));gap:.6rem}
.filters select,.filters label{min-width:0;width:100%}.filters select{padding:.4rem .2rem}
.filters label:last-child{grid-column:1/-1}.change{font-size:.8rem;grid-template-columns:1.35fr 1fr 4.3rem}
#validation td,#validation th{font-size:.77rem;padding:.3rem .2rem}
#validation button{font-size:.77rem;text-align:left}nav{gap:.5rem 1rem}}
"""


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")


def evidence(data):
    return (
        PANEL.read_text()
        .replace("/*REPORT*/", encode(data["suites"]))
        .replace("/*NAMES*/", encode({k: NAMES[k] for k in trial.METHODS}))
        .replace("/*CASES*/", encode(CASES))
    )


def start(stream, meta, *, report=None, surface=None):
    private = surface is not None
    if private != (meta["scores"] is not None) or private == (report is not None):
        raise ValueError("Different display context")
    methods = local.METHODS if private else trial.METHODS
    meta["names"] = {k: NAMES[k] for k in methods}
    meta["notes"] = {k: NOTES[k] for k in methods}
    title = "Synthesis 20 · " + ("Volume comparison" if private else "Synthetic validation")
    if private:
        if not surface or Path(surface).name != surface or surface in (".", ".."):
            raise ValueError("Expected sibling surface package")
        sibling = "../" + quote(surface, safe="") + "/"
        links = (
            '<nav><a href="synthesis.nii.gz">New volume</a><a href="scene.blend">Blender scene</a>'
            f'<a href="{sibling}review.html">Surface review</a><a href="{sibling}informe.html">GOLD comparison</a>'
            '<a href="recipe.json">Recipe</a></nav>'
            "<p>The Blender scene retains the verified version 18 surface. The new estimate changes grayscale only.</p>"
        )
    else:
        links = ""
    page = ten_view.PAGE.read_text()
    for old, new in (
        ("Compare reconstructions", title),
        ("</style>", STYLE + "</style>"),
        ('<p id="intro">', links + '<p id="intro">'),
        (
            '<a href="comparison.html" id="results">View synthetic results</a>',
            '<a href="#audit" id="results">Withheld slices</a>'
            if private
            else '<a href="#validation" id="results">Compare errors</a>',
        ),
        ('$("results").hidden=true;', ""),
        (
            '$("first").value="fusion";$("second").value="tensor";',
            '$("first").value="adaptive";$("second").value="synthesis";',
        ),
        ('$("case").value="shell"', '$("case").value="texture_oblique"'),
        (
            "All ten methods start from the Fusion 16 estimate.",
            "Synthesis 20 starts from the Adaptive 19 estimate.",
        ),
        ("</main>", ("" if private else evidence(report)) + "</main>"),
        ("/*DATA*/", encode(meta)),
    ):
        if old not in page:
            raise ValueError("Missing template slot")
        page = page.replace(old, new)
    before, end = page.split("<!--VOLUMES-->")
    stream.write(before)
    return end


def gallery(stream):
    report = trial.verify()
    spec = model.load()
    with (model.FOLDER / "scores.csv").open() as f:
        scores = {
            (int(r["seed"]), r["case"], r["method"]): float(r["inserted"])
            for r in csv.DictReader(f)
        }
    seed = trial.SUITES["challenge"][0][0]
    for case in challenge.CASES:
        ref, others, actual, _ = challenge.scene(seed, case)
        p = ten_core.prepare(ref, others)
        truth = np.moveaxis(actual, 0, -1)
        if case == challenge.CASES[0]:
            meta = ten_view.header(
                truth.shape, p.spacing[[1, 2, 0]], {k: CASES[k] for k in challenge.CASES}
            )
            meta["seed"] = seed
            end = start(stream, meta, report=report)
        if list(truth.shape) != meta["shape"] or not np.allclose(
            p.spacing[[1, 2, 0]], meta["spacing"]
        ):
            raise ValueError("Unmatched simulation grid")
        ten_view.embed(stream, case, "truth", truth)
        for k, x in trial.estimates(p, spec).items():
            diff = abs(x - actual)[np.arange(len(x)) % 3 != 0]
            if not np.isclose(diff.mean(), scores[seed, case, k], atol=1e-7, rtol=1e-5):
                raise ValueError("Result changed in viewer")
            ten_view.embed(stream, case, k, np.moveaxis(x, 0, -1))
    stream.write(end)


def stamps():
    return {
        p.name: sha256_file(p)
        for p in (
            Path(__file__),
            ten_view.PAGE,
            local.HERE / "ten_view.py",
            local.HERE / "ten_report.py",
        )
    }


def private(out):
    code = stamps()
    info = local.check(out)
    lo, hi = info["window"]
    surface = info["surface_run"]
    if not hi > lo or Path(surface).name != surface or surface in ("", ".", ".."):
        raise ValueError("Invalid release")
    for k in ("review.html", "informe.html"):
        if sealed(out.parent / surface / k) != info["geometry"]["files"][k]:
            raise ValueError("Unmatched review")
    page = out / "review.html"
    with page.open("x") as stream:
        for k in local.METHODS:
            v = load_nifti(out / (k + ".nii.gz"))
            if k == "linear":
                shape, affine = v.shape, v.affine
                end = start(
                    stream,
                    ten_view.header(shape, v.spacing, {"local": "Local study"}, info["scores"]),
                    surface=surface,
                )
            if shape != v.shape or not np.allclose(affine, v.affine):
                raise ValueError("Different display grids")
            ten_view.embed(stream, "local", k, (v.data - lo) / (hi - lo))
        stream.write(end)
    if code != stamps() or info != local.check(out):
        raise ValueError("Changed release")
    put(
        out / "viewer.json",
        {"run": sealed(out / "run.json"), "page": write_sidecar(page), "code": code},
    )
    print("Verified offline viewer")


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 1:
        with (model.FOLDER / "comparison.html").open("w") as f:
            gallery(f)
    elif len(sys.argv) == 2:
        private(Path(sys.argv[1]))
    else:
        raise SystemExit("Pass a private synthesis folder or no argument for the synthetic report")
