"""Minimal private offline launch page for a freshly assembled review."""

import html
import sys

from canonical import document, folder

from trasluz.core.hashing import write_sidecar


def overview(out):
    guide = document(out / "guide.json")
    lineage = document(out / "lineage.json")
    context = len(guide["context"])
    source = len(lineage["parts"])
    repaired = len(lineage.get("display_repairs", {}))
    rows = []
    for k, d in guide["parts"].items():
        if d.get("related"):
            links = "".join(
                f'<td><a href="viewer.html#junctions/{k}/{i}">{label} ↗</a></td>'
                for i, label in enumerate(["Canónica", "Revisada", "Inferida"])
            )
            rows.append(f"<tr><th>{html.escape(d['label'])}</th>{links}</tr>")
    page = out / "index.html"
    with page.open("x") as f:
        f.write("""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; base-uri 'none'">
<title>V14 · Modelo canónico</title>
<style>
body{font:16px/1.55 system-ui;color:#bdd0dc;background:#09141e;max-width:1040px;margin:6vh auto;padding:0 5%}
a{color:#84e6d5}h1,h2{letter-spacing:-.04em;line-height:1.1;color:#eff7fb}h1{font-size:clamp(39px,5vw,64px)}
section{display:grid;grid-template-columns:1fr 42%;gap:5%;align-items:center}img{width:100%;height:auto;max-height:500px;object-fit:contain;background:#142837;border-radius:16px}
nav{display:flex;gap:20px;flex-wrap:wrap;align-items:center}nav a:first-child{padding:12px 20px;background:#84e6d5;color:#09141e;border-radius:9px;text-decoration:none}
table{border-collapse:collapse;width:100%}th,td{padding:13px 5px;border-bottom:1px solid #2c4655;text-align:left}h2{margin-top:48px}
@media(max-width:700px){section{display:block}img{margin-top:28px}th{display:block}tr{display:flex;flex-wrap:wrap;justify-content:space-between}th{width:100%}}
</style></head><body>""")
        f.write(f"""<section><div>V14 · MAIN + V13<h1>Modelo canónico</h1>
<p>La escena reúne {source} piezas de la aplicación y {context} superficies de contexto inferidas.
Las reparaciones locales de visualización abarcan {repaired} piezas. Las mediciones siguen vinculadas al mapa de etiquetas original.</p>
<nav><a href="viewer.html">Explorar en 3D ↗</a><a href="anatomia.blend" download>Blender ↓</a>
<a href="anatomia.glb" download>GLB ↓</a></nav></div>
<a href="portrait.png"><img src="portrait.png" alt="Vista general de Blender"></a></section>
<h2 id="junctions">Comparación de discos</h2><p>Las teclas 0, 1 y 2 alternan los conjuntos completos. J superpone los contornos de la aplicación. La unión inferida es ilustrativa.</p>
<table>{"".join(rows)}</table>
<h2>Controles de Blender</h2><p>En Scene Properties → Custom Properties, Model_view cambia la versión, Show_context controla el contexto, MR_card elige un plano y MR_volume muestra un volumen de señal. El índice está en START HERE.</p>
<p>Uso privado y experimental. Sin validación clínica.</p></body></html>""")
    write_sidecar(page)


if __name__ == "__main__":
    overview(folder(sys.argv[1]))
