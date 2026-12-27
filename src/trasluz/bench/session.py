"""One sitting at the bench: the variants an agent made of each structure, and the one it keeps.

The agent chooses; scripts say what each choice is worth, and refuse a choice that leaves what the
model outlined. ``measured`` is the pipeline's own surface. It is always there and it is what
stays when nothing better was kept.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from trasluz.mesh import TriangleMesh

from . import layers
from .build import Built, build
from .case import Case
from .recipe import Recipe
from .score import PARTS, SHOWN, Scores, part_of, score, witness
from .survey import survey

MEASURED = "measured"
#: Variants of one structure in one sitting, the measured one not counted.
MAX_VARIANTS = 12
#: A variant that is kept lies within this of the measured surface (95 % of it), in voxels of the
#: model; and its volume differs by no more than this.
MAX_FROM_MEASURED, MAX_VOLUME_PCT = 2.0, 3.0
#: Shares of a surface on an edge closer than this are not told apart (as in ``image_edges``); nor
#: are errors on hidden slices that differ by less than this share (as in ``prepare.holdout``).
MARGIN, HIDDEN_MARGIN = 0.02, 0.05
#: The witness that can speak for keeping a variant: edges in a series that had no part in it.
JUDGE = "edges_in_a_judging_series"
#: A slice whose outline holds less than this share of the largest one only grazes the structure.
GRAZE = 0.25


class Refused(ValueError):
    """An order that the bench does not carry out. ``code`` says why."""

    def __init__(self, code: str, **said):
        super().__init__(code)
        self.code, self.said = code, said


@dataclass(frozen=True)
class Variant:
    name: str
    recipe: Recipe
    mesh: TriangleMesh
    scores: Scores
    used: tuple[str, ...]
    not_used: dict[str, str]
    by_half: tuple[str, ...] = ()
    """Helping series that gave every second slice only. Their other slices judge the variant."""


@dataclass
class Bench:
    case: Case
    variants: dict[str, dict[str, Variant]] = field(default_factory=dict)
    kept: dict[str, str] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    folder: Path | None = None
    """Where sheets of ``inspect`` are written. They hold pixels of the study."""
    _traced: dict = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        present = [v for v in self.case.names if (self.case.home.labels.data == v).any()]
        first = build(self.case, present, Recipe(outline="model"))
        self._measured = first.meshes
        self._store(first, MEASURED)

    def _store(self, built: Built, name: str) -> list[Variant]:
        made = []
        for label, s in score(self.case, built, self._measured).items():
            v = Variant(name, built.recipe, built.meshes[label], s, built.used, built.not_used, built.by_half)
            self.variants.setdefault(self.case.names[label], {})[name] = v
            made.append(v)
        return made

    # -- what an agent can ask for ------------------------------------------------------------

    def survey(self) -> dict:
        return _plain(dataclasses.asdict(survey(self.case)))

    def build(self, structures: list[str], name: str, recipe: Recipe) -> list[dict]:
        if name == MEASURED:
            raise Refused("name_taken")
        for key in structures:
            if key not in self.variants:
                raise Refused("unknown_structure", structure=key, known=sorted(self.variants))
            if len(self.variants[key]) > MAX_VARIANTS and name not in self.variants[key]:
                raise Refused("no_more_variants", structure=key, limit=MAX_VARIANTS)
        for view_id in recipe.views:
            if view_id not in {v.id for v in self.case.views}:
                raise Refused("unknown_series", series=view_id)
        # While a recipe is tried, a helping series gives every second slice. The others judge.
        built = build(self.case, [self.case.label(k) for k in structures], recipe, shown_only=True)
        self.log.append({"do": "build", "structures": structures, "name": name, "recipe": recipe.model_dump()})
        rows = [self.row(self.case.names[v.scores.label], v) for v in self._store(built, name)]
        for r in rows:
            r["variants_left"] = MAX_VARIANTS + 1 - len(self.variants[r["structure"]])
        return rows

    def compare(self, structure: str, against: str = MEASURED) -> list[dict]:
        """A short table. ``against``: the variant every other one is weighed against."""
        if structure not in self.variants:
            raise Refused("unknown_structure", structure=structure, known=sorted(self.variants))
        if against not in self.variants[structure]:
            raise Refused("unknown_variant", structure=structure, name=against)
        rows = []
        for v in self.variants[structure].values():
            s = v.scores
            rows.append(
                {
                    "name": v.name,
                    "recipe": v.recipe.short() if v.name != MEASURED else "the pipeline's own",
                    "judges": {w.view: {"net": w.net, "spread": w.spread} for w in s.judges().values()},
                    "between_slices_mm": s.between_slices_mm,
                    "volume_change_pct": s.volume_change_pct,
                    "cannot_be_kept": self.objections(structure, v),
                }
                | self.verdict(structure, v, against=against)
            )
        return _plain(rows)

    def keep(self, structure: str, name: str) -> dict:
        v = self.variants.get(structure, {}).get(name)
        if v is None:
            raise Refused("unknown_variant", structure=structure, name=name)
        why = self.objections(structure, v)
        if why:
            raise Refused("not_kept", structure=structure, name=name, reasons=why)
        final = self.verdict(structure, v, held=True)
        self.log.append({"do": "keep", "structure": structure, "name": name, "verdict": final})
        if final["counts_as"] == "shown_better" and not any(g.startswith(JUDGE) for g in final["gains"]):
            # Only hidden slices of the home series speak for it. A variant that was drawn with
            # every series has no witness that took no part, and such a verdict has been wrong.
            final = {**final, "counts_as": "no_independent_judge"}
        if final["counts_as"] in ("worse", "mixed", "no_independent_judge"):
            # The slices that were held back speak against it, or nothing independent speaks for
            # it: the measured surface stays.
            self.kept[structure] = MEASURED
            return _plain({"structure": structure, "kept": MEASURED, "not_kept": name, "on_held_back_slices": final})
        self.kept[structure] = name
        said = {"structure": structure, "kept": name, "on_held_back_slices": final}
        if v.by_half:
            # The recipe was judged on slices it had not used. Now it gets all of them.
            label = self.case.label(structure)
            again = build(self.case, [label], v.recipe)
            whole = Variant(
                name, again.recipe, again.meshes[label], score(self.case, again, self._measured)[label],
                again.used, again.not_used,
            )  # fmt: skip
            said["built_again_with_all_slices"] = not self.objections(structure, whole)
            if said["built_again_with_all_slices"]:
                self.variants[structure][name] = whole
        return _plain(said)

    # -- what the scripts say -----------------------------------------------------------------

    def objections(self, structure: str, v: Variant) -> list[str]:
        if v.name == MEASURED:
            return []
        s, why = v.scores, []
        if not s.fits_labels:
            why.append("does_not_give_back_its_outlines")
        if s.from_measured_p95_mm is None or s.from_measured_p95_mm > MAX_FROM_MEASURED * self.case.model_mm:
            why.append("too_far_from_measured")
        if s.volume_change_pct is None or abs(s.volume_change_pct) > MAX_VOLUME_PCT:
            why.append("volume_changed_too_much")
        return why

    def verdict(self, structure: str, v: Variant, held: bool = False, against: str = MEASURED) -> dict:
        """What the images show of a variant against another one, by default the measured surface.
        Two witnesses count: every series that had no part in either (``edges_in_a_judging_series``),
        and slices of the home series that were hidden and predicted (``hidden_slices``). A
        difference counts when it is larger than the margin and than twice its own spread.
        ``shown_better`` needs a gain and no loss. An outline drawn with an image scores well on
        that image, so the home series and a series that was used say nothing here.

        ``held``: read the judges near the slices that were never shown while tuning."""
        if v.name == against:
            return {"counts_as": "measured" if against == MEASURED else "the_same", "gains": [], "losses": []}
        base = self.variants[structure][against].scores
        gains, losses, numbers = [], [], {}
        theirs = base.judges(held)
        for view_id, mine in v.scores.judges(held).items():
            if view_id not in theirs:
                continue
            gain = mine.net - theirs[view_id].net
            noise = 2 * float(np.hypot(mine.spread or 0.0, theirs[view_id].spread or 0.0))
            numbers[f"net_{view_id}"] = {"difference": gain, "counts_from": max(MARGIN, noise)}
            if abs(gain) >= max(MARGIN, noise):
                (gains if gain > 0 else losses).append(f"{JUDGE}:{view_id}")
        if v.scores.between_slices_mm and base.between_slices_mm:
            gain = 1 - v.scores.between_slices_mm / base.between_slices_mm
            numbers["hidden_slices"] = {"better_by_pct": 100 * gain, "counts_from": 100 * HIDDEN_MARGIN}
            if abs(gain) >= HIDDEN_MARGIN:
                (gains if gain > 0 else losses).append("hidden_slices")
        counts = "shown_better" if gains and not losses else "mixed" if gains else "worse" if losses else "not_shown_better"
        return {"against": against, "counts_as": counts, "gains": gains, "losses": losses, "differences": numbers}

    def inspect(self, structure: str, name: str, series: str, sheets: int = 3) -> dict:
        """Where a variant and a series disagree most: per slice of that series, how far the
        variant's cut lies from the outline traced on that slice. With a folder, the worst
        slices are written as sheets (SVG) with the layers ``model``, ``traced``, ``variant``."""
        v = self.variants.get(structure, {}).get(name)
        if v is None:
            raise Refused("unknown_variant", structure=structure, name=name)
        if series not in {x.id for x in self.case.views}:
            raise Refused("unknown_series", series=series)
        view, label = self.case.view(series), self.case.label(structure)
        if not self.case.moved(series).accepted:
            raise Refused("series_not_registered", series=series)
        cut = layers.section_lines(self.case, view, v.mesh)
        key = (series, label)
        if key not in self._traced:
            self._traced[key] = layers.traced_lines(self.case, view, label, Recipe())
        traced, rows = self._traced[key], []
        pitch = np.array(view.image.spacing)[[a for a in range(3) if a != view.axis]]
        area = {n: sum(_area(line * pitch) for line in traced[n]) for n in traced}
        most = max(area.values(), default=0.0)
        for n in sorted(set(cut) & set(traced)):
            mine, theirs = np.concatenate(cut[n]), np.concatenate(traced[n])
            out = cKDTree(theirs * pitch).query(mine * pitch)[0]
            back = cKDTree(mine * pitch).query(theirs * pitch)[0]
            d = np.concatenate([out, back])
            # Positive: the variant lies outside the outline traced on this slice.
            signed = np.where(layers.inside(mine, traced[n]), -out, out)
            rows.append(
                {
                    "slice": n,
                    "apart_mean_mm": float(d.mean()),
                    "apart_p95_mm": float(np.percentile(d, 95)),
                    "variant_outside_by_mm": float(signed.mean()),
                    # A slice that only grazes the structure shows little of it, and blurred.
                    "grazes": bool(area[n] < GRAZE * most),
                }
            )
        only = sorted(set(cut) ^ set(traced))
        rows.sort(key=lambda r: (r["grazes"], -r["apart_mean_mm"]))
        full = [r for r in rows if not r["grazes"]]
        written = []
        if self.folder is not None:
            for r in rows[:sheets]:
                n = r["slice"]
                path = self.folder / f"{structure}-{name}-{series}-{n:03d}.svg"
                sheet = {"model": layers.model_lines(view, label).get(n, []), "traced": traced[n], f"variant:{name}": cut[n]}
                path.write_text(layers.slice_svg(view, n, sheet))
                path.with_suffix(".png").write_bytes(layers.slice_png(view, n, sheet))
                written.append(str(path.with_suffix(".png")))
        role = "built_from" if series == self.case.home.id else "used" if series in v.used else "judge"
        return _plain(
            {
                "structure": structure, "name": name, "series": series, "role": role,
                "slices_compared": len(rows),
                "apart_mean_mm": float(np.mean([r["apart_mean_mm"] for r in full])) if full else None,
                "variant_outside_by_mm": float(np.mean([r["variant_outside_by_mm"] for r in full])) if full else None,
                "worst_slices": rows[:8],
                "colours_in_the_sheets": "blue: the model's outline; orange: traced on this slice; pink: the variant",
                "slices_where_only_one_has_the_structure": only[:12],
                "sheets": written,
            }
        )  # fmt: skip

    def parts(self, structure: str, name: str, against: str = MEASURED) -> dict:
        """Two variants part by part: where each series that judges both sees them on an edge,
        on the slices of the home series and between them, and on the walls that face the next
        slice and those that lie within a slice. An average can hide that one part gained and
        another lost. Read near the slices that are shown; the verdict of ``keep`` is not this."""
        known = self.variants.get(structure, {})
        if name not in known or against not in known:
            raise Refused("unknown_variant", structure=structure, name=name if name not in known else against)
        a, b = known[name], known[against]
        judges = [v.id for v in self.case.views if v.id not in a.used and v.id not in b.used]
        rows = []
        for part in PARTS:
            only = part_of(self.case, part)
            for view_id in judges:
                mine = witness(self.case, view_id, a.mesh, "judge", SHOWN, only)
                theirs = witness(self.case, view_id, b.mesh, "judge", SHOWN, only)
                if mine is None or theirs is None:
                    rows.append({"part": part, "series": view_id, "too_little_to_judge": True})
                    continue
                noise = 2 * float(np.hypot(mine.spread or 0.0, theirs.spread or 0.0))
                gain = mine.net - theirs.net
                rows.append(
                    {
                        "part": part,
                        "series": view_id,
                        "net": mine.net,
                        "net_of_the_other": theirs.net,
                        "difference": gain,
                        "counts_from": max(MARGIN, noise),
                        "says": "better" if gain >= max(MARGIN, noise) else "worse" if -gain >= max(MARGIN, noise) else "no_difference",
                        "points": mine.points,
                    }
                )
        self.log.append({"do": "parts", "structure": structure, "name": name, "against": against})
        return _plain({"structure": structure, "name": name, "against": against, "judging_series": judges, "parts": rows})

    def row(self, structure: str, v: Variant) -> dict:
        s = v.scores
        return _plain(
            {
                "structure": structure,
                "name": v.name,
                "recipe": v.recipe.short() if v.name != MEASURED else "the pipeline's own",
                "series_used": list(v.used),
                "series_left_out": v.not_used,
                "witnesses": [
                    {k: x for k, x in dataclasses.asdict(w).items() if k not in ("points", "offset_mm")}
                    for w in s.witnesses
                ],
                "between_slices_mm": s.between_slices_mm,
                "from_measured_mean_mm": s.from_measured_mean_mm,
                "from_measured_p95_mm": s.from_measured_p95_mm,
                "volume_change_pct": s.volume_change_pct,
                "gives_back_its_outlines": s.fits_labels,
                **self.verdict(structure, v),
                "cannot_be_kept": self.objections(structure, v),
            }
        )

    def result(self) -> dict[str, TriangleMesh]:
        """The surface of every structure as the sitting leaves it."""
        return {k: v[self.kept.get(k, MEASURED)].mesh for k, v in self.variants.items()}


def _area(line: np.ndarray) -> float:
    y, x = line[:, 0], line[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)


def _plain(x):
    """Rounded, for a reader: three decimals are more than any of these numbers is worth."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_plain(v) for v in x]
    if isinstance(x, float):
        return round(x, 3)
    return x
