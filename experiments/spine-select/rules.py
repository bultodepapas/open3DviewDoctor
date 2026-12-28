"""What each judge would do with the raw numbers of run_subjects.py: name one candidate, or keep the reference.

A judge is a function (structure, person) -> (chosen, {candidate: margin}). The margin is in the judge's own unit,
0 is the reference, None means that the judge cannot say. Nothing in here reads a truth.
"""

from __future__ import annotations

from dataclasses import dataclass

import _paths  # noqa: F401
import numpy as np
from choose10 import differences, select_one, summarize
from measures import REFERENCE, SHELLS_MM

FAMILIES = {"t1": "t1", "stir": "stir", "ax1": "axial"}
MIN_MM = 10.0  # as MIN_LENGTH_MM of the v10 statistic


@dataclass(frozen=True)
class Frozen:
    """Everything that was set on the development subjects. ``None`` until then."""

    edge_margin: float = 0.02  #: J3, J5: verify/image_edges.MARGIN
    hidden_margin: float = 0.05  #: J4: share of the reference's error, as the modeller's bench does
    kappa: float = 0.5  #: J7: contrast against spread below which a slice does not count
    shell: float = 1.0  #: J8: depth in mm
    region_margin: float = 0.002  #: J8: rise in AUC that counts, on each half
    j2_pp: float = 5.0  #: J2: least value (percentage points) for a change


@dataclass
class Person:
    """The JSON of one person and start."""

    said: dict
    rule: Frozen = Frozen()

    @property
    def structures(self) -> dict:
        return self.said["structures"]

    def tags(self, key: str) -> list[str]:
        return [t for t in self.structures[key]["tags"] if t != REFERENCE]

    # -- J1, J2: the v10 statistic ------------------------------------------------------

    def v10_series(self, phase: int) -> dict:
        return {
            slot: {k: r for k, r in phases[str(phase)].items()}
            for slot, phases in self.said["raw"]["v10"].items()
            if slot in FAMILIES
        }

    def v10_choice(self, key: str, series: dict) -> tuple[str, dict]:
        """``select_one`` as coded. Its margin is the value it ranks by, also where a rule refuses."""
        here = {s: r for s, r in series.items() if key in r}
        tags = [t for t in self.tags(key) if all(t in r[key]["values"] for r in here.values())]
        trials = {t: {"roughness_pct": self.structures[key]["tags"][t]["roughness_pct"],
                      "mean_mm": self.structures[key]["tags"][t]["moved_mean"]} for t in tags}  # fmt: skip
        got = select_one({"trials": trials}, here, key)
        margins = {
            t: r["score_pp"] - 0.20 * trials[t]["mean_mm"] for t, r in got["ranking"].items() if r is not None
        }
        return got["source"], {t: (margins.get(t) if here else None) for t in self.tags(key)}

    def j1(self, key):
        return self.v10_choice(key, self.v10_series(0))

    # -- J7: the same rule on owned edges -----------------------------------------------

    def owned_series(self, phase: int) -> dict:
        """The table ``measured`` would give, from the signed sums of the slices whose contrast is clear."""
        out = {}
        for slot, parts in self.said["raw"]["signed"].items():
            if slot not in FAMILIES:
                continue
            for key, slices in parts.items():
                tags = [REFERENCE, *self.tags(key)]
                ever = [t for t in tags if any("owned" in r.get(t, {}) for r in slices.values())]
                use = [r for i, r in slices.items() if int(i) % 2 == phase and abs(r["contrast"]) >= self.rule.kappa
                       and all("owned" in r.get(t, {}) for t in ever)]  # fmt: skip
                if not use:
                    continue
                values = {}
                for t in ever:
                    total = np.sum([r[t]["owned"] for r in use], axis=0)
                    if total[:, 0].min() < MIN_MM:
                        break
                    values[t] = [[100 * (hit - moved) / mm, mm] for mm, hit, moved in total.tolist()]
                else:
                    out.setdefault(slot, {})[key] = {"values": values}
        return out

    def j7(self, key):
        return self.v10_choice(key, self.owned_series(0))

    # -- J8: regions ----------------------------------------------------------------------

    def region_rise(self, key: str, phase: int, least_series: int = 2) -> dict[str, float]:
        """Rise in AUC over the reference, slices weighted by length, families equal."""
        column = 1 + SHELLS_MM.index(self.rule.shell)
        rises: dict[str, list] = {}
        for slot, parts in self.said["raw"]["signed"].items():
            if slot not in FAMILIES or key not in parts:
                continue
            for t in self.tags(key):
                total = np.zeros(4)
                for i, r in parts[key].items():
                    if int(i) % 2 != phase or "auc" not in r.get(t, {}) or "auc" not in r.get(REFERENCE, {}):
                        continue
                    if abs(r["contrast"]) < self.rule.kappa:
                        continue
                    a, b = r[t]["auc"], r[REFERENCE]["auc"]
                    if not np.isfinite([a[column], b[column]]).all():
                        continue
                    turn = (lambda x: x) if r["contrast"] > 0 else (lambda x: 1 - x)
                    total += [a[0], a[0] * turn(a[column]), b[0], b[0] * turn(b[column])]
                if min(total[0], total[2]) >= MIN_MM:
                    rises.setdefault(t, []).append(total[1] / total[0] - total[3] / total[2])
        return {t: float(np.mean(v)) for t, v in rises.items() if len(v) >= least_series}

    def j8(self, key):
        a, b = self.region_rise(key, 0), self.region_rise(key, 1)
        margin = {t: min(a[t], b[t]) if t in a and t in b else None for t in self.tags(key)}
        return best(margin, self.rule.region_margin), margin

    # -- J3, J5: a run's own measure -----------------------------------------------------

    def edge(self, key: str, slot: str):
        rows = self.said["raw"]["edges"].get(slot, {}).get(key, {})
        base = rows.get(REFERENCE)
        margin = {t: rows[t][0] - base[0] if base and t in rows else None for t in self.tags(key)}
        return best(margin, self.rule.edge_margin), margin

    def j3(self, key):
        return self.edge(key, "home")

    def j5(self, key):
        return self.edge(key, "t1")

    # -- J4: hidden slices ----------------------------------------------------------------

    def j4(self, key):
        tags = self.structures[key]["tags"]
        base = tags[REFERENCE].get("hidden")
        margin = {
            t: 1 - tags[t]["hidden"][0] / base[0] if base and tags[t].get("hidden") else None for t in self.tags(key)
        }
        return best(margin, self.rule.hidden_margin), margin

    # -- J0, J2, J6 -----------------------------------------------------------------------

    def j0(self, key):
        return REFERENCE, dict.fromkeys(self.tags(key), 0.0)

    def j2(self, key):
        """J1 with one change: the value must reach ``j2_pp`` and not 0.025."""
        series = self.v10_series(0)
        _, margin = self.v10_choice(key, series)
        allowed = self.v10_allowed(key, series)
        return best({t: m for t, m in margin.items() if t in allowed}, self.rule.j2_pp), margin

    def v10_allowed(self, key: str, series: dict) -> set[str]:
        """Candidates that ``select_one`` would let in, not only the one it takes."""
        out = set()
        for t in self.tags(key):
            here = {s: r for s, r in series.items() if key in r and t in r[key]["values"]}
            r = summarize(differences(here, key, t))
            fact = self.structures[key]["tags"][t]
            if r is None or fact["roughness_pct"] > 4:
                continue
            value = r["score_pp"] - 0.20 * fact["moved_mean"]
            if r["center_pp"] > 0 and r["depth_pp"] > 0 and r["votes"] >= 2 and value > 0.025:
                out.add(t)
        return out

    def conjunction(self, key, series, second):
        """Preferred over the reference by all: the statistic, ``second``, and hidden slices or else T1."""
        ranked = self.v10_choice(key, series)[1]
        ok = self.v10_allowed(key, series)
        two, limit = second
        four, five = self.j4(key)[1], self.j5(key)[1]
        ok = {t for t in ok if two.get(t) is not None and two[t] > limit}
        ok = {
            t for t in ok
            if (four[t] > self.rule.hidden_margin if four[t] is not None
                else five[t] is not None and five[t] > self.rule.edge_margin)
        }  # fmt: skip
        margin = {t: (ranked[t] if t in ok else None) for t in self.tags(key)}
        return best(margin, 0.0), margin

    def j6a(self, key):
        return self.conjunction(key, self.v10_series(0), (self.j3(key)[1], self.rule.edge_margin))

    def j6b(self, key):
        return self.conjunction(key, self.owned_series(0), (self.j8(key)[1], self.rule.region_margin))

    # -- the audit of v10 -----------------------------------------------------------------

    def audit(self, key: str, chosen: str, series: dict) -> bool | None:
        """The other half of the slices, for one structure: at every depth a gain in every series."""
        found = differences({s: r for s, r in series.items() if key in r and chosen in r[key]["values"]}, key, chosen)
        return bool(min(min(v) for v in found.values()) > 0) if found else None

    def hold(self, chosen: dict[str, str], series: dict) -> bool:
        """The rule of v10 as coded, over the whole assembly: every series, both families, all depths."""
        for rows in series.values():
            for family in ("vertebrae", "discs"):
                keys = [k for k in rows if self.structures[k]["group"] == family and chosen.get(k) in rows[k]["values"]]
                if not keys:
                    return True
                if min(np.mean([differences({"x": rows}, k, chosen[k])["x"] for k in keys], axis=0)) <= 0:
                    return True
        return False


def best(margin: dict, least: float) -> str:
    good = {t: m for t, m in margin.items() if m is not None and m > least}
    return max(sorted(good), key=good.get) if good else REFERENCE


JUDGES = {
    "J0": Person.j0, "J1": Person.j1, "J2": Person.j2, "J3": Person.j3, "J4": Person.j4, "J5": Person.j5,
    "J6a": Person.j6a, "J6b": Person.j6b, "J7": Person.j7, "J8": Person.j8,
}  # fmt: skip
