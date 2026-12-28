"""Evidence and viewer for the peripheral contour experiment."""

from decide_gold import SECOND_BASIS, frozen
from reference import DISCS, document, original_files, put, sealed
from rescan import TARGETS
from seal_gold import check


def files(out):
    names = (
        original_files(out)
        | set(SECOND_BASIS)
        | {
            "parent.json",
            "prior.npz",
            "prior-check.json",
            "gold.json",
            "gold.npz",
            "interfaces.json",
            "gold.blend",
            "gold-reopened.json",
            "gold-export.json",
            "gold.glb",
            "comparison.json",
            "sections.npz",
            "gold.png",
            "neural.png",
            "discs.png",
            "index.html",
            "browser-data.json",
            "README.md",
        }
    )
    for k in TARGETS:
        names.add("audit-" + k + ".json")
    for k in DISCS:
        names.update({"edges-" + k + ".json", "band-" + k + ".json", k + "-trials.json"})
        names.update(k + "-" + t + ".npz" for t in ("short", "rim", "broad"))
    return {n: sealed(out / n) for n in sorted(names)}


def template03(template):
    changes = [
        ("GOLD / 02", "GOLD / 03"),
        ("GOLD 02", "GOLD 03"),
        ("GOLD 01", "GOLD 02"),
        ("../gold-01/review-corrected.html", "../gold-02/index.html"),
        ("≥0,6 mm", "≥2,6 mm"),
        ("])/.30)", "])/1.30)"),
        ('<a href="neural.png">', '<a href="discs.png">Cortes de discos</a><a href="neural.png">'),
        (
            "Las dos pasadas se ajustaron con grupos alternos A y B.",
            "Se ensayaron tres ajustes del perímetro. Se conservaron los que mejoraron la puntuación en ambos grupos de cortes y redujeron el error en una franja fija en T2 y en el conjunto T1 y STIR.",
        ),
        (
            "Compara dos reconstrucciones con la resonancia original. Selecciona un nivel o explora la región del canal.",
            "Compara el borde de los discos con la RM. El trazo verde muestra la nueva malla y el naranja, la anterior donde hubo cambios.",
        ),
        (
            '<button id="marks"',
            '<label class="group">Contorno <select id="rim"><option value="both">Ambos</option><option value="new">GOLD 03</option><option value="prior">GOLD 02</option></select></label><button id="marks"',
        ),
        ("trace(lines[k],hi?", "if(!ref[k].changed||$('#rim').value!=='prior')trace(lines[k],hi?"),
        (
            "if(hi&&ref[k].changed)trace",
            "if(ref[k].changed&&$('#rim').value!=='new'&&(hi||$('#rim').value==='prior'))trace",
        ),
        (
            "slider.oninput=go;",
            "$('#rim').onchange=()=>{set('ink',true);show()};slider.oninput=go;",
        ),
        ("const jump=fn=>{", "const jump=fn=>{$('#rim').value='both';"),
        ("await choose('all');status", "await choose('lvl'+(levels.length-1));status"),
        (
            '<section id="signals"',
            '<section class="details"><h2>El disco en Blender</h2><p>En <b>Disc_view 1</b>, con Model_view y Neural_view en 0, los cortes muestran una transición ilustrativa del borde al centro. El color interior depende de la geometría. La RM convencional no determina un porcentaje de agua.</p><a href="discs.png">Ver el corte de los tres discos inferiores</a></section><section id="signals"',
        ),
    ]
    for old, new in changes:
        if old not in template:
            raise ValueError("Incompatible comparison template")
        template = template.replace(old, new)
    return template


def seal(old, out):
    from edition2 import verify_display

    info = frozen(out)
    parent = check(old)
    c = document(out / "choice.json")
    scene = document(out / "gold-reopened.json")
    if (
        info["edition"] != "GOLD 03"
        or parent["edition"] != "GOLD 02"
        or info["prior"] != parent["assembly"]
        or info["source"] != parent["source"]
        or sealed(old / "release.json") != sealed(out / "previous-release.json")
        or set(c["models"]) != set(TARGETS)
        or set(c["variants"]) != set(DISCS)
        or any(
            document(out / ("audit-" + k + ".json"))["assembly"] != info["assembly"]
            for k in TARGETS
        )
        or document(out / "interfaces.json")["assembly"] != info["assembly"]
        or not scene["sections"]["passed"]
        or set(scene["sections"]["caps"]) != set(DISCS)
    ):
        raise ValueError("Different experiment")
    verify_display(old, out, info, c)
    return put(
        out / "release.json",
        {
            "edition": info["edition"],
            "source": info["volume"],
            "parent": info["source"],
            "previous": sealed(old / "release.json"),
            "files": files(out),
        },
    )
