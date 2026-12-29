"""Extend the sealed v15 offline viewer with a matched earlier solver on the same input."""

import weave_view


def render(native, linear, previous, fused, support, spacing, factor):
    if previous.shape != fused.shape or previous.dtype == bool:
        raise ValueError("Expected a grayscale comparison on the same grid")
    result = weave_view.render(native, linear, fused, support, spacing, factor)
    edits = [
        ("Comparación de cortes", "Comparación de cortes · Fusión 16"),
        ("<h2>Reconstrucción</h2>", "<h2>Fusión 16</h2>"),
        ("<h2>Interpolación lineal</h2>", '<h2 id="otherName">Versión 15</h2>'),
        (
            "<label>Ampliación",
            """<label>Panel central
        <select id="compare"><option value="old">Versión 15</option>
        <option value="line">Interpolación lineal</option></select>
      </label>
      <label>Ampliación""",
        ),
        (
            '<script>\n"use strict";',
            '<script type="application/octet-stream" id="PREVIOUS">'
            + weave_view._encode(previous)
            + '</script>\n<script>\n"use strict";',
        ),
        ("const sliders =", 'const previous = bytes("PREVIOUS");\nconst sliders ='),
        (
            'draw("linear", line, point[n]);',
            """const showPrevious = $("compare").value === "old";
  const name = showPrevious ? "Versión 15" : "Interpolación lineal";
  $("otherName").textContent = name;
  $("linear").setAttribute("aria-label", name);
  if (showPrevious) $("baseline").textContent = "Estimación previa con las mismas entradas";
  draw("linear", showPrevious ? previous : line, point[n]);""",
        ),
        ('$("zoom").value = "1";', '$("compare").value = "old";\n  $("zoom").value = "1";'),
        ('$("zoom").onchange =', '$("compare").onchange = $("zoom").onchange ='),
        (
            "El verde indica",
            "Ambos modelos se ejecutaron sobre la misma región. Las estimaciones pueden modificar el gris incluso en un plano adquirido. El verde indica",
        ),
    ]
    for old, new in edits:
        if old not in result:
            raise ValueError("Incompatible comparison template")
        result = result.replace(old, new)
    return result
