"""One sitting at the bench: the variants an agent made of each structure, and the one it keeps.

The agent chooses; scripts say what each choice is worth, and refuse a choice that leaves what the
model outlined. ``measured`` is the pipeline's own surface. It is always there and it is what
stays when nothing better was kept.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Literal

import numpy as np
from scipy.spatial import cKDTree

from trasluz.mesh import TriangleMesh
from trasluz.mesh.contact import contact

from . import layers
from .build import Built, build
from .case import Case
from .judge import MIN_SLICES, NEIGHBOURHOOD_EDGE, Comparison, Judge
from .judge import compare as by_slice
from .recipe import Recipe
from .score import HELD, PARTS, SHOWN, Scores, apart, part_of, score, witness
from .stress import Stress, stress
from .survey import survey

MEASURED = "measured"
#: Variants of one structure in one sitting, the measured one not counted.
MAX_VARIANTS = 12
#: A variant that is kept lies within this of the measured surface (95 % of it), in voxels of the
#: model; and its volume differs by no more than this.
MAX_FROM_MEASURED, MAX_VOLUME_PCT = 2.0, 3.0
#: Errors on hidden slices that differ by less than this share are not told apart (as in
#: ``prepare.holdout``).
HIDDEN_MARGIN = 0.05
#: The witness that can speak for keeping a variant: edges in a series that had no part in it.
JUDGE = "edges_in_a_judging_series"
#: A slice whose outline holds less than this share of the largest one only grazes the structure.
GRAZE = 0.25


class Refused(ValueError):
    """An order that the bench does not carry out. ``code`` says why."""

    def __init__(self, code: str, **said):
        super().__init__(code)
        self.code, self.said = code, said


def digest(mesh: TriangleMesh) -> str:
    """SHA-256 of the coordinates and the triangles, bit for bit."""
    h = hashlib.sha256(f"{len(mesh.points)} {len(mesh.triangles)} ".encode())
    h.update(np.ascontiguousarray(mesh.points, dtype="<f8").tobytes())
    h.update(np.ascontiguousarray(mesh.triangles, dtype="<i8").tobytes())
    return h.hexdigest()


@dataclass(frozen=True)
class Variant:
    name: str
    recipe: Recipe
    mesh: TriangleMesh
    scores: Scores
    digest: str
    """Of ``mesh`` when it was scored. The scores are of that shape and of no other."""
    used: tuple[str, ...]
    not_used: dict[str, str]
    by_half: tuple[str, ...] = ()
    """Helping series that gave every second slice only. Their other slices judge the variant."""


@dataclass(frozen=True)
class Kept:
    """The shape a structure leaves the sitting with, and the one that the verdict was about."""

    name: str
    mesh: TriangleMesh
    digest: str
    judged_digest: str
    """Of the shape that ``keep`` was asked about and that the held-back slices judged."""
    judged: Literal["as_judged", "judged_again", "not_judged", "measured"]
    """``as_judged``: it is that shape. ``judged_again``: built again with every slice, and the
    series in ``judges`` spoke for the new shape too. ``not_judged``: built again, and no series
    was left to judge it. ``measured``: the pipeline's own surface stays."""
    judges: tuple[str, ...] = ()

    def record(self) -> dict:
        return {
            "kept_shape": self.digest,
            "judged_shape": self.judged_digest,
            "the_kept_shape_is": self.judged,
            "judges": list(self.judges),
        }


@dataclass
class Bench:
    case: Case
    variants: dict[str, dict[str, Variant]] = field(default_factory=dict)
    kept: dict[str, str] = field(default_factory=dict)
    shapes: dict[str, Kept] = field(default_factory=dict)
    """What ``keep`` settled, by structure. A variant itself is never changed by it."""
    judge: Judge = NEIGHBOURHOOD_EDGE
    """What decides whether a line lies where it should. The only place to exchange it."""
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
        for label, s in score(self.case, built, self._measured, self.judge).items():
            v = self._variant(built, name, label, s)
            self.variants.setdefault(self.case.names[label], {})[name] = v
            made.append(v)
        return made

    def _variant(self, built: Built, name: str, label: int, s: Scores) -> Variant:
        mesh = built.meshes[label]
        return Variant(name, built.recipe, mesh, s, digest(mesh), built.used, built.not_used, built.by_half)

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
                    "judges": {w.view: {"net": w.net, "spread": w.spread, "slices": w.slices} for w in s.judges().values()},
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
        base = self.variants[structure][MEASURED]
        for x in (v, base):
            _unchanged(structure, x.name, x.mesh, x.digest)
        why = self.objections(structure, v)
        if why:
            raise Refused("not_kept", structure=structure, name=name, reasons=why)
        final = self.last_word(structure, v)
        self.log.append({"do": "keep", "structure": structure, "name": name, "verdict": final})
        said = {"structure": structure, "on_held_back_slices": final}
        if final["counts_as"] != "shown_better":
            # Nothing but a gain that lasts moves the measured surface: not a loss, not a mixed
            # answer, and not an answer that shows no difference.
            kept = Kept(MEASURED, base.mesh, base.digest, v.digest, "measured")
            said |= {"kept": MEASURED} | ({} if name == MEASURED else {"not_kept": name})
        else:
            kept = Kept(name, v.mesh, v.digest, v.digest, "as_judged", self._who(final))
            if v.by_half:
                kept, about = self._with_all_slices(structure, v, kept)
                said |= about
            said["kept"] = name
        self.kept[structure], self.shapes[structure] = kept.name, kept
        said["record"] = kept.record()
        self.log[-1]["record"] = said["record"]
        return _plain(said)

    def _with_all_slices(self, structure: str, v: Variant, judged: Kept) -> tuple[Kept, dict]:
        """The recipe was judged on slices it had not used. Built with all of them it is another
        shape, which the verdict was not about. A series that still has no part in it judges it
        again, on the same held-back slices; if it does not speak for the new shape, the judged one
        is kept. Where no such series is left, the new shape is kept and recorded as not judged."""
        label = self.case.label(structure)
        built = build(self.case, [label], v.recipe)
        whole = self._variant(built, v.name, label, score(self.case, built, self._measured, self.judge)[label])
        mean, p95 = apart(whole.mesh, v.mesh)
        about: dict = {"built_again_with_all_slices": False, "apart_from_the_judged_shape_mm": {"mean": mean, "p95": p95}}
        if why := self.objections(structure, whole):
            return judged, about | {"why_not": why}
        how, judges = "not_judged", ()
        if whole.scores.judges(held=True):
            again = self.last_word(structure, whole)
            about["the_new_shape_on_held_back_slices"] = again
            if again["counts_as"] != "shown_better":
                return judged, about | {"why_not": ["not_shown_better_when_judged_again"]}
            how, judges = "judged_again", self._who(again)
        about["built_again_with_all_slices"] = True
        return Kept(v.name, whole.mesh, whole.digest, v.digest, how, judges), about

    @staticmethod
    def _who(verdict: dict) -> tuple[str, ...]:
        return tuple(g.split(":")[1] for g in verdict["gains"] if g.startswith(JUDGE))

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
        difference is taken slice by slice, on the slices that both surfaces reach, and counts when
        it is larger than the margin and than what its own spread allows (``judge.compare``).
        ``shown_better`` needs a gain and no loss. An outline drawn with an image scores well on
        that image, so the home series and a series that was used say nothing here.

        ``held``: read the judges on the slices that were never shown while tuning."""
        if v.name == against:
            return {"counts_as": "measured" if against == MEASURED else "the_same", "gains": [], "losses": []}
        base = self.variants[structure][against].scores
        gains, losses, numbers = [], [], {}
        theirs = base.judges(held)
        for view_id, mine in v.scores.judges(held).items():
            if view_id not in theirs:
                continue
            got = by_slice(mine.by_slice, theirs[view_id].by_slice, self.judge.margin)
            numbers[f"net_{view_id}"] = _numbers(got)
            if got is not None and got.says in ("better", "worse"):
                (gains if got.says == "better" else losses).append(f"{JUDGE}:{view_id}")
        if v.scores.between_slices_mm and base.between_slices_mm:
            gain = 1 - v.scores.between_slices_mm / base.between_slices_mm
            numbers["hidden_slices"] = {"better_by_pct": 100 * gain, "counts_from": 100 * HIDDEN_MARGIN}
            if abs(gain) >= HIDDEN_MARGIN:
                (gains if gain > 0 else losses).append("hidden_slices")
        counts = "shown_better" if gains and not losses else "mixed" if gains else "worse" if losses else "not_shown_better"
        return {"against": against, "counts_as": counts, "gains": gains, "losses": losses, "differences": numbers}

    def last_word(self, structure: str, v: Variant) -> dict:
        """The verdict from the held-back slices, for ``keep``. A gain counts only if a series that
        had no part in the variant shows it, and if it lasts when that series is moved by what its
        registration does not know (``stress``)."""
        final = self.verdict(structure, v, held=True)
        if final["counts_as"] != "shown_better":
            return final
        who = self._who(final)
        if not who:
            # Only hidden slices of the home series speak for it. A variant that was drawn with
            # every series has no witness that took no part, and such a verdict has been wrong.
            return {**final, "counts_as": "no_independent_judge"}
        base = self.variants[structure][MEASURED].mesh
        shaken = [stress(self.case, view_id, v.mesh, base, HELD, self.judge) for view_id in who]
        final["stress"] = {s.view: _said(s) for s in shaken if s is not None}
        if any(s is None or s.flips for s in shaken):
            final["counts_as"] = "mixed"
        return final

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
            of_a, of_b = part_of(self.case, part, a.mesh), part_of(self.case, part, b.mesh)
            for view_id in judges:
                mine = witness(self.case, view_id, a.mesh, "judge", SHOWN, of_a, self.judge)
                theirs = witness(self.case, view_id, b.mesh, "judge", SHOWN, of_b, self.judge)
                got = None if mine is None or theirs is None else by_slice(mine.by_slice, theirs.by_slice, self.judge.margin)
                rows.append({"part": part, "series": view_id, **_numbers(got)})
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
                    {k: x for k, x in dataclasses.asdict(w).items() if k not in ("by_slice", "offset_mm")}
                    for w in s.witnesses
                ],
                "between_slices_mm": s.between_slices_mm,
                "from_measured_mean_mm": s.from_measured_mean_mm,
                "from_measured_p95_mm": s.from_measured_p95_mm,
                "farthest_from_measured": None if s.from_measured_farthest is None else dataclasses.asdict(s.from_measured_farthest),
                "measured_farthest_from_it": None if s.measured_farthest is None else dataclasses.asdict(s.measured_farthest),
                "volume_change_pct": s.volume_change_pct,
                "gives_back_its_outlines": s.fits_labels,
                **self.verdict(structure, v),
                "cannot_be_kept": self.objections(structure, v),
            }
        )

    def neighbours(self) -> list[dict]:
        """Where two structures, as the sitting leaves them, run into each other. Structures are
        built together but kept one by one, and two that come from different recipes were never
        fitted to each other. It says so and refuses nothing."""
        now, rows = self.result(), []
        box = {k: (m.points.min(axis=0), m.points.max(axis=0)) for k, m in now.items()}
        for a, b in combinations(sorted(now), 2):
            if np.any(box[a][0] > box[b][1]) or np.any(box[b][0] > box[a][1]):
                continue
            found = contact(now[a], now[b])
            rows.append(
                {
                    "structures": [a, b],
                    "kept": [self.kept.get(a, MEASURED), self.kept.get(b, MEASURED)],
                    "overlap": found.overlap,
                    "deepest_mm": found.depth_mm,
                    "deepest_at": found.deepest_at,
                    "crossings": found.crossings,
                    "wholly_inside": found.first_inside_second + found.second_inside_first,
                    "gap_mm": found.gap_mm,
                }
            )
        return _plain(rows)

    def result(self) -> dict[str, TriangleMesh]:
        """The surface of every structure as the sitting leaves it. A shape whose coordinates are
        not those of its record is refused."""
        out = {}
        for structure, known in self.variants.items():
            x = self.shapes.get(structure) or known[MEASURED]
            _unchanged(structure, x.name, x.mesh, x.digest)
            out[structure] = x.mesh
        return out


def _unchanged(structure: str, name: str, mesh: TriangleMesh, recorded: str) -> None:
    found = digest(mesh)
    if found != recorded:
        raise Refused("shape_changed_since_it_was_judged", structure=structure, name=name, recorded=recorded, found=found)


def _numbers(c: Comparison | None) -> dict:
    """A comparison for a reader."""
    if c is None:
        return {"says": "too_little_to_judge", "slices": 0, "slices_needed": MIN_SLICES}
    return {
        "says": c.says,
        "net": c.net,
        "net_of_the_other": c.net_of_the_other,
        "difference": c.difference,
        "spread": c.spread,
        "counts_from": c.counts_from,
        "slices": c.slices,
        "length_lost_pct": list(c.length_lost_pct),
    }


def _said(s: Stress) -> dict:
    return {
        "moved_by_mm": s.size_mm,
        "size_from": s.size_from,
        "cut_off_the_middle_by_mm": s.depth_mm,
        "difference": s.difference,
        "lowest": s.lowest(),
        "undone_by": list(s.undone_by),
        "note": "other depths are a sensitivity of the cut, not a second witness",
    }


def _area(line: np.ndarray) -> float:
    y, x = line[:, 0], line[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2)


def _plain(x):
    """Rounded, for a reader: three decimals are more than any of these numbers is worth."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_plain(v) for v in x]
    if isinstance(x, float | np.floating):
        return round(x, 3)
    return x
