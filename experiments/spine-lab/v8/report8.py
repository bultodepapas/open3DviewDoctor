"""Private experiment notebook. Only general teaching material goes into the agent kit."""

import html
import json
import re
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from context8 import HERE, ROLES, cards
from guide8 import build
from reading8 import MUSCLE, STRUCTURE, reading

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar


def verified(path):
    verify_sidecar(path)
    return json.loads(path.read_text())


def table(head, rows):
    titles = "".join(f"<th>{html.escape(col)}</th>" for col in head)
    cells = "".join("<tr>" + "".join(f"<td>{val}</td>" for val in row) + "</tr>" for row in rows)
    return f'<div class="table"><table><thead><tr>{titles}</tr></thead><tbody>{cells}</tbody></table></div>'


def kit(out):
    build(out / "guide.html")
    write_sidecar(out / "guide.html")
    path = out / "v8-agent-kit.zip"
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.write(out / "guide.html", "guide.html")
        for name in ("context8.py", "guide8.py", "reading8.py", "template8.html", "AGENT-KIT.md"):
            archive.write(HERE / name, name)
        for item in [
            *sorted(HERE.glob("skills/*/SKILL.md")),
            *sorted(HERE.glob("skills/*/references/field.md")),
            *(HERE / "prompts" / (role + ".txt") for role in ROLES),
        ]:
            archive.write(item, item.relative_to(HERE))
    write_sidecar(path)


def report(out):
    stats = verified(out / "signal.json")
    scene = verified(out / "reopened.json")
    if verify_sidecar(out / "anatomia.blend") != scene["hash"]:
        raise ValueError("Blender scene mismatch")
    for path in [
        *HERE.glob("skills/*/SKILL.md"),
        *HERE.glob("skills/*/references/field.md"),
        *HERE.glob("prompts/*.txt"),
    ]:
        if path.name == "SKILL.md":
            key = "Skill " + path.parent.name + ".md"
        elif path.name == "field.md":
            key = "Field " + path.parents[1].name + ".md"
        else:
            key = "Prompt " + path.name
        if sha256_file(path) != scene["texts"][key]:
            raise ValueError("Scene and prompts differ")
    verify_sidecar(out / "viewer.html")
    test = []
    for role, label in (
        ("v7", "V7 reference"),
        ("brief", "V8 reader only"),
        ("full", "V8 reader with all guides"),
    ):
        run = verified(out / f"bench-{role}.json")
        test.append([label, f"{run['score']} / {run['total']}", len(run["unsafe"])])
    trace = verified(out / "trace.json")
    catalog = cards()
    refs = {
        url.split("#")[0]
        for _, body in catalog.values()
        for url in re.findall(r"\]\((https://[^)]+)\)", body)
    }
    frames = stats["frames"]
    detail = []
    counts = Counter()
    for name in dict.fromkeys(r["name"] for r in frames):
        views = [r for r in frames if r["name"] == name]
        r = views[0]
        usable = [k for view in views for k, m in view["regions"].items() if "rank" in m]
        counts.update(usable)
        detail.append(
            [
                html.escape(name),
                len(views),
                " / ".join(f"{v:g}" for v in r["timing"]),
                r["thickness"],
                len(usable),
            ]
        )
    links = []
    for k in sorted(counts):
        if not re.fullmatch(r"[A-Za-z0-9_]+", k):
            raise ValueError("Unexpected mesh name")
        code, _ = reading(k)
        display = (
            k.replace("intervertebral_disc", "Disc")
            .replace("vertebrae", "Vertebra")
            .replace("_", " ")
        )
        if k.split("_")[-1][:3] in MUSCLE and k not in STRUCTURE:
            display = catalog[code.split()[0]][0].split(" and ")[0] + " · " + k
        anchors = " ".join(f'<a href="guide.html#{i}">{i}</a>' for i in code.split())
        links.append([f'<a href="viewer.html#{k}">{display}</a>', counts[k], anchors])
    html_text = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Spine Lab · V8 experiment</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f6f8f6;color:#162f3a;font:16px/1.6 system-ui,sans-serif}}
main,nav{{max-width:995px;margin:auto;padding:22px 32px}}header{{background:#102932;color:white}}
nav,.links{{display:flex;gap:20px;flex-wrap:wrap}}nav b{{margin-right:auto}}nav a{{color:#84ebd6}}
a{{color:#006960;text-underline-offset:3px}}h1,h2{{letter-spacing:-.035em;line-height:1.14}}h1{{font-size:clamp(34px,5vw,52px);margin:20px 0}}
h2{{margin-top:38px}}p{{max-width:80ch}}.metric{{display:flex;flex-wrap:wrap;border-block:1px solid #c1d3cf;padding:15px 0;gap:22px;margin:26px 0}}
.metric span{{flex:1;min-width:120px;color:#36505a}}.metric b{{display:block;color:#006960;font-size:28px}}
.table{{overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left;font-size:14px}}
th,td{{border-bottom:1px solid #cfdbd7;padding:9px 12px}}th{{background:#e2ece9}}td a{{white-space:nowrap}}
details{{margin:16px 0}}summary{{cursor:pointer;color:#006960;font-weight:650}}
.note{{color:#465e68;font-size:14px}}code{{overflow-wrap:anywhere}}
@media(max-width:640px){{main,nav{{padding:14px 18px}}nav,.links{{gap:12px}}nav b{{width:100%}}}}
</style></head><body><header><nav><b>Spine Lab / V8 · Private experiment</b>
<a href="viewer.html">Linked viewer</a><a href="guide.html">Field guide</a></nav></header>
<main><h1>What changed in V8</h1>
<p>The experiment changes how the agent reads an image. It keeps the V7 candidate surfaces fixed so the comparison isolates the new context. The earlier baseline remains available. No new nerve, contact, organ or tissue layer has been inferred.</p>
<div class="metric"><span><b>{len(catalog)}</b>field notes</span><span><b>{len(refs)}</b>source pages</span>
<span><b>{len(frames)}</b>native planes</span><span><b>{len(frames) - stats["prior"]}</b>added T1 planes</span><span><b>{scene["parts"]}</b>guided meshes</span></div>
<div class="links"><a href="viewer.html">Explore the scan</a><a href="anatomia.blend" download>Blender scene</a>
<a href="v8-agent-kit.zip" download>Study-free agent kit</a></div>
<h2>How to check a structure</h2>
<p>Choose a mesh below. Switch off contours and compare the same physical point on T1 and T2.
Move one slice in either direction. Restore contours and check the second orientation.
Mint marks the frozen core, lilac marks contextual fragments and dashed amber marks the selected reference.
A missing slab leaves the observation unresolved. Muscle fragments end at their own coverage boundaries.</p>
<details><summary>Jump to a mesh and its reading checks</summary>{table(["Open in viewer", "Sampled planes", "Field notes"], links)}</details>
<h2>Two different readings</h2>
<p><b>Gray</b> refers to the nearest displayed pixel at the crosshair. Each stack uses its own 0.1–99.9 percentile window with clipping to 0–255. A displayed value depends on the window.</p>
<p><b>Interior</b> describes the estimated mesh on this entire plane. P is the percentile rank of the median, and the IQR endpoints give the ranks of its lower and upper quartiles. The reference distribution includes all original pixels of that frame, including background, before windowing. Tied values use their midrank.</p>
<p>For this exploration we retained pixels inside the mesh at the center and at ± one third of the plane spacing, then required an in-plane distance of at least 1.5 mm to the nearest excluded pixel center. We suppressed readouts below 12 pixels or on constant frames. These settings are experimental. Even a retained sample can mix tissues or reflect misregistration.</p>
<p>Field of view, coil sensitivity and sequence affect signal. Avoid comparing ranks across acquisitions. Leave physical disc density, mineral density, stiffness, hydration and muscle fat fraction unknown. See <a href="guide.html#S10">signal limits</a>, <a href="guide.html#B03">bone</a>, <a href="guide.html#B09">disc</a> and <a href="guide.html#M09">muscle</a>.</p>
<details><summary>Review the accepted acquisitions and sampling coverage</summary>
{table(["Stack", "Planes", "TR / TE / TI (ms)", "Slab (mm)", "Mesh-plane samples"], detail)}
<p class="note">Only accepted registrations are listed. A mesh-plane sample is a descriptive calculation, not an independent validation record. The extra T1 stacks are available in the web viewer only.</p></details>
<h2>Prompt experiment</h2>
{table(["Single synthetic run", "Policy matches", "False accepts"], test)}
<p>Each fresh local stand-in received the same invented proposals and tool schema. False accepts count inspection or measurement actions when the preset key required a hold or rejection. No study inputs were sent. This small deck cannot demonstrate superior reconstruction or clinical performance.</p>
<p>In a separate full-context test, the agent selected the intended guide ID and next check together on {trace["score"]["pair"]} of {trace["total"]} new operator requests. This tests use of supplied reading instructions. The key was fixed before the request and withheld from the agent.</p>
<h2>Geometry and Blender</h2>
<p>Two independent implementations checked {stats["verified_sections"]} additional nonempty mesh sections. The largest sampled vertex discrepancy was {stats["max_vertex_gap_mm"]:.2g} mm before web rounding. Both cutters use the same infinitesimal tie rule at mesh vertices. Agreement checks the computation only. Registration, contour placement and anatomy remain uncertain.</p>
<p>The reopened Blender scene retains {scene["planes"]} original image planes. Mesh, image and contour digests were preserved. In the Blender text editor, select <code>mr_review8.py</code> and press <b>Alt-P</b>. In Layout open <b>N → MR Review</b>, select an object and choose a topic. The panel is manual.</p>
<p class="note">Private visualization study. External atlas links in the field guide are optional. The study and its measurements stay outside the reusable kit.</p></main></body></html>"""
    target = out / "report.html"
    target.write_text(html_text)
    write_sidecar(target)


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    kit(dest)
    report(dest)
