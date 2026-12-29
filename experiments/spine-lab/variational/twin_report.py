"""Render the verified synthetic mesh comparison and the separate two-view site tests."""

import json
import math
from dataclasses import asdict
from statistics import median

import compare_twin as trial
import twin
from companion_report import LABELS as EARLIER_LABELS
from companion_report import PROFILES as ORIGINAL
from compare_gray import HERE
from paired_stats import summarize
from twin_stress import COHORTS

FOLDER = HERE / "twin-results"
LABELS = {
    **EARLIER_LABELS,
    "sheet": "Notched ridge",
    "twin": "Ridge · opposing step",
}
CHALLENGE = {
    "single": "Single step",
    "soft": "Broader blur",
    "low": "Low contrast",
    "layer": "Layer · 0.4–0.9 mm",
    "echo": "Echo · one step",
    "blank": "Bias and noise only",
}
PROFILES = {"fresh": ORIGINAL, "replay": ORIGINAL, "challenge": CHALLENGE}


def _check_sites(result, count, control):
    """The new site veto can only remove an estimate, preserving its location."""
    paired = result["paired"]
    before, after = result["13"], result["14"]
    for row in (before, after):
        accepted, pooled, wrong = row["accepted"], row["pooled"], row["wrong"]
        if not (
            all(type(x) is int for x in (paired, accepted, pooled))
            and 0 <= paired <= accepted <= pooled <= count
        ):
            raise ValueError("Invalid stress counts")
        if control:
            if wrong is not None:
                raise ValueError("Control has no target")
        elif type(wrong) is not int or not 0 <= wrong <= accepted:
            raise ValueError("Invalid stress misses")
        for key, size in (("mae", accepted), ("paired_mae", paired)):
            value = row[key]
            if control or not size:
                if value is not None:
                    raise ValueError("Unexpected stress error")
            elif not (type(value) in (int, float) and 0 <= value < math.inf):
                raise ValueError("Invalid stress error")

    removed = before["accepted"] - paired
    if (
        paired != after["accepted"]
        or before["pooled"] != after["pooled"]
        or before["paired_mae"] != after["paired_mae"]
        or after["mae"] != after["paired_mae"]
        or (not removed and before["mae"] != after["mae"])
        or (not control and not 0 <= before["wrong"] - after["wrong"] <= removed)
    ):
        raise ValueError("Inconsistent veto comparison")


def _stress(method):
    """Keep replay, fresh draws and the tilted acquisition challenge separate."""
    table = json.loads((FOLDER / "stress.json").read_bytes())
    n = table["count"]
    if table["method"] != method or type(n) is not int or n != 512:
        raise ValueError("Incompatible stress test")
    if set(table["cohorts"]) != set(COHORTS):
        raise ValueError("Incomplete stress cohorts")
    for group, seeds in COHORTS.items():
        entries = table["cohorts"][group]
        if set(entries) != set(map(str, seeds)):
            raise ValueError("Incomplete stress seeds")
        for cases in entries.values():
            if set(cases) != set(PROFILES[group]):
                raise ValueError("Incomplete stress cases")
            for case, result in cases.items():
                _check_sites(result, n, case in ("ramp", "blank"))
    return table


def _detectability(stress):
    data = json.loads((FOLDER / "oracle.json").read_bytes())
    rows = data["sites"]
    if data["method"] != stress["method"] or len({(r["seed"], r["site"]) for r in rows}) != len(
        rows
    ):
        raise ValueError("Unmatched synthetic sites")
    for r in rows:
        d = r["separation"]
        if (
            r["seed"] not in COHORTS["challenge"]
            or not 0 <= r["site"] < stress["count"]
            or type(r["blocked"]) is not bool
            or type(r["wrong"]) is not bool
            or not (math.isfinite(d) and d >= 0)
            or not math.isclose(r["ideal_error"], 0.5 * math.erfc(d / math.sqrt(8)), rel_tol=1e-12)
        ):
            raise ValueError("Inconsistent ideal error")
    for k, case in stress["cohorts"]["challenge"].items():
        selected = [r for r in rows if r["seed"] == int(k)]
        for reader in ("13", "14"):
            group = [r for r in selected if reader == "13" or not r["blocked"]]
            expected = case["layer"][reader]
            if (
                len(group) != expected["accepted"]
                or sum(r["wrong"] for r in group) != expected["wrong"]
            ):
                raise ValueError("Different layer sites")
    result = []
    for blocked in (True, False):
        selected = [r for r in rows if r["blocked"] == blocked]
        distances = [r["separation"] for r in selected]
        result.append(
            {
                "blocked": blocked,
                "count": len(selected),
                "min": min(distances),
                "max": max(distances),
                "median": median(distances),
                "error": median(r["ideal_error"] for r in selected),
            }
        )
    return result


def payload():
    method = trial.verify(FOLDER)
    stress = _stress(method)
    arms = dict(zip(trial.arms(method), ("13", "Repeat 13", "Ablation", "14"), strict=True))
    proof = json.loads((FOLDER / "validation.json").read_bytes())
    index = trial.checked(trial.read(FOLDER / "validation.csv"), method)
    if set(LABELS) != set(trial.SIGNAL):
        raise ValueError("Missing condition label")
    results = {}
    for key in trial.KEYS:
        arrays = [trial.matrix(index, m, key, tuple(LABELS)) for m in arms]
        reference = "repeat" if key == "harm" else "thirteen"
        change = arrays[-1] - arrays[trial.REFERENCES.index(reference)]
        results[key] = {
            "reference": reference,
            "summary": proof["stats"][key],
            "exploratory": {
                m: summarize(arrays[i], arrays[-1])
                for i, m in enumerate(trial.REFERENCES)
                if m != reference and arrays[i].mean() > 0
            },
            "means": [float(x.mean()) for x in arrays],
            "values": [x.T.tolist() for x in arrays],
            "better": int((change < -1e-10).sum()),
            "worse": int((change > 1e-10).sum()),
        }
    return {
        "method": method,
        "rule": asdict(twin.RULES[method]),
        "cap": twin.CAP,
        "arms": arms,
        "labels": list(LABELS.values()),
        "seeds": trial.TEST,
        "development": trial.DEV,
        "metrics": results,
        "p": dict(zip(proof["primary"], proof["joint"]["p_max"], strict=True)),
        "controls": len(trial.NULL) * len(trial.TEST),
        "active": [
            sum(
                float(r["peak"]) > 0 for (_, c, v), r in index.items() if c in trial.NULL and v == m
            )
            for m in arms
        ],
        "stress": stress,
        "detectability": _detectability(stress),
        "profiles": PROFILES,
    }


def render():
    template = (HERE / "twin_report.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    body = json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*TRIAL*/", body)


if __name__ == "__main__":
    (FOLDER / "estadisticas.html").write_text(render())
