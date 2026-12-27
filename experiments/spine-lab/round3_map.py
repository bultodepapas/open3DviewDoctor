"""Add a displacement preview to a new copy of the offline 3D viewer."""

import sys
from pathlib import Path

import numpy as np
from surface import read
from viewer.pack import pack

from trasluz.core.hashing import verify_sidecar, write_sidecar


def make(out):
    for name in ["previous", "final"]:
        verify_sidecar(out / (name + ".npz"))
    a, b = [read(out / (tag + ".npz")) for tag in ["previous", "final"]]
    if a.keys() != b.keys() or any(
        a[k].points.shape != b[k].points.shape or not np.array_equal(a[k].triangles, b[k].triangles)
        for k in a
    ):
        raise ValueError("Morph needs corresponding vertices and faces")
    path = out / "v2-v3.html"
    pack(out / "previous.npz", out / "final.npz", path)
    html = path.read_text()

    def change(key, body):
        nonlocal html
        if html.count(key) != 1:
            raise ValueError("Viewer changed at " + key)
        html = html.replace(key, body)

    for old, new in [("Referencia", "Versión 2"), ("Experimental", "Versión 3")]:
        html = html.replace(">" + old + "<", ">" + new + "<").replace(
            "'" + old + "'", "'" + new + "'"
        )
    change(
        "</style>",
        """#blend {width:100px} #level {min-width:45px}
    #toolbar {gap:10px} #toolbar label {font-size:var(--text-xs)}
    </style>""",
    )
    change(
        "Ver posición de los cortes</label>",
        """Cortes sagitales</label>
    <label><input id="heat" type="checkbox">Mapa de cambio</label>
    <label>Ajuste V3 <input id="blend" type="range" min="0" max="100" value="100">
    <output id="level" for="blend">100 %</output></label>""",
    )
    change("support.onchange = refresh;", Path(__file__).with_suffix(".js").read_text())
    change(
        "if (mat.vertexColors !== support.checked) {\n        mat.vertexColors = support.checked;",
        """const colorMode = support.checked || (heat.checked && Boolean(m.userData.delta));
      if (mat.vertexColors !== colorMode) {
        mat.vertexColors = colorMode;""",
    )
    change(
        "heading.textContent = (i ? 'Versión 3' : 'Versión 2') +",
        """heading.textContent = (i ? 'Versión 3' + (blend.value==='100' ? '' : ' · '+blend.value+' %') : 'Versión 2') +""",
    )
    change(
        "help.textContent = support.checked ?",
        """blend.disabled = heat.disabled = view==='0';
    help.textContent = heat.checked && view!=='0' ?
      'Cambio total V2 → V3 en la segunda malla. Azul 0 mm · verde 0,2 mm · ámbar ≥ 0,4 mm.' :
      support.checked ?""",
    )
    # Refresh control state on view changes, preserving the linked camera.
    change("view = b.dataset.view;", "view = b.dataset.view; refresh();")
    path.write_text(html)
    write_sidecar(path)


if __name__ == "__main__":
    make(Path(sys.argv[1]))
