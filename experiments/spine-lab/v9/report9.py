"""Build a reusable methods reader and a separate private results page."""

import html
import json
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from trasluz.core.hashing import verify_sidecar, write_sidecar

HERE = Path(__file__).resolve().parent
SKILL = HERE / "skills/mr-surface-review"
TOPICS = {
    "B": ("blender", "Blender"),
    "G": ("geometry", "Geometry"),
    "I": ("imaging", "MRI"),
    "T": ("transfer", "Quality checks"),
}
USED = {
    "B01",
    "B02",
    "B03",
    "B04",
    "B06",
    "B07",
    "B11",
    "B12",
    "G01",
    "G02",
    "G03",
    "G04",
    "G07",
    "G08",
    "G10",
    "G11",
    "G12",
    "I01",
    "I02",
    "I04",
    "I05",
    "I06",
    "I08",
    "I10",
    "I11",
    "I12",
    "T01",
    "T02",
    "T03",
    "T04",
    "T05",
    "T06",
    "T07",
    "T08",
}
NAMES = {
    "smooth": "Blender Smooth",
    "paired": "Paired Smooth",
    "laplace": "Laplacian",
    "hc": "HC correction",
    "bilateral": "Bilateral",
    "signal": "Image field",
    "hybrid": "Hybrid",
}
CSS = """
*{box-sizing:border-box}body{margin:0;font:16px/1.57 system-ui,sans-serif;background:#f6f8f6;color:#162e35;font-variant-numeric:tabular-nums}
main,nav{max-width:1120px;padding:20px 35px;margin:auto}header{background:#102831;color:white}
nav,.tools{display:flex;align-items:center;gap:16px;flex-wrap:wrap}nav b{margin-right:auto}nav a{color:#91efd7}
a{color:#006d60;text-underline-offset:3px}h1,h2,h3,p{margin:0}h1{font-size:clamp(34px,4.1vw,52px);letter-spacing:-.048em;line-height:1.1;margin:15px 0}
h2{line-height:1.22;letter-spacing:-.026em;font-size:26px;margin:35px 0 10px}p{max-width:83ch;margin:10px 0 17px}
.hero{display:grid;grid-template-columns:1.25fr 1fr;align-items:center;background:#142f37;color:#edf9f6;margin:0 -35px;padding:20px 35px;gap:15px}
.hero img{width:100%;max-height:355px;object-fit:contain}.hero a{color:#9aefdc}small{color:#036c60;font:600 12px/1.6 ui-monospace,monospace;letter-spacing:.07em;text-transform:uppercase}.hero small{color:#ffcd94}
.table{overflow:auto;margin-top:13px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:right;padding:9px 13px;border-bottom:1px solid #d0dcd7;white-space:nowrap}td:first-child,th:first-child{text-align:left}th{background:#e1ece8}tr.selected{background:#d2f3e9;font-weight:660}
.neg{color:#983e21}.pos{color:#03695e}.note{font-size:14px;color:#51676f}.grid{display:grid;grid-template-columns:1fr 1fr;gap:0 34px}
article{padding:22px 0;border-top:1px solid #c9d9d7;scroll-margin:15px}article:target{background:#d5f2e9;padding-inline:12px}
article h2{font-size:21px;margin-top:4px}.tools{gap:9px}button,input{padding:10px 13px;font:inherit;background:white;color:#123b43;border:1px solid #aac2bd;border-radius:6px;font-size:14px}button{cursor:pointer}button[aria-pressed=true]{background:#076c62;color:white}input{min-width:0;flex:1 1 180px}pre{font:14px/1.55 ui-monospace,monospace;white-space:pre-wrap}summary{cursor:pointer;color:#006d60;font-weight:600;padding:12px 0}
@media(max-width:750px){.grid,.hero{grid-template-columns:1fr}.hero{margin:0 -18px;padding:20px 18px}.hero img{max-height:230px}main,nav{padding:16px 18px}nav{gap:10px}nav b{width:100%}td,th{padding:8px 10px}}
"""
FILTER = """
const input=document.querySelector('#search'),buttons=document.querySelectorAll('button[data-key]'),items=[...document.querySelectorAll('article')];
let key='';
function filter(){
  for(const b of buttons)b.setAttribute('aria-pressed',String(b.dataset.key===key));
  for(const item of items)item.hidden=!((key==='used'?item.dataset.used==='1':item.id.startsWith(key))&&item.textContent.toLowerCase().includes(input.value.trim().toLowerCase()));
  document.querySelector('#total').textContent=items.filter(x=>!x.hidden).length+' of '+items.length+' techniques';
}
for(const b of buttons)b.onclick=()=>{key=b.dataset.key;filter()};
input.oninput=filter; filter();
"""


def save(out, name, title, links, content):
    path = out / (name + ".html")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>Spine Lab · {title}</title><style>{CSS}</style></head><body>
<header><nav><b>Spine Lab / V9</b>{links}</nav></header><main>{content}</main></body></html>"""
    path.write_text(page)
    write_sidecar(path)


def research(out):
    notes = []
    urls = set()
    for prefix, (name, group) in TOPICS.items():
        text = (SKILL / "references" / (name + ".md")).read_text()
        for index, card in enumerate(re.split("^## ", text, flags=re.MULTILINE)[1:], 1):
            title, body = card.strip().split("\n", 1)
            code, label = title.split(" · ", 1)
            if code != f"{prefix}{index:02}":
                raise ValueError("Missing reference")
            match = re.search(r"\]\((https://[^)]+)\)", body)
            url = match.group(1).split("#")[0]
            if url in urls:
                raise ValueError("Duplicate reference")
            urls.add(url)
            body = re.sub(
                r"\[([^]]+)\]\((https://[^)]+)\)",
                r'<a href="\2" rel="noreferrer" target="_blank">\1</a>',
                html.escape(body),
            )
            status = "Applied or adapted" if code in USED else "Further exploration"
            notes.append(
                f'<article id="{code}" data-used="{int(code in USED)}"><small>{code} · {group} · {status}</small><h2>{html.escape(label)}</h2><p>{body}</p></article>'
            )
    if len(notes) != 44:
        raise ValueError("Incomplete research")
    buttons = "".join(
        f'<button data-key="{k}">{label}</button>' for k, (_, label) in TOPICS.items()
    )
    prompts = html.escape((SKILL / "prompts.txt").read_text())
    save(
        out,
        "research",
        "Methods",
        "<span>Offline methods library</span>",
        f"""
<h1>From MRI to Blender</h1>
<p>Explore {len(notes)} methods from technical manuals, research papers and engineering studies. Each note links to its source. The applied tag identifies a principle used in this experiment. Several methods were adapted to the local mesh and acquisition geometry. Printed-model and phantom studies inform controls only.</p>
<details><summary>Three prompts for the review team</summary><pre>{prompts}</pre></details>
<div class="tools"><button data-key="">All</button>{buttons}<button data-key="used">Applied</button>
<input id="search" type="search" placeholder="Filter by ID or topic" aria-label="Filter notes"></div>
<p id="total" class="note" aria-live="polite"></p><div class="grid">{"".join(notes)}</div><script>{FILTER}</script>""",
    )
    kit = out / "v9-agent-kit.zip"
    with ZipFile(kit, "w", ZIP_DEFLATED) as z:
        z.write(out / "research.html", "research.html")
        for p in [
            SKILL / "SKILL.md",
            SKILL / "prompts.txt",
            *sorted(SKILL.glob("references/*.md")),
        ]:
            z.write(p, p.relative_to(SKILL.parent))
        prior = HERE.parent / "v8/skills"
        for name in ("mr-signal", "mr-bone-disc", "mr-muscle-map", "mr-neurovascular"):
            for item in ("SKILL.md", "references/field.md"):
                path = prior / name / item
                z.write(path, path.relative_to(prior))
    write_sidecar(kit)


def table(cols, rows, chosen=None):
    head = "".join(f"<th>{col}</th>" for col in cols)
    body = ""
    for row in rows:
        cls = "selected" if row[0] == chosen else ""
        body += f'<tr class="{cls}">' + "".join(f"<td>{item}</td>" for item in row) + "</tr>"
    return f'<div class="table"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def change(value):
    css = "neg" if value < 0 else "pos"
    return f'<span class="{css}">{value:+.3f}</span>'


def read(out, name):
    path = out / (name + ".json")
    verify_sidecar(path)
    return json.loads(path.read_text())


def report(out):
    for item in [
        "portrait.png",
        "anatomia.glb",
        "viewer.html",
        "guide.html",
        "research.html",
        "v9-agent-kit.zip",
    ]:
        verify_sidecar(out / item)
    scene = read(out, "reopened")
    fit = read(out, "selection")
    reserve = read(out, "validation")
    slabs = read(out, "slabs")
    audit = read(out, "audit")
    sections = read(out, "sections")
    recipes = read(out, "recipes")
    checks = read(out, "inspection_all")
    if (
        scene["hash"] != verify_sidecar(out / "anatomia.blend")
        or not scene["inputs"]["candidate"]
        == sections["combined"]
        == checks["digest"]
        == verify_sidecar(out / "combined.npz")
        or not reserve["selection"]
        == audit["selection"]
        == sections["selection"]
        == verify_sidecar(out / "selection.json")
        or fit["recipes"] != verify_sidecar(out / "recipes.json")
        or slabs["validation"] != verify_sidecar(out / "validation.json")
        or not all(r["passed"] for r in checks["mixes"].values())
    ):
        raise ValueError("Output verification failed")
    chosen = fit["chosen"]
    candidates = []
    for tag, label in NAMES.items():
        r = recipes["stats"][tag].values()
        scores = [
            change(100 * fit["t1"][f]["summary"][tag]["change"]["nominal"])
            for f in ("vertebrae", "discs")
        ]
        candidates.append(
            [
                label,
                *scores,
                f"{max(v['roughness_pct'] for v in r):+.2f}%",
                f"{max(v['max_mm'] for v in r):.3f}",
                change(fit["ranking_pp"][tag]) if tag in fit["ranking_pp"] else "Excluded",
            ]
        )
    rows = []
    depths = []
    for key, series in reserve["series"].items():
        for f, z in series.items():
            label = key.upper() + " · " + f
            if not z["summary"]:
                rows.append([label, 0, "—", "—", "—"])
                continue
            c = z["summary"]["v9"]["change"]
            rows.append(
                [
                    label,
                    len(z["matched"]),
                    *[change(100 * c[t]) for t in ("nominal", "low", "high")],
                ]
            )
            band = slabs["series"][key][f]
            if band["mean_pp"] is not None:
                depths.append([label, len(band["by_part"]), *map(change, band["mean_pp"])])
    part_rows = []
    for k, s in recipes["stats"][chosen].items():
        item = audit["surface"][k]
        title = (
            k.replace("intervertebral_disc_", "Disc ")
            .replace("vertebrae_", "Vertebra ")
            .replace("_", "–")
        )
        part_rows.append(
            [
                f'<a href="viewer.html#{k}">{title}</a>',
                s["moved"],
                f"{s['max_mm']:.3f}",
                f"{item['hd95_mm']:.3f}",
                f"{s['volume_pct']:+.3f}%",
                f"{s['roughness_pct']:+.2f}%",
            ]
        )
    outcome = "Keep the reference" if reserve["decision"] == "hold" else "Ready for further review"
    links = '<a href="viewer.html">Open viewer</a><a href="research.html">Methods</a><a href="guide.html">MRI guide</a>'
    save(
        out,
        "report",
        "Experiment",
        links,
        f"""
<div class="hero"><div><small>Experimental · {outcome}</small>
<h1>V9 surface comparison</h1>
<p>The {NAMES[chosen].lower()} candidate won the T1 comparison among eligible variants. Its score varied across reserved acquisitions. Use V8 as the reference and switch to V9 to inspect the proposed changes.</p>
<p>{scene["keyed_parts"]} of {scene["parts"]} surfaces changed. The largest vertex movement was {scene["max_motion_mm"]:.3f} mm. This is a design limit on movement. Anatomical error remains unknown.</p>
<div class="tools"><a href="anatomia.blend" download>Blender</a><a href="anatomia.glb" download>GLB</a><a href="v9-agent-kit.zip" download>Agent kit</a></div></div>
<a href="portrait.png"><img src="portrait.png" alt="Cycles rendering of the lower segment, showing estimated bone and disc surfaces"></a></div>
<h2>1 · Compare development candidates</h2>
<p>All candidates share V8 triangle indices, a local motion mask and protected interfaces. The hybrid combines screened MRI edge offsets, two Blender smoothing and expansion pairs and a bilateral filter. The relative weights were fixed before the reserve comparison.
See <a href="research.html#G02">G02</a>, <a href="research.html#G04">G04</a> and <a href="research.html#T01">T01</a>.</p>
{table(["Variant", "Bone Δ (pp)", "Disc Δ (pp)", "Worst roughness Δ", "Max mm", "Rank score (pp)"], candidates, NAMES[chosen])}
<p class="note">The two Δ columns use nominal T1 registration. Score is the share of supported contour length within 0.5 mm of an edge minus the mean for two contours displaced by 1.5 mm. Differences are V9 variant minus V8 in percentage points (pp). The ranking averages nominal and worst change over both families. A roughness increase above 4% on any piece excludes the recipe.</p>
<h2>2 · Inspect reserved acquisitions</h2>
<p>The candidate was frozen before this comparison. Each row uses the same part and slice indices across endpoints and seven poses, with equal weight per part. Minimum and maximum include six shifts of 0.5 mm along the patient axes. Positive numbers favor the candidate. Negative numbers favor the reference.</p>
{table(["Acquisition", "Parts", "Nominal Δ (pp)", "Minimum", "Maximum"], rows)}
<p class="note">The review rule requires positive change and a positive margin over displaced controls in both families at every pose on every reserved series. The stacks belong to the same examination and earlier experiments have seen them. This is a sensitivity analysis only.</p>
<details><summary>How much does the depth within a slice matter?</summary>
<p>For this separate calculation the same acquired pixels are compared with the center and two sections offset by one third of the nominal thickness. Only sections present at every depth are included. Changes to the matched set can shift the center result relative to the table above.</p>
{table(["Acquisition", "Parts", "−⅓ slab (pp)", "Center (pp)", "+⅓ slab (pp)"], depths)}</details>
<h2>3 · Inspect individual surfaces</h2>
<p>Select a structure, then switch between V8 and V9. Use Other version to add the alternate contour. Switch off the slice band and contours for a clean read. The color scale for V9 motion shows actual displacement without exaggerating the geometry. The V8 signal ranks and evidence labels remain frozen.</p>
{table(["Structure", "Moved vertices", "Max mm", "HD95 mm", "Volume Δ", "Roughness Δ"], part_rows)}
<p class="note">Moved vertices exceed 0.00001 mm of indexed motion. HD95 is the larger of the two area-weighted 95th percentiles of sampled point-to-triangle distances with a 1 mm subdivision limit. It compares two revisions. Roughness is the root mean square of the normal offset from the one-ring centroid.</p>
<h2>4 · Reopen the evidence</h2>
<p>Blender {scene["blender"]} reopened the candidate and checked the reference, midpoint and final positions for triangle crossings. The maximum coordinate discrepancy at the candidate endpoint was {scene["max_vertex_mm"]:.3g} mm. Two section engines agreed on {sections["checks"]} nonempty cuts across {sections["frames"]} native planes. These are numerical checks.</p>
<p>In Blender run <b>mr_review9.py</b> from the Text Editor with Alt-P. In Layout open <b>N → MR Review</b>. Use Show V8 or Show V9 and select a piece. The scene retains {scene["planes"]} image cards. The browser also includes the T1 planes. The sampled midpoint does not establish safety for arbitrary intermediate states.</p>
<p class="note">Private visualization experiment. Only the general methods reader and the agent kit are independent of the study. No clinical interpretation is provided.</p>""",
    )


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    research(dest)
    report(dest)
