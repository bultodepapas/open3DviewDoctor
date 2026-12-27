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
#: What a look itself has to say, by the name its preset gives under "says".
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
