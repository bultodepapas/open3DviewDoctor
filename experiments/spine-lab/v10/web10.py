"""Join three indexed mesh endpoints to their true, precomputed sections."""

import json
import sys
from pathlib import Path

import numpy as np
from fusion10 import LABELS, parent, read, verified, verify_sidecar
from web9 import (
    THREE,
    adapt,
    checked,
    clone,
    compressed,
    html9,
    script9,
    updated_meta,
    write_sidecar,
)

COLORS = {
    "v1": "#f8ad75",
    "v2": "#8fbdfb",
    "v3": "#c5e69a",
    "v4": "#ceb2ff",
    "v5": "#ffe477",
    "v6": "#85deff",
    "v7": "#f393b6",
    "v8": "#a5b5c6",
    "v9": "#63edbe",
    "fair": "#e6cb8f",
    "median": "#ff869e",
    "local": "#c2ed72",
    "fixed": "#788796",
}


def html10():
    ui = html9().replace("v9", "v10").replace("V9", "V10")
    return adapt(
        ui,
        [
            ("Experimental · MRI comparison", "Experimental · Surface selection"),
            (
                '<button data-layer="v10"',
                '<button data-layer="v9" aria-pressed="false">V9</button><button data-layer="v10"',
            ),
            (
                '<button data-mode="motion"',
                '<button data-mode="origin" aria-pressed="false">V10 sources</button><button data-mode="motion"',
            ),
            (
                '<option value="other">Other version</option>',
                '<option value="other">V8 ↔ V10</option><option value="v9">V9</option><option value="v7">V8</option><option value="v10" disabled>V10</option>',
            ),
            (
                "<!--LICENSE-->",
                '<script id="v9" type="text/plain"><!--v9--></script>\n<!--LICENSE-->',
            ),
            (
                "</style>",
                """.switch button{padding-inline:10px}
        #legend.source{display:flex;flex-wrap:wrap;justify-content:center;gap:3px 10px}
        #legend.source span{white-space:nowrap;font-weight:600}
        #cue strong{color:#81ecd3} #cue{overflow-wrap:anywhere}
        .line,.strip{gap:8px} .line>.group{gap:8px}
        @media(max-width:760px){header nav{display:grid;grid-template-columns:1fr 1fr;width:100%}header nav button{font-size:13px;padding:7px}}
        </style>""",
            ),
        ],
    )


def script10():
    js = script9().replace("v9", "v10").replace("V9", "V10")
    js = js.replace(
        "layer==='v10'?'#d7acff':'#61ffda'",
        "layer==='v10'?'#d7acff':layer==='v9'?'#82ccff':'#61ffda'",
    )
    return adapt(
        js,
        [
            (
                "const deep=location.hash.slice(1);\n  if(deep&&meshFor(deep)){pick.value=deep;pick.onchange()}",
                Path(__file__).with_name("audit10.js").read_text(),
            ),
            ("const fields={v10:", "const fields={v9:await read('v9'),v10:"),
            ("layer==='v10'?'V10':'V8'", "layer==='v10'?'V10':layer==='v9'?'V9':'V8'"),
            ("['v7','v10'].includes(name)", "['v7','v9','v10'].includes(name)"),
            (
                "const pos=u.v10.slice()",
                """u.v9=u.prior9?new Float32Array(await unpack(u.prior9)):u.v7;
        delete u.prior9;
        if(u.v9.length!==3*n)throw Error('Invalid earlier position buffer');
        const pos=u.v10.slice()""",
            ),
            (
                "layer=name;",
                """layer=name;
        for(const el of $('#overlay').options)el.disabled=el.value===layer;
        if(activeRef===layer){activeRef='';$('#overlay').value=''}""",
            ),
            (
                "$('#cue').textContent=u?u.cue:'Choose a surface to review a compartment.';",
                """
        const cue=$('#cue');cue.replaceChildren();
        if(u){
          const title=document.createElement('strong');
          title.textContent='V10 source · '+u.origin;
          cue.append(title,document.createElement('br'),u.cue)
        }else cue.textContent='Choose a surface to review a compartment.';""",
            ),
            (
                "u.paint=new THREE.MeshBasicMaterial",
                "u.source=u.material.clone();u.source.color.set(u.tint);u.paint=new THREE.MeshBasicMaterial",
            ),
            (
                "m.material=mode==='material'?",
                "if(mode==='origin'){m.material=u.source;continue} m.material=mode==='material'?",
            ),
            (
                "m.userData.material,m.userData.paint",
                "m.userData.material,m.userData.paint,m.userData.source",
            ),
            (
                "$('#legend').innerHTML=mode",
                """$('#legend').classList.toggle('source',mode==='origin');
        $('#legend').innerHTML=mode==='origin'?meta.keyColors.map(([label,color])=>'<span style="color:'+color+'">● '+label+'</span>').join(''):mode""",
            ),
            ("+' mm motion'", "+' mm V10 vs V8'"),
            ("const m=meshFor(bone.value);", "const m=meshFor(bone.value);if(!m)return;"),
            (
                "bone.onchange=",
                "if(!bone.options.length)bone.disabled=$('#posterior').disabled=$('#front').disabled=true;bone.onchange=",
            ),
        ],
    )


def metadata(data, out, old, previous):
    meta = updated_meta(data, out, old)
    originals = read(old / "combined.npz")
    prior = read(checked(data / "round9", "combined.npz", previous))
    chosen = verified(out / "selection.json")["choices"]
    audit = verified(out / "validation.json")["series"]
    used = set()
    for u in meta["parts"]:
        k = u["key"]
        tag = chosen.get(k, {}).get("source", "fixed")
        u["audit"] = {name: values[k]["slices"] for name, values in audit.items() if k in values}
        used.add(tag)
        u["origin"] = LABELS.get(tag, "V8 · Fixed context")
        u["tint"] = COLORS[tag]
        if (
            not np.array_equal(prior[k].triangles, originals[k].triangles)
            or prior[k].points.shape != originals[k].points.shape
        ):
            raise ValueError("Invalid V9 indices")
        if not np.array_equal(prior[k].points, originals[k].points):
            u["prior9"] = compressed(prior[k].points.astype("<f4").tobytes())
    meta["keyColors"] = [
        (k.upper() if k.startswith("v") else k.title(), v) for k, v in COLORS.items() if k in used
    ]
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
    previous = verified(data / "round9/manifest.json")["files"]
    v9 = verified(checked(data / "round9", "sections.json", previous))
    if v9["combined"] != previous["combined.npz"] or v9["pack"] != previous["v9.pack"]:
        raise ValueError("Unmatched V9 sections")
    meta = metadata(data, out, old, previous)
    modules = [
        compressed((THREE / f).read_bytes())
        for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    page = adapt(
        html10(),
        [
            ("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->"),
            ("/*MODULES*/", json.dumps(modules)),
            ("/*PROGRAM*/", script10()),
            ("<!--MODELS-->", json.dumps(meta, separators=(",", ":")).replace("<", r"\u003c")),
        ],
    )
    for name, digest in {**signal["packs"], "v10": projected["pack"], "v9": v9["pack"]}.items():
        path = (out if name == "v10" else data / "round9" if name == "v9" else data / "round8") / (
            name + ".pack"
        )
        if verify_sidecar(path) != digest:
            raise ValueError("Pack digest changed")
        page = adapt(page, [("<!--" + name + "-->", path.read_text())])
    guide = checked(data / "round8", "guide.html", hashes)
    if not (out / "guide.html").exists():
        clone(guide, out / "guide.html")
    if verify_sidecar(out / "guide.html") != hashes["guide.html"]:
        raise ValueError("Incorrect field guide")
    if not (out / "research.html").exists():
        clone(checked(data / "round9", "research.html", previous), out / "research.html")
    if verify_sidecar(out / "research.html") != previous["research.html"]:
        raise ValueError("Incorrect methods guide")
    dest = out / "viewer.html"
    dest.write_text(page)
    write_sidecar(dest)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
