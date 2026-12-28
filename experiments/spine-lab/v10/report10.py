"""Generate a private, offline decision record and a case-independent kit."""

import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fusion10 import HERE, LABELS, group, verified, verify_sidecar
from report9 import CSS, change, table

from trasluz.core.hashing import write_sidecar

STYLE = (
    CSS
    + """
body{background:#f4f7f5}nav,main{max-width:1180px}
nav{padding-block:15px}header{background:#10232b}
.hero{grid-template-columns:1.2fr 1fr;padding-block:18px 24px;background:radial-gradient(circle at 77% 42%,#2d545b,#132e37 42%);border-radius:0 0 16px 16px}
.hero img{max-height:410px}.hero a.action{background:#8eecd4;color:#092b2d;border-radius:7px;text-decoration:none;padding:10px 16px;font-weight:650}
.tools{margin-top:20px;gap:18px}.hero p{max-width:49ch;color:#e3efed}
.hero h1{font-size:clamp(34px,4.4vw,55px);max-width:16ch}
.data{display:flex;gap:28px;flex-wrap:wrap;margin-top:21px}
.data b{font-size:23px;line-height:1.2;color:#c4fff2;display:block;font-weight:580}.data span{font-size:13px;color:#cee3de}
h2{margin-top:38px}.table{border-radius:8px;border:1px solid #d0dcd7}
.table table{background:#fff}tr:hover td{background:#f1f9f7}
td,th{font-size:14px}td a{text-underline-offset:3px}
.table tr:last-child td{border-bottom:none}
.table th:first-child,.table td:first-child{position:sticky;left:0;background:#e8f1ed;font-weight:580}
.table td:first-child{background:#f8fbf9}
summary{color:#075950;font-weight:650;cursor:pointer;margin:20px 0}
details{padding:0 18px;margin:17px 0;background:#e5efeb;display:flow-root;border-radius:10px}
details[open]{padding-bottom:8px}.note{max-width:99ch}section{scroll-margin-top:20px}
figure{margin:0;border-radius:14px;background:radial-gradient(ellipse at 50% 40%,#38555c,#132b34);padding:20px}
figure img{display:block;width:100%;max-height:360px;object-fit:contain}figcaption{font-size:13px;text-align:center;margin:10px auto 0;color:#d5e3e5}
.review{display:grid;grid-template-columns:1.2fr 1fr;align-items:center;gap:36px;margin-top:36px}
.review h2{margin:5px 0 10px}footer{border-top:1px solid #cfded9;margin-top:38px;padding:20px 0}
@media(max-width:750px){.review,.hero{grid-template-columns:minmax(0,1fr);gap:20px}.hero img{max-height:230px}.data{gap:16px}.tools{gap:15px}td,th{font-size:13px}.hero{padding-top:30px}.data b{font-size:20px}.hero h1{font-size:36px}}
"""
)


def kit(out):
    previous = out.parent / "round9"
    package = previous / "v9-agent-kit.zip"
    if verify_sidecar(package) != verified(previous / "manifest.json")["files"][package.name]:
        raise ValueError("Unverified methods")
    path = out / "v10-agent-kit.zip"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive, ZipFile(package) as prior:
        for name in prior.namelist():
            if name != "research.html" and (
                not name.startswith("mr-")
                or ".." in name
                or Path(name).suffix not in {".txt", ".md"}
            ):
                raise ValueError("Unexpected kit entry")
            archive.writestr(name, prior.read(name))
        for name in ("SKILL.md", "prompts.txt"):
            src = HERE / "skills/mr-surface-selection" / name
            archive.write(src, src.relative_to(HERE / "skills"))
    write_sidecar(path)


def label(key):
    return (
        key.replace("vertebrae_", "Bone ")
        .replace("intervertebral_disc_", "Disc ")
        .replace("_", "–")
    )


def acquisition(name):
    return "Axial T2 · " + name.upper() if name.startswith("ax") else "Sagittal " + name.upper()


def link(key, text, view=""):
    fragment = key + ("/" + view if view else "")
    return f'<a href="viewer.html#{fragment}">{text}</a>'


def delta(row):
    a, b = row["values"]["fusion"], row["values"]["v8"]
    return a[0][0] - b[0][0]


def signed(value):
    return "0.000" if abs(value) < 0.0005 else change(value)


def matrix(sel, score, meta, geom):
    rows = []
    series = score["series"]
    names = sorted(series, key=lambda s: (s.startswith("ax"), s != "t1", s))
    for key, choice in sel["choices"].items():
        src = choice["source"]
        trial = meta["details"][key]["trials"][src]
        cells = [
            link(key, label(key)),
            LABELS[src],
            f"{trial['max_mm']:.3f}",
            f"{geom['surface'][key]['hd95_mm']:.3f}",
        ]
        for name in names:
            row = series[name].get(key)
            cells.append("—" if not row else link(key, signed(delta(row)), name))
        rows.append(cells)
    return table(["Part", "V10 source", "Peak mm", "HD95 mm", *[k.upper() for k in names]], rows)


def comparisons(score):
    comp = score["comparison"]
    rows = []
    for name, values in comp["v8"].items():
        for cohort in ("vertebrae", "discs"):
            row = [acquisition(name) + " · " + cohort]
            if cohort not in values:
                rows.append([*row, 0, *["—"] * 5])
                continue
            info = values[cohort]
            row.extend(
                [
                    info["parts"],
                    *[signed(comp[r][name][cohort]["pp"][0]) for r in ("v5", "v8", "v9")],
                    signed(info["pp"][1]),
                    signed(info["pp"][2]),
                ]
            )
            rows.append(row)
    return table(["Group", "Parts", "vs V5", "vs V8", "vs V9", "−¼ vs V8", "+¼ vs V8"], rows)


def evidence(score, sel):
    terms = []
    for key in sel["choices"]:
        for name, records in score["series"].items():
            if key in records:
                terms.append((delta(records[key]), key, name))
    if not terms:
        return "No matched audit section was available."

    def describe(term):
        value, k, s = term
        return link(k, f"{label(k)} on {s.upper()} ({value:+.3f} pp)", s)

    return f"The largest decline was {describe(min(terms))}. The largest gain was {describe(max(terms))}. Each link opens a matched slice with V8 dashed in amber."


def check(out):
    docs = {
        f: verified(out / (f + ".json"))
        for f in (
            "pool",
            "selection",
            "validation",
            "sections",
            "reopened",
            "inspection_all",
            "audit",
            "recipes",
        )
    }
    scene = docs["reopened"]
    inspection = docs["inspection_all"]
    sign = verify_sidecar(out / "selection.json")
    combined = verify_sidecar(out / "combined.npz")
    if (
        scene["hash"] != verify_sidecar(out / "anatomia.blend")
        or docs["pool"]["parent"] != verify_sidecar(out.parent / "round9/manifest.json")
        or docs["recipes"]["pool"] != verify_sidecar(out / "pool.json")
        or docs["selection"]["recipes"] != verify_sidecar(out / "recipes.json")
        or docs["selection"]["frozen"] != verify_sidecar(out / "fusion.npz")
        or any(docs[d]["selection"] != sign for d in ("sections", "validation", "audit"))
        or docs["sections"]["cuts"] != verify_sidecar(out / "v10_cuts.npz")
        or docs["sections"]["pack"] != verify_sidecar(out / "v10.pack")
        or any(
            d != combined
            for d in (
                scene["inputs"]["candidate"],
                inspection["digest"],
                docs["sections"]["combined"],
            )
        )
        or docs["audit"]["shared_voxels"] != 0
        or set(inspection["mixes"]) != {"0.0", "0.5", "1.0"}
        or not all(v["passed"] for v in inspection["mixes"].values())
        or inspection["intersections"]
        or any(inspection["self_contacts"].values())
    ):
        raise ValueError("Unverified derivative")
    for path in (
        "anatomia.glb",
        "detail.png",
        "portrait.png",
        "viewer.html",
        "guide.html",
        "research.html",
    ):
        verify_sidecar(out / path)
    return docs


def report(out):
    docs = check(out)
    kit(out)
    choices, meta, score = docs["selection"], docs["pool"], docs["validation"]
    scene, sections, geo = docs["reopened"], docs["sections"], docs["audit"]
    trials = sum(len(a["trials"]) for a in meta["details"].values())
    n = scene["changed_parts"]
    targets = scene["keyed_parts"]
    bones = sum(
        group(k) == "vertebrae" and q["source"] != "v8" for k, q in choices["choices"].items()
    )
    status = (
        "Keep V8 as the reference"
        if score["decision"] == "hold"
        else "Candidate for further review"
    )
    rows = [
        [
            LABELS[tag],
            sum(tag in r["trials"] for r in meta["details"].values()),
            sum(tag in r["eligible_pp"] for r in choices["choices"].values()),
            sum(tag == r["source"] for r in choices["choices"].values()),
        ]
        for tag in LABELS
    ]
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>Spine Lab / V10 · Surface review</title><style>{STYLE}</style></head><body>
<header><nav><b>Spine Lab / V10</b><a href="#matrix">By part</a><a href="#audit">Audit</a>
<a href="research.html">Blender methods</a><a href="guide.html">MRI guide</a></nav></header><main>
<div class="hero"><div><small>Experimental · {status}</small>
<h1>One spine, selected part by part</h1>
<p>The assembly combines nine earlier experiments. It changes {bones} vertebral surfaces and {n - bones} discs. The other {targets - n} eligible parts retain their V8 shape. All {scene["parts"] - targets} context surfaces stay fixed.</p>
<div class="data"><span><b>{trials}</b>Alternatives</span><span><b>{sections["frames"]}</b>MRI planes</span><span><b>{scene["max_motion_mm"]:.2f} mm</b>Peak movement</span></div>
<div class="tools"><a class="action" href="viewer.html">Open 3D viewer ↗</a><a href="anatomia.blend" download>Blender</a><a href="anatomia.glb" download>GLB</a></div></div>
<a href="portrait.png"><img src="portrait.png" alt="Oblique Cycles render of vertebral, disc and sacral surfaces"></a></div>
<section id="matrix"><small style="display:block;margin-top:32px">01 / Native MRI sections</small><h2 style="margin-top:6px">Where do the views disagree?</h2>
<p>{evidence(score, choices)}</p>
<p>Choose a part to isolate it, or open a number to inspect a matching image. Each value is the V10 change in edge agreement against V8 in percentage points (pp), averaged over matched profiles by their physical length at the center plane. Positive values favor V10. A dash means insufficient common coverage.</p>
{matrix(choices, score, meta, geo)}
<p class="note">The linked slice represents the matched set. Its crosshair centers the outline for navigation. The value covers the set, so it cannot localize an error at the crosshair. Peak movement follows an indexed vertex. HD95 is the larger area-weighted 95th percentile of sampled distances to the opposite mesh, in either direction. Neither measurement establishes anatomical accuracy.</p>
<details><summary>Which candidates reached the final model?</summary>
<p>V1–V7 contribute motion along V8 surface normals, limited by local support and protected gaps. V8 preserves the V7 reference. V9 contributes the hybrid and bilateral surfaces. V10 tests a median of distinct histories and a local blend that reduces the influence of conflicting motions. Duplicate or stationary alternatives are removed before ranking.</p>
{table(["Proposal", "Distinct parts", "Eligible", "Selected"], rows)}
<p>We compared odd-numbered slices across candidates, weighting the center 60% and each offset 20%. Axial stacks share one family vote. A positive central mean, positive overall depth mean and two positive family votes are required. The score favors a positive worst family, penalizes motion and excludes roughness increases above 4%. The unchanged reference remains available.</p></details>
</section>
<section id="audit"><h2>02 / Audit against earlier models</h2>
<p>After freezing the assembly we compared even-numbered slices. The first three score columns use center sections. The last two shift the section by a quarter of the slice thickness in each direction while retaining the same acquired pixels. Differences are in pp, with equal weight per matched part.</p>
{comparisons(score)}
<p class="note">We measure the proportion of sampled contour length within 0.5 mm of a strong edge and subtract the mean for two controls shifted by 1.5 mm. The review rule requires both part families and positive change against V8 for every series and depth. Missing support also blocks promotion. Earlier experiments used these acquisitions. Alternating slices provide a retrospective check within this examination.</p>
</section>
<div class="review"><div><small>03 / Blender {scene["blender"]}</small><h2>Inspect the saved geometry</h2>
<p>In the Blender Text Editor, select <b>mr_review10.py</b> and run it with Alt-P. In Layout, open <b>N → MR Review</b>. Switch between Show V8 and Show V10. Select a changed part and inspect its largest movement.</p>
<p>The reopened model has {scene["parts"]} surfaces and {scene["planes"]} MRI cards. The viewer adds T1 planes and the V9 endpoint. Its source colors show V10 selection. The signal ranks and evidence labels still describe V8.</p>
<p class="note">No triangle crossings were detected at either endpoint or the midpoint. Other intermediate states remain unchecked. Two section methods agreed across {sections["checks"]} nonempty cuts, with a maximum vertex gap of {sections["max_vertex_gap_mm"]:.2g} mm. The largest discrepancy after reopening V10 was {scene["max_vertex_mm"]:.2g} mm. These are numerical checks.</p></div>
<figure><a href="detail.png"><img src="detail.png" alt="Close-up of the lower vertebral segment and two disc surfaces"></a><figcaption>Lower segment · Posterolateral view · Cycles</figcaption></figure></div>
<footer><div class="tools"><a href="v10-agent-kit.zip" download>English agent kit</a><a href="v10-source.zip" download>V10 source</a>
<a href="selection.json">Selection data</a><a href="validation.json">Audit data</a><a href="manifest.json">File checksums</a></div>
<p class="note">Private visualization experiment. The meshes represent estimated boundaries. Limited soft-tissue fragments remain context. Individual roots, compression and diagnoses have not been established. Keep the images, model, viewer and results private.</p></footer>
</main></body></html>"""
    path = out / "report.html"
    path.write_text(html)
    write_sidecar(path)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
