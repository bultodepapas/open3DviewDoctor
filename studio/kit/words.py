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
