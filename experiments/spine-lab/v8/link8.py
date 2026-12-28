"""Add linked MR signal panels to the existing offline cross-reference without changing V7."""

import json
import re
import sys
from pathlib import Path

from context8 import HERE, cards
from native8 import checked, verified, verify_sidecar, write_sidecar
from reading8 import reading
from viewer.pack import THREE, compressed

PREV = HERE.parent / "v7"


def adapt(source, edits):
    for original, replacement in edits:
        if source.count(original) != 1:
            raise ValueError("Unexpected V7 source near " + original[:64])
        source = source.replace(original, replacement)
    return source


def program():
    return adapt(
        (PREV / "viewer.js").read_text(),
        [
            ("fields={v7:", "fields={soft:await read('soft'),v7:"),
            ("const names={source:", "const names={t1:'Sagittal T1',fit:'Axial T1',source:"),
            ("?'ax':im.key;", "?'ax':im.key.startsWith('fit')?'fit':im.key;"),
            ("const raw=new ImageData", "im.gray=a;const raw=new ImageData"),
            (
                "for(const [,path] of fields[tag][im.i]){",
                """if(tag==='soft'){
            ctx.strokeStyle='#e7adfb';ctx.setLineDash([]);ctx.lineWidth=1.2;
          }
          for(const [key,path] of fields[tag][im.i]){
            if(tag==='soft' && !(pick.value?pick.value===key:$('#anatomy').checked))continue;""",
            ),
            (
                "if($('#show').checked)outline('v7');",
                "if($('#show').checked){outline('v7');outline('soft')}",
            ),
            (
                "find('.frame').textContent=(im.family==='ax'?",
                "signal(find,im,covered,xy);find('.frame').textContent=(['fit','ax'].includes(im.family)?",
            ),
            (
                "const panels=[panel('source'),panel('ax')];",
                "const panels=[panel('t1'),panel('source')];\n" + (HERE / "panel8.js").read_text(),
            ),
            ("point=p;target=which;", "point=p;target=which;readingCue(which);"),
            (
                "vertex(m,m.userData.peaks.whole?.vertex||0);\n    }\n  };",
                "specimen(m.userData.key);\n    }else{focus()}\n  };",
            ),
            (
                "show();fit();if(target&&!target.visible)focus();",
                "show();fit();if(target&&!target.visible)focus();else panels.forEach(p=>p.draw());",
            ),
            ("select.value=i?'ax':'source'", "select.value=i?'source':'t1'"),
            (
                "show();fit();focus();\n  new ResizeObserver",
                """show();fit();focus();
  const deep=location.hash.slice(1);
  if(deep&&meshFor(deep)){pick.value=deep;pick.onchange()}
  new ResizeObserver""",
            ),
        ],
    )


def template():
    css = """
    #topics{display:flex;gap:10px;flex-wrap:wrap;font-size:12px;font-weight:650}
    #cue,.acq,.relative{font-size:12px;line-height:1.55}
    #cue,.acq{color:#c2d1dc}.relative{color:var(--mint)}
    .caption{min-height:130px}
    .work{padding-block:8px;background:#13252f}
    .work button{min-height:30px;padding:6px 11px}
    .work a{font-weight:550}
    #part{max-width:min(17vw,205px)}
    .soft-key{color:#e7adfb}
    @media(max-width:910px){#part{max-width:42vw}.caption{min-height:0}}
    @media(max-width:620px){.work .group{gap:6px}.work button{font-size:12px;padding:6px 8px}}
    """
    return adapt(
        (PREV / "viewer.html").read_text(),
        [
            ("V7 cross-reference", "V8 signal review"),
            ("/ V7</span>", "/ V8</span>"),
            ("Experimental candidate · Private MRI", "Signal review · Frozen V7 geometry"),
            ("</style>", css + "</style>"),
            (
                "<main>",
                """<div class="line work"><div class="group">
        <button data-pair="t1 source">Sagittal T1 / T2</button><button data-pair="fit ax">Axial T1 / T2</button>
        <button data-pair="source stir">T2 / STIR</button><button data-pair="source ax">Cross-check T2</button>
        <button id="raw">Hide contours</button></div>
        <a href="guide.html" target="_blank" rel="noreferrer">Reading guide ↗</a></div><main>""",
            ),
            (
                '<p class="sub" id="observation"></p>',
                """<p class="sub" id="observation"></p><p id="cue"></p><div id="topics"></div>""",
            ),
            (
                '<p class="sub location"></p>',
                '<p class="sub location"></p><p class="acq"></p><p class="relative"></p>',
            ),
            ("Soft tissues", '<span class="soft-key">Soft tissues</span>'),
            (
                "<!--LICENSE-->",
                '<script id="soft" type="text/plain"><!--soft--></script>\n<!--LICENSE-->',
            ),
            (
                re.search("<footer>.*?</footer>", (PREV / "viewer.html").read_text()).group(),
                """<footer><span>Gray uses a separate window per stack. P ranks the selected mesh interior within one frame. Signal is uncalibrated. All contours are estimates.</span>
         <div class="group"><a href="guide.html#S10" target="_blank" rel="noreferrer">Signal limits</a><a href="report.html">Experiment</a></div></footer>""",
            ),
        ],
    )


def build(data, out):
    stats = verified(out / "signal.json")
    old = data / "round7"
    if stats["parent"] != verify_sidecar(old / "manifest.json"):
        raise ValueError("Parent changed")
    src = checked(old, "viewer.html", verified(old / "manifest.json")["files"]).read_text()
    meta = json.loads(
        re.search(r'<script id="meta" type="application/json">(.*?)</script>', src).group(1)
    )
    meta["topics"] = {k: title for k, (title, _) in cards().items()}
    for part in meta["parts"]:
        ids, cue = reading(part["key"])
        part.update(guides=ids.split(), cue=cue)
    modules = [
        compressed((THREE / f).read_bytes())
        for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    page = adapt(
        template(),
        [
            ("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->"),
            ("/*MODULES*/", json.dumps(modules)),
            ("/*PROGRAM*/", program()),
            ("<!--MODELS-->", json.dumps(meta, separators=(",", ":")).replace("<", r"\u003c")),
        ],
    )
    for k, digest in stats["packs"].items():
        pack = out / (k + ".pack")
        if verify_sidecar(pack) != digest:
            raise ValueError("Stale payload")
        page = adapt(page, [("<!--" + k + "-->", pack.read_text())])
    path = out / "viewer.html"
    path.write_text(page)
    write_sidecar(path)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
