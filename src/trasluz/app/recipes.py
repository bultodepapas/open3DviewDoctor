"""Installation-wide recipes. Each queued run keeps a full, independent copy."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from trasluz.core.recipe import DEFAULT_STUDIO, STANDARD, Recipe, Studio, Words

from .files import write_private
from .spine_trials import HYBRIDS, TRIALS, V17, V18, V19, V20, V21, V22


def _builtin(
    en: str, es: str, *instructions: tuple[str, str], passes=STANDARD.passes, blender=DEFAULT_STUDIO
) -> Recipe:
    return Recipe(
        format="trasluz.recipe/1",
        name=Words(en=en, es=es),
        version="1",
        reconstruction={**STANDARD.model_dump(), "passes": passes},
        blender=blender,
        instructions=tuple(Words(en=a, es=b) for a, b in instructions),
    )


RECOMMENDED = _builtin("Adaptive reconstruction", "Reconstrucción adaptativa")
# Earlier pass selections on today's engine, not copies of the earlier programs.
HISTORICAL = (
    _builtin(
        "Original outlines · a927bba",
        "Contornos originales · a927bba",
        passes=("surface",),
        blender=Studio(layout="parts", material="clay", slices=0, looks=("clay",)),
    ),
    _builtin(
        "Multi-series · 33e3598",
        "Varias series · 33e3598",
        passes=("refine", "fusion", "surface"),
        blender=Studio(slices=3, looks=("atlas", "cutaway")),
    ),
)
# Portable instructions for review of a copy. These do not run the laboratory programs.
_BASELINE = (
    "Keep the initial model intact. Review a copy against the available MR slices.",
    "Conserva el modelo inicial. Revisa una copia sobre los cortes de RM disponibles.",
)
_VERIFY = (
    "Verify each change on the available views. Revert unsupported changes and list missing evidence.",
    "Verifica cada cambio en las vistas disponibles. Revierte los cambios sin respaldo e indica qué evidencia falta.",
)
GUIDES = (
    _builtin(
        "Spine Lab V4 · sections",
        "Spine Lab V4 · secciones",
        _BASELINE,
        (
            "Compare the contours with the acquired slices. Mark cut edges separately from boundaries within the field.",
            "Compara los contornos con los cortes adquiridos. Distingue los bordes recortados de los límites dentro del campo.",
        ),
        _VERIFY,
        blender=Studio(slices=3, views=("left",), looks=("cutaway",), frame_percent=110),
    ),
    _builtin(
        "Spine Lab V5 · planes",
        "Spine Lab V5 · planos",
        _BASELINE,
        (
            "Review each disc in complementary acquisitions. Separate camera angles on one surface do not count as independent evidence.",
            "Revisa cada disco en adquisiciones complementarias. Cambiar el ángulo de la cámara no aporta evidencia independiente.",
        ),
        _VERIFY,
        blender=Studio(
            layout="parts",
            slices=2,
            views=("left", "posterior", "superior"),
            looks=("cutaway", "clay"),
        ),
    ),
    _builtin(
        "Spine Lab V6 · review copy",
        "Spine Lab V6 · copia de revisión",
        _BASELINE,
        (
            "Inspect a single named part at a time. Record the proposed change and the test that could rule it out before editing.",
            "Inspecciona una pieza a la vez. Antes de editarla, anota el cambio propuesto y la prueba que podría descartarlo.",
        ),
        _VERIFY,
        blender=Studio(
            layout="parts",
            material="clay",
            views=("anterior", "left"),
            looks=("clay",),
            frame_percent=130,
        ),
    ),
    _builtin(
        "Spine Lab V7 · cross-reference",
        "Spine Lab V7 · contraste de vistas",
        _BASELINE,
        (
            "Check registration before comparing sections across series. Keep unregistered images separate.",
            "Comprueba el registro antes de comparar secciones entre series. Mantén separadas las imágenes sin registrar.",
        ),
        _VERIFY,
        blender=Studio(
            layout="state", slices=2, views=("posterior", "left"), looks=("through", "cutaway")
        ),
    ),
    _builtin(
        "Spine Lab V8 · context",
        "Spine Lab V8 · contexto",
        _BASELINE,
        (
            "Review signal and coverage by tissue group. Keep the geometry unchanged while evaluating the instructions.",
            "Revisa la señal y la cobertura por grupo de tejidos. Mantén la geometría intacta mientras evalúas las instrucciones.",
        ),
        _VERIFY,
        blender=Studio(slices=3, views=("posterior", "left"), looks=("layers",), frame_percent=140),
    ),
    _builtin(
        "Spine Lab V9 · alternatives",
        "Spine Lab V9 · alternativas",
        _BASELINE,
        (
            "Try one reversible change on a copy. Check contact with neighbouring pieces and keep a separate reference for comparison.",
            "Prueba un cambio reversible en una copia. Comprueba el contacto con las piezas vecinas y conserva una referencia aparte.",
        ),
        _VERIFY,
        blender=Studio(
            layout="parts",
            material="glass",
            slices=2,
            views=("left", "anterior"),
            looks=("crystal", "atlas"),
            frame_percent=115,
        ),
    ),
    _builtin(
        "Spine Lab V10 · parts",
        "Spine Lab V10 · piezas",
        _BASELINE,
        (
            "Separate objects by part. Check correspondence before comparing neighbouring surfaces.",
            "Separa los objetos por pieza. Comprueba la correspondencia antes de comparar superficies vecinas.",
        ),
        (
            "Compare alternatives for each vertebra and disc separately. Keep the original when the views disagree.",
            "Compara alternativas para cada vértebra y disco por separado. Conserva el original si las vistas discrepan.",
        ),
        _VERIFY,
        blender=Studio(layout="parts", views=("left", "posterior"), looks=("atlas", "apart")),
    ),
    _builtin(
        "Spine Lab V11 · two passes",
        "Spine Lab V11 · dos pasadas",
        _BASELINE,
        (
            "First, inspect the spine on one series and keep a reference copy.",
            "Primero, revisa la columna en una serie y conserva una copia de referencia.",
        ),
        (
            "Next, check the same pieces on an independent series. If none is available, stop here.",
            "Después, contrasta las mismas piezas en una serie independiente. Si no hay otra, detente aquí.",
        ),
        _VERIFY,
        blender=Studio(slices=2, views=("left", "superior"), looks=("atlas", "cutaway")),
    ),
    _builtin(
        "Spine Lab V12 · layers",
        "Spine Lab V12 · capas",
        _BASELINE,
        (
            "Review the spine first. Then examine the visible field by tissue group, keeping context separate.",
            "Revisa primero la columna. Después examina el campo visible por grupo de tejidos, separando el contexto.",
        ),
        _VERIFY,
        blender=Studio(
            slices=3, views=("left", "posterior", "superior"), looks=("layers", "cutaway")
        ),
    ),
    _builtin(
        "Spine Lab V13 · discs",
        "Spine Lab V13 · discos",
        _BASELINE,
        (
            "Isolate each disc. Compare its contour against the same reference in complementary planes before proposing edits.",
            "Aísla cada disco. Compara su contorno con la misma referencia en planos complementarios antes de proponer cambios.",
        ),
        _VERIFY,
        blender=Studio(
            layout="parts",
            material="glass",
            slices=3,
            views=("left", "superior"),
            looks=("crystal", "cutaway"),
        ),
    ),
    _builtin(
        "Spine Lab V14 · display review",
        "Spine Lab V14 · revisión visual",
        _BASELINE,
        (
            "Compare the original display with the review copy. Keep measured surfaces distinct from inferred layers.",
            "Compara la vista original con la copia de revisión. Distingue las superficies medidas de las capas inferidas.",
        ),
        (
            "Check alignment and contact between adjacent parts before submitting.",
            "Comprueba la alineación y el contacto entre piezas adyacentes antes de entregar la copia.",
        ),
        _VERIFY,
        blender=Studio(
            layout="state",
            frame_percent=118,
            slices=3,
            views=("anterior", "left", "posterior"),
            looks=("atlas", "layers", "cutaway"),
        ),
    ),
    *TRIALS,
    *HYBRIDS,
    *V17,
    V18,
    V19,
    *V20,
    *V21,
    *V22,
)
BUILTINS = (RECOMMENDED, *HISTORICAL, *GUIDES)


def describe(recipe: Recipe | None, *, full: bool = False) -> dict | None:
    if recipe is None:
        return None
    group = "custom"
    if recipe == RECOMMENDED:
        group = "recommended"
    elif recipe in HISTORICAL:
        group = "historical"
    elif recipe in GUIDES:
        group = "guide"
    item = {
        "id": recipe.id,
        "group": group,
        "name": recipe.name.model_dump(),
        "version": recipe.version,
    }
    if full:
        item["recipe"] = recipe.model_dump(mode="json")
    return item


class Catalog:
    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        self._custom = {r.id: r for r in map(Recipe.model_validate, saved)}

    def all(self) -> tuple[Recipe, ...]:
        with self._lock:
            return (*BUILTINS, *self._custom.values())

    def add(self, recipe: Recipe) -> str | None:
        with self._lock:
            for other in (*BUILTINS, *self._custom.values()):
                if recipe == other:
                    return None
                if recipe.version == other.version and (
                    recipe.name.en.casefold() == other.name.en.casefold()
                    or recipe.name.es.casefold() == other.name.es.casefold()
                ):
                    return "recipe_conflict"
            if len(self._custom) >= 100:
                return "recipe_full"
            self._save({**self._custom, recipe.id: recipe})
            return None

    def remove(self, key: str) -> bool:
        with self._lock:
            if key not in self._custom:
                return False
            self._save({k: v for k, v in self._custom.items() if k != key})
            return True

    def _save(self, items: dict[str, Recipe]) -> None:
        write_private(
            self._path, json.dumps([r.model_dump() for r in items.values()], ensure_ascii=False)
        )
        self._custom = items
