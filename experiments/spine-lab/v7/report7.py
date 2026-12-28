"""Local review of a frozen trial. All numerical rows come from run records."""

import json
import re
import sys
import zipfile
from html import escape
from pathlib import Path

import numpy as np

from trasluz.core.hashing import verify_sidecar, write_sidecar

HERE = Path(__file__).resolve().parent


def paired(record, reference):
    def scores(tag):
        return np.array(
            [
                [r["on_edge"] - r["displaced"] for r in part["metrics"][tag]]
                for part in record["parts"].values()
            ]
        )

    if not record["parts"]:
        return None
    values = 100 * (scores("v7") - scores(reference)).mean(axis=0)
    if values.shape != (7,) or not np.all(np.isfinite(values)):
        raise ValueError("Incomplete registration sweep")
    return [float(values[0]), float(values.min()), float(values.max())]


def row(label, values):
    if values is None:
        return f'<tr><th>{label}</th><td colspan="3">Missing comparison</td></tr>'
    return (
        "<tr><th>"
        + label
        + "</th>"
        + "".join(f'<td class="{("pos" if v > 0 else "neg")}">{v:+.3f}</td>' for v in values)
        + "</tr>"
    )


def table(rows, header):
    return (
        f'<div class="scroll"><table><thead><tr><th>{header}</th><th>Original</th><th>Lowest</th><th>Highest</th></tr></thead><tbody>'
        + "".join(rows)
        + "</tbody></table></div>"
    )


def report(out):
    def read(name):
        path = out / (name + ".json")
        verify_sidecar(path)
        return json.loads(path.read_text())

    choice = read("selection")
    tag = choice["chosen_for_review"]
    validation = read("validation")
    if validation["selection"] != verify_sidecar(out / "selection.json"):
        raise ValueError("Different trial")
    app = read("comparison")
    if app["selection"] != validation["selection"]:
        raise ValueError("Unmatched comparison")
    fit = read("fit/fit")["info"]["variants"]
    legacy = read("legacy")
    scene = read("reopened")
    cross = read("v7_planes")["crosscheck"]
    if scene["hash"] != verify_sidecar(out / "anatomia.blend") or choice["inputs"][
        tag
    ] != verify_sidecar(out / "v7.npz"):
        raise ValueError("Changed review files")
    verify_sidecar(out / "anatomia.glb")
    verify_sidecar(out / "viewer.html")
    history = json.loads((out / "history.json").read_text())
    if not re.fullmatch("[0-9a-f]{40}", history["head"]):
        raise ValueError("Unexpected git revision")
    series = validation["series"]

    def name(n):
        return {"stir": "STIR", "t1": "T1 · selection"}.get(
            n, escape(n.upper().replace("AX", "Axial "))
        )

    winners = sum(paired(r, "v5")[0] > 0 for r in series.values() if r["parts"])
    primary = table([row(name(n), paired(r, "v5")) for n, r in series.items()], "V7 minus V5")
    second = table(
        [row(name(n), paired(r, "display")) for n, r in app["series"].items()], "V7 minus app"
    )
    trials = ""
    for key, v in fit.items():
        if not re.fullmatch("[a-z_]+", key):
            raise ValueError("Unexpected variant name")
        scores = choice["t1"]["summary"][key]["delta_vs_v5"]
        trials += f"<tr><th>{key.title()}{' · selected' if tag == key else ''}</th><td>{v['moved_vertices']:,}</td><td>{v['geometry']['max_mm']:.3f}</td><td>{100 * scores['nominal']:+.3f}</td><td>{100 * scores['low']:+.3f}</td></tr>"
    worst = legacy["parts"]["spinal_cord"]
    motion = fit[tag]["geometry"]["max_mm"]
    conclusion = (
        "Keep V5 as the reference"
        if validation["decision"] == "hold"
        else "Request an independent review"
    )
    preview = (
        '<a class="preview" href="viewer.html"><img src="desk.png" alt="Linked virtual spine, sagittal MRI and axial MRI"></a>'
        if (out / "desk.png").exists()
        else ""
    )
    with zipfile.ZipFile(out / "v7-source.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(HERE.iterdir()):
            if (
                not f.is_symlink()
                and f.is_file()
                and f.suffix in {".md", ".sh", ".py", ".html", ".js"}
            ):
                z.write(f, "experiments/spine-lab/v7/" + f.name)
    write_sidecar(out / "v7-source.zip")
    page = f"""<!doctype html><html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>V7 · Trial record</title>
<style>
:root{{color-scheme:dark;background:#0d171f;color:#eef5fa;font:16px/1.6 system-ui,-apple-system,sans-serif;--line:#304553;--mint:#7ce5cd;--sub:#b5cad6;scrollbar-color:#536c79 #0d171f}}
*{{box-sizing:border-box}}body{{margin:0 auto;padding:0 36px 34px;max-width:1220px}}nav,header,section,footer{{border-bottom:1px solid var(--line);padding:38px 0}}
nav,footer,.links{{display:flex;flex-wrap:wrap;align-items:center;gap:16px}}nav,footer{{padding:18px 0;justify-content:space-between}}a{{color:var(--mint);text-underline-offset:4px}}a:hover{{color:white}}:focus-visible{{outline:2px solid #ffd285;outline-offset:4px}}::selection{{background:var(--mint);color:#0d171f}}
nav b{{font-size:21px;letter-spacing:-.03em}}nav span,.pos,.k{{color:var(--mint)}}.links,footer,small{{font-size:14px}}.hero,.pair{{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:44px}}.hero{{grid-template-columns:1.13fr 1fr;min-height:480px}}.hero img{{width:100%;max-height:415px;object-fit:contain}}h1,h2,h3{{line-height:1.1;letter-spacing:-.035em;margin:12px 0 20px;font-weight:625;text-wrap:balance}}h1{{font-size:clamp(40px,4.6vw,64px)}}h2{{font-size:clamp(29px,3.4vw,41px)}}h3{{font-size:23px;letter-spacing:-.02em}}p,small{{color:var(--sub);max-width:75ch}}.k{{text-transform:uppercase;font-size:12px;font-weight:650;letter-spacing:.13em}}p{{margin:10px 0 17px}}b{{color:#f2f8fc}}.btn{{padding:10px 16px;background:var(--mint);color:#0c2525;text-decoration:none;border-radius:6px;font-weight:640}}.btn:hover{{background:#c2fff2;color:#081713}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;white-space:nowrap;font-size:15px;font-variant-numeric:tabular-nums}}td,th{{text-align:right;padding:12px;border-bottom:1px solid var(--line)}}th{{font-weight:550}}th:first-child{{text-align:left}}thead{{background:#172934;font-size:13px}}.neg{{color:#ffd097}}.pair{{align-items:start;margin:24px 0 0;gap:30px}}.pair>*{{min-width:0}}.preview img{{width:100%;display:block;border:1px solid var(--line);border-radius:11px;margin:26px 0 0}}small{{display:block;margin-top:12px}}.note{{border-left:3px solid var(--mint);background:#142733;padding:14px 18px;margin:22px 0}}code{{font-size:.93em;color:#e4f6f4}}.k+p{{margin-top:18px}}
@media(max-width:860px){{.pair,.hero{{grid-template-columns:1fr;gap:18px}}.hero img{{max-height:315px}}body{{padding:0 19px}}section,header{{padding:28px 0}}.links,nav{{gap:11px}}table{{font-size:14px}}td,th{{padding:10px 7px}}}}
</style></head><body>
<nav><b>Spine Lab <span>/ V7</span></b><div class="links"><a href="#build">Method</a><a href="#results">Comparisons</a><a href="history.html">Code history</a><a href="#review">Blender</a></div></nav>
<header class="hero"><div><div class="k">Vertebral surfaces · Private experiment</div><h1>What changed in V7?</h1>
<p>The new fit moved <b>{fit[tag]["moved_vertices"]:,} vertices</b> by up to <b>{motion:.2f} mm</b>. At the original alignment it improved edge agreement in {winners} of {len(series)} reserved series. Small changes in registration affected the ranking.</p>
<p><b>{conclusion}.</b> Inspect the V7 candidate on the same MRI planes as the earlier models.</p>
<div class="links"><a class="btn" href="viewer.html">Explore the model</a><a href="anatomia.blend" download>Blender scene</a><a href="anatomia.glb" download>GLB</a></div></div>
<a href="portrait.png"><img src="portrait.png" alt="Blender render of the lower vertebral surfaces, discs and sacrum"></a></header>
<section id="build"><div class="k">01 &nbsp; / &nbsp; Two workflows</div><h2>How the models came together</h2>
<div class="pair"><div><h3>Application and modelling bench</h3><p>The application transfers level-specific model labels to the acquired grids, refines contours with image edges and cuts the surface at an MRI plane. V7 uses those functions directly. The canal-based inspection regions adapt an unfinished worktree experiment.</p>
<p>The history includes {len(history["commits"])} local commits and {len(history["worktrees"])} worktrees. The mixed revision <code>{history["head"][:7]}</code> is the checkout snapshot. File paths identify workflows more reliably than the shared author label.</p>
<a href="history.html">Explore the change history and work in progress</a></div>
<div><h3>Spine Lab V5 and V6</h3><p>V5 contributed the reference surfaces, registered image planes and partial muscle and vessel layers. V6 contributed the edit checks, comparison to triangles, cross-view evidence map and registration tests.</p>
<p>V7 changes vertebrae only. It keeps discs, canal, cord, sacrum and contextual pieces fixed. It adds no inferred roots or contact labels. The original study and earlier runs remain separate.</p><a href="v7-source.zip" download>Download the extension for this repository</a></div></div>
{preview}
</section>
<section><div class="k">02 &nbsp; / &nbsp; Fitting and selection</div><h2>Three ways to follow a contour</h2>
<p>Contour follows the entire refined target. Consensus requires two agreeing views. Residual transfers only the local correction supplied by the edge refiner. The sagittal and coronal views informed all three fits. Only the T1 check ranked candidates that passed geometric checks.</p>
<div class="scroll"><table><thead><tr><th>Method</th><th>Moved vertices</th><th>Max · mm</th><th>T1 · pp</th><th>Lowest T1 · pp</th></tr></thead><tbody>{trials}</tbody></table></div>
<small>Selection averages the original and lowest T1 change from V5. The exact selection was frozen before the reserved comparison. pp means percentage points. <a href="selection.json">Selection data</a> · <a href="fit/fit.json">Fit observations</a> · <a href="preflight.json">Blender checks</a></small>
</section>
<section id="results"><div class="k">03 &nbsp; / &nbsp; Two matched comparisons</div><h2>Which model follows the image edges?</h2>
<p>The score counts the share of vertebral contours within 0.5 mm of a detected edge and subtracts the average for two controls shifted 1.5 mm. The same planes and vertebrae are compared at each pose. Positive differences favour V7.</p>
<div class="pair"><div>{primary}<small>Primary comparison with the V5 geometry used by V6. STIR and accepted axial T2 groups were reserved for this round. <a href="validation.json">Paired data</a></small></div><div>{second}<small>Comparison against the archived, level-specific app display. Requires planes shared by all three models, so the eligible set can change. This is an earlier output, not a new run of the latest app. <a href="comparison.json">Three-way data</a></small></div></div>
<div class="note">Each row compares the original registration with six shifts of ±0.5 mm along the patient axes. Lowest and highest are observed extremes across these seven poses. The same study provided all images. An edge can belong to adjacent tissue.</div>
<p>The separate pooled model matched all {legacy["matched_volumes"]} source volumes by hash. Its cord label spans {worst["coarse_extent_mm"][2]:.1f} mm along the superior axis, compared with {worst["v5_extent_mm"][2]:.1f} mm for the V5 label. Coverage and label definitions differ. Use the dashed overlays to see the disagreement without treating either model as ground truth.</p>
<div class="links"><a href="legacy.json">Pooled comparison</a><a href="distances.json">Surface distances</a><a href="support.json">Evidence counts</a><a href="regions.json">Regional peaks</a></div></section>
<section id="review"><div class="k">04 &nbsp; / &nbsp; Inspection</div><h2>Follow a vertex into the scan</h2>
<div class="pair"><div><h3>In the viewer</h3><p>Choose <b>Find a change</b> or click a surface. Switch the comparison to <b>App · by level</b> and use 2× zoom. Solid lines follow V7. Dashed lines follow the selected reference. Hide both to inspect the pixels alone.</p><p>The cursor marks a projected point within the slice thickness. The contour passes through its centre plane. A point can be inside the slab and away from that contour.</p></div>
<div><h3>In Blender</h3><p>Open <code>anatomia.blend</code>. Select <code>mr_review7.py</code> in the Scripting workspace and run it with Alt-P in the Text Editor. Return to Layout, press N and open <b>MR Review</b>. Use the front and posterior peak buttons on a vertebra.</p>
<p>Reopening verified {scene["parts"]} objects and {scene["planes"]} image planes. The VTK and application cutters agreed within {cross["max_vertex_gap_mm"]:.6f} mm at sampled section vertices across {cross["pairs"]} comparisons. This checks software consistency. It cannot establish anatomical accuracy.</p></div></div>
<small>Local Apple Silicon run · Blender {escape(scene["blender"])} · Experimental labels and incomplete structures · Keep these files private. <a href="reopened.json">Scene checks</a> · <a href="crosscheck.json">Section checks</a></small></section>
<footer><span>Spine Lab / V7</span><div class="links"><a href="viewer.html">Offline viewer</a><a href="history.html">Code review</a><a href="history.json">Commit inventory</a></div></footer>
</body></html>"""
    target = out / "report.html"
    target.write_text(page)
    write_sidecar(target)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
