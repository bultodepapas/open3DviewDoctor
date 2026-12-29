"""Render the verified synthetic mesh comparison and the separate two-view site tests."""

import json
import math
from dataclasses import asdict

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


def payload():
    method = trial.verify(FOLDER)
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
        "stress": _stress(method),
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
