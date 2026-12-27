# SPDX-License-Identifier: GPL-3.0-or-later
"""The only sentences a template may draw. A job chooses the language, never the words.

Copied from the project's approved wording; tests/studio compares them with their sources
(docs/risks-and-compliance.md, phrases.json, docs/design.md).
"""

NOTICE = {
    "en": "For information only. Not for diagnostic use.",
    "es": "Solo informativo. No apto para uso diagnóstico.",
}
CHECK_WITH_CARE = {"en": "Check with care", "es": "Revisar con cuidado"}
PARTIAL = {"en": "Continues beyond the scan", "es": "Continúa más allá del estudio"}
TIER_B = {"en": "Measured, with gaps filled in", "es": "Medición con vacíos rellenados"}
TIER = {
    "A": {"en": "Measured from your scan", "es": "Medición a partir de su estudio"},
    "B": TIER_B,
    "C": {
        "en": "Estimated from flat images",
        "es": "Estimación a partir de imágenes planas",
    },
    "D": {"en": "Illustration, not your anatomy", "es": "Ilustración, no es su anatomía"},
}
MODELLED = {"en": "Modelled by the AI", "es": "Modelado por la IA"}
#: A part, or points of a surface, that nothing in the images speaks for.
INFERRED = {"en": "Inferred, not seen in the images", "es": "Inferido, no se ve en las imágenes"}
#: Beside such a part, at the end of a thin line. The caption has the whole sentence.
KIND = {
    "illustration": {"en": "illustration", "es": "ilustración"},
    "inferred": {"en": "inferred", "es": "inferido"},
}
ONLY_ILLUSTRATION = {
    "en": "Everything in this picture is an illustration, not your anatomy.",
    "es": "Todo en esta imagen es una ilustración, no es su anatomía.",
}
#: What a look itself has to say, by the name its preset gives under "says".
#: Beside the words of the look, where the job names what is around the spine.
AROUND = {
    "faint": {"en": "What is around the spine is faint.", "es": "Lo que rodea la columna se ve tenue."},
    "left_out": {"en": "What is around the spine is left out.", "es": "Lo que rodea la columna no se muestra."},
}
LOOK = {
    "moved_apart": {
        "en": "Moved apart. Sizes are true, distances between the parts are not.",
        "es": "Partes separadas. Los tamaños son reales; las distancias entre ellas, no.",
    },
    "not_an_xray": {
        "en": "Drawn from the 3D model. Not an X-ray image.",
        "es": "Dibujado a partir del modelo 3D. No es una radiografía.",
    },
    "colour_is_level": {
        "en": "Here colour shows the level of the spine, nothing else.",
        "es": "Aquí el color indica el nivel de la columna, nada más.",
    },
    "cut_open": {
        "en": "Cut open. On the cut: the image of the scan nearest to it.",
        "es": "Modelo cortado. En el corte: la imagen del estudio más cercana.",
    },
    "cut_open_plain": {
        "en": "Cut open. The flat faces are the cut, not a surface of the body.",
        "es": "Modelo cortado. Las caras planas son el corte, no una superficie del cuerpo.",
    },
    "layers": {
        "en": "The same model side by side, each time with less in front.",
        "es": "El mismo modelo repetido, cada vez con menos por delante.",
    },
}
#: The template "compare". The numbers come from the job (which run) and from the surfaces.
COMPARE = {
    "measured": {"en": "Measured model", "es": "Modelo medido"},
    "by_ai": {"en": "AI version", "es": "Versión de IA"},
    "before": {"en": "Before", "es": "Antes"},
    "now": {"en": "Now", "es": "Ahora"},
    "run": {"en": "Run {run}", "es": "Procesamiento {run}"},
    "version": {"en": "Run {run}, AI version {version}", "es": "Procesamiento {run}, versión de IA {version}"},
    "apart": {"en": "How far apart they are", "es": "Cuánta distancia hay entre ellos"},
    "scale": {
        "en": "Distance from the second model to the first",
        "es": "Distancia del segundo modelo al primero",
    },
    "or_more": {"en": "{mm} mm or more", "es": "{mm} mm o más"},
    "same": {"en": "The surfaces are the same.", "es": "Las superficies son iguales."},
    "within": {
        "en": "95 % within {most} mm, all within {all} mm",
        "es": "95 % a menos de {most} mm, todo a menos de {all} mm",
    },
    "other_name": {
        "en": "Named differently in the first model: {n}.\nCompared with the nearest of their kind.",
        "es": "Con otro nombre en el primer modelo: {n}.\nComparadas con lo más cercano de su tipo.",
    },
    "only_here": {"en": "Only in the second model: {n}", "es": "Solo en el segundo modelo: {n}"},
    "only_there": {"en": "Only in the first model: {n}", "es": "Solo en el primer modelo: {n}"},
    "neither": {
        "en": "Neither one is the truth: this says by how much they differ.",
        "es": "Ninguno es la verdad: esto dice en cuánto difieren.",
    },
}
