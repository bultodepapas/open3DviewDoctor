"""Add reversible, indexed V9 geometry, synchronized sections and slab intersections to V8."""

import json
import re
import sys
from pathlib import Path

import numpy as np
from compare9 import frozen
from fit9 import HERE, parent, read, verified, verify_sidecar, write_sidecar
from link import coverage, point_to_show
from link8 import THREE, adapt, checked, compressed, program, template
from round3_fit import clone


def html9():
    ui = template()
    ui = adapt(
        ui,
        [
            ("V8 signal review", "V9 surface comparison"),
            ("/ V8</span>", "/ V9</span>"),
            ("Signal review · Frozen V7 geometry", "Experimental · MRI comparison"),
            ("Motion vs V5", "V9 motion"),
            ("Edge evidence", "V8 evidence"),
            (
                '<div class="line">\n<div class="group">',
                """<div class="line">
     <div class="group"><div class="switch" role="group" aria-label="Geometry">
       <button data-layer="v7" aria-pressed="false">V8</button>
       <button data-layer="v9" aria-pressed="true">V9</button></div>
       <label><input id="wire" type="checkbox">Wire</label>""",
            ),
            ("V7 contours", '<span id="contourLabel">V9 contours</span>'),
            (
                "background:var(--mint);vertical-align:middle",
                "background:#d7acff;vertical-align:middle",
            ),
            (".soft-key{color:#e7adfb}", ".soft-key{color:#f7a5ae}"),
            (
                '<a href="guide.html" target=',
                '<a href="research.html" target="_blank" rel="noreferrer">Methods ↗</a><a href="guide.html" target=',
            ),
            (
                '<option value="v5">',
                '<option value="other">Other version</option><option value="v5">',
            ),
            (
                '<button id="raw">Hide contours</button>',
                """<button id="raw">Hide contours</button>
     <label title="Shared field of the two oriented planes and nominal slice thickness"><input id="slab" type="checkbox" checked>Slice band</label>""",
            ),
            (
                '<button id="front">',
                '<button id="peak9" disabled>Part peak</button><button id="front">',
            ),
            (
                "<!--LICENSE-->",
                '<script id="v9" type="text/plain"><!--v9--></script>\n<!--LICENSE-->',
            ),
            (
                "Gray uses a separate window per stack. P ranks the selected mesh interior within one frame. Signal is uncalibrated. All contours are estimates.",
                "Violet band · other slice thickness. P · V8 interior rank in this frame. Gray uses a stack-specific window. All contours are estimates.",
            ),
            (
                "</style>",
                """.switch{border-radius:7px;background:#091319;padding:3px;display:flex;gap:3px}
     .switch button{border:0;min-height:30px;padding:6px 13px;background:transparent}
     .switch button[aria-pressed=true]{background:var(--mint)}
     #slab{accent-color:#c5aff4}.work label{color:#d1bcfc}
     @media(max-width:620px){.strip .group{flex-wrap:wrap}.work label{font-size:13px}header .group{gap:8px}}
     </style>""",
            ),
        ],
    )
    return ui


def script9():
    base = program()
    js = adapt(
        base,
        [
            (
                "const fields={soft:",
                """let layer='v9',indexed=null;
  const label9=()=>layer==='v9'?'V9':'V8';
  const fields={v9:await read('v9'),soft:""",
            ),
            (
                "delete u.data;",
                """delete u.data;
    u.v7=new Float32Array(buf,0,3*n);
    u.v9=new Float32Array(buf,12*(n+m)+5*n+(4-n%4)%4,3*n);""",
            ),
            ("const pos=new Float32Array(buf,0,3*n)", "const pos=u.v9.slice()"),
            ("u.motion[i]*20", "u.motion[i]*12.5"),
            ("0.10 mm", "0.16 mm"),
            ("other?'#ffbf6f':'#61ffda'", "other?'#ffbf6f':(layer==='v9'?'#d7acff':'#61ffda')"),
            ("ctx.strokeStyle='#e7adfb'", "ctx.strokeStyle='#f7a5ae'"),
            ("const other=tag!=='v7';", "const other=tag!==layer;"),
            ("outline('v7');outline('soft')", "outline(layer);outline('soft')"),
            (
                "if(activeRef)outline(activeRef);",
                """if(activeRef)outline(activeRef==='other'?(layer==='v9'?'v7':'v9'):activeRef);
      if($('#slab').checked){
        const peer=panels.find(z=>z.el!==el)?.image;
        if(peer)drawSlab9(ctx,im,peer,x,y,a,b);
      }""",
            ),
            ("im=list[+range.value];draw()", "im=list[+range.value];redrawBoth()"),
            (
                "range.oninput=move;family.onchange=sync;",
                "range.oninput=move;family.onchange=()=>{sync();redrawBoth()};",
            ),
            ("return {sync,draw};", "return {sync,draw,el,get image(){return im}};"),
            (
                "const panels=[panel('t1'),panel('source')];",
                "const panels=[panel('source'),panel('ax')];\n"
                + (HERE / "endpoint9.js").read_text(),
            ),
            (
                "point=p;target=which;readingCue(which);",
                """indexed=null;point=p;target=which;readingCue(which);
    $('#peak9').disabled=!which?.userData.peaks.whole;""",
            ),
            ("which?'V7 · '+which.userData.label", "which?label9()+' · '+which.userData.label"),
            (
                "support[u.evidence[i]]+' · '+u.motion[i].toFixed(4)+' mm indexed motion');",
                "'V8 '+support[u.evidence[i]]+' · '+u.motion[i].toFixed(4)+' mm motion');indexed=i;",
            ),
            ("if(tag&&!fields[tag])", "if(tag&&tag!=='other'&&!fields[tag])"),
            ("select.value=i?'source':'t1'", "select.value=i?'ax':'source'"),
            (
                "$('[data-mode=material]').click();fit();focus();",
                """$('#slab').checked=true;$('#wire').checked=false;wire();changeLayer('v9');
    $('[data-mode=material]').click();fit();focus();""",
            ),
            ("const tag=lateral?'soft':'v7';", "const tag=lateral?'soft':layer;"),
            ("'Interior · P'", "'V8 interior · P'"),
            ("'Selected mesh on this plane · '", "'V8 reference mesh on this plane · '"),
        ],
    )
    return (HERE / "slab9.js").read_text() + "\n" + js


def opening(parts, movement, planes):
    """Navigate near a central sagittal cut with true axial coverage at both endpoints."""
    options = []
    for k, m in parts.items():
        if not k.startswith(("vertebrae_", "intervertebral_disc_")):
            continue
        delta = movement[k + "__motion"]
        x = m.points[:, 0]
        candidates = np.flatnonzero((abs(x - np.median(x)) < 2.0) & (delta > 0.01))
        for j in candidates[np.argsort(-delta[candidates])[:20]]:
            options.append((float(delta[j]), k, int(j)))
    picks = []
    for d, k, i in sorted(options, reverse=True):
        rows = coverage(planes, parts[k].points[i])
        if all(
            rows.get(v, {}).get("status") == "covered" for v in ("source", "axial", "cross", "stir")
        ):
            worst = max(rows[v]["plane_distance_mm"] for v in ("source", "axial"))
            if worst <= 1.65:
                picks.append((d - 0.035 * worst, k, i))
    if picks:
        return max(picks)[1:]
    return point_to_show(parts, movement, planes)


def updated_meta(data, out, old):
    eight = data / "round8"
    page = checked(eight, "viewer.html", verified(eight / "manifest.json")["files"]).read_text()
    meta = json.loads(
        re.search(r'<script id="meta" type="application/json">(.*?)</script>', page).group(1)
    )
    del page
    original = read(old / "combined.npz")
    candidate = read(out / "combined.npz")
    frozen(out)
    prev = verified(old / "manifest.json")["files"]
    parts = np.load(checked(old, "regions.npz", prev), allow_pickle=False)
    support = np.load(old / "support.npz", allow_pickle=False)
    motions = {}
    if set(original) != set(candidate) or set(original) != {u["key"] for u in meta["parts"]}:
        raise ValueError("Part set changed")
    for u in meta["parts"]:
        k = u["key"]
        m = original[k]
        alt = candidate[k]
        if (
            not np.array_equal(m.triangles, alt.triangles)
            or u["n"] != len(m.points)
            or u["m"] != len(m.triangles)
        ):
            raise ValueError("Triangle mismatch")
        move = np.linalg.norm(alt.points - m.points, axis=1)
        motions[k + "__motion"] = move
        n = len(move)
        groups = {}
        if move.max() > 0:
            groups["whole"] = np.ones(n, bool)
            if k + "__front" in parts:
                front = parts[k + "__front"].astype(bool)
                groups.update(front=front, posterior=~front)
        u["peaks"] = {
            g: {"vertex": int(np.argmax(np.where(mask, move, -1)))} for g, mask in groups.items()
        }
        raw = m.points.astype("<f4").tobytes()
        raw += np.diff(m.triangles.ravel(), prepend=0).astype("<i4").tobytes()
        raw += move.astype("<f4").tobytes()
        raw += support.get(k, np.full(n, 4)).astype("u1").tobytes()
        raw += bytes((-len(raw)) % 4) + alt.points.astype("<f4").tobytes()
        u["data"] = compressed(raw)
    meta.update(
        focus=opening(candidate, motions, verified(old / "planes.json")),
        recipe=verified(out / "selection.json")["chosen"],
        decision=verified(out / "validation.json")["decision"],
    )
    return meta


def build(data, out):
    old = parent(data)
    hashes = verified(data / "round8/manifest.json")["files"]
    signal = verified(checked(data / "round8", "signal.json", hashes))
    projected = verified(out / "sections.json")
    if (
        projected["combined"] != verify_sidecar(out / "combined.npz")
        or projected["selection"] != verify_sidecar(out / "selection.json")
        or verified(out / "inspection_all.json")["digest"] != projected["combined"]
        or verified(out / "reopened.json")["hash"] != verify_sidecar(out / "anatomia.blend")
    ):
        raise ValueError("Unverified build")
    meta = updated_meta(data, out, old)
    modules = [
        compressed((THREE / f).read_bytes())
        for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    page = adapt(
        html9(),
        [
            ("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->"),
            ("/*MODULES*/", json.dumps(modules)),
            ("/*PROGRAM*/", script9()),
            ("<!--MODELS-->", json.dumps(meta, separators=(",", ":")).replace("<", r"\u003c")),
        ],
    )
    for name, digest in {**signal["packs"], "v9": projected["pack"]}.items():
        path = (out if name == "v9" else data / "round8") / (name + ".pack")
        if verify_sidecar(path) != digest:
            raise ValueError("Pack digest changed")
        page = adapt(page, [("<!--" + name + "-->", path.read_text())])
    guide = checked(data / "round8", "guide.html", hashes)
    if not (out / "guide.html").exists():
        clone(guide, out / "guide.html")
    if verify_sidecar(out / "guide.html") != hashes["guide.html"]:
        raise ValueError("Incorrect field guide")
    dest = out / "viewer.html"
    dest.write_text(page)
    write_sidecar(dest)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
