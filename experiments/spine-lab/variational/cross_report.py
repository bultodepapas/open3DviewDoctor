"""Offline comparisons on simulated intensities, missing-slice offsets and surfaces."""

import json
import math
from pathlib import Path

import cross_calibration
import cross_hidden
import cross_phantom
import numpy as np
import weave_trial
from paired_stats import summarize

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "cross-results"
VOLUME = {
    "smooth": "Smooth surface",
    "notch": "Notch",
    "bands": "Internal bands",
    "noise": "High noise",
    "gain": "Contrast change",
    "displaced": "Shifted view",
}
SITES = {
    "smooth": "Planar slope",
    "curved": "Curve",
    "kink": "Crease",
    "offset": "Shifted view",
    "blur": "Blur and noise",
}
READERS = {"linear": "Linear", "cross": "Cross", "kriging": "Kriging"}


def _index(data, cases, methods):
    seeds = data["seeds"]
    if not seeds or any(type(s) is not int for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("Expected distinct synthetic seeds")
    rows = data["rows"]
    index = {(r["seed"], r["case"], r["method"]): r for r in rows}
    expected = {(s, c, m) for s in seeds for c in cases for m in methods}
    if len(index) != len(rows) or set(index) != expected:
        raise ValueError("Incomplete or duplicated trial")
    return index


def _error(value, available=True):
    if not available:
        if value is not None:
            raise ValueError("Unexpected error without a target")
    elif type(value) not in (int, float) or not 0 <= value < math.inf:
        raise ValueError("Invalid absolute error")


def _paired(index, seeds, cases, methods, keys):
    """Aggregate complete grids only. Keep all comparisons paired by seed."""
    metrics = {}
    for key in keys:
        grid = {
            m: np.array([[float(index[s, c, m][key]) for c in cases] for s in seeds])
            for m in methods
        }
        candidate = grid[next(reversed(methods))]
        stats = {m: summarize(grid[m], candidate) for m in list(methods)[:-1] if grid[m].mean() > 0}
        metrics[key] = {
            "values": [[float(x.mean()), *x.mean(0).tolist()] for x in grid.values()],
            "stats": stats,
        }
    return {"seeds": seeds, "cases": cases, "methods": methods, "metrics": metrics}


def _weave(data):
    index = _index(data, weave_trial.CASES, weave_trial.METHODS)
    if tuple(data["seeds"]) != weave_trial.TEST or tuple(VOLUME) != weave_trial.CASES:
        raise ValueError("Unexpected interpolation design")
    for row in index.values():
        for key in weave_trial.METRICS:
            _error(row[key])
    methods = {"linear": "Linear", "parallel": "Parallel", "weave": "Weave"}
    return _paired(index, data["seeds"], VOLUME, methods, weave_trial.METRICS)


def _pool(rows, count):
    """Pool absolute errors over eligible sites, preserving the two denominators."""
    total = len(rows) * count
    accepted = sum(r["accepted"] for r in rows)
    common = sum(r["common"] for r in rows)

    def mean(key, size, n):
        if n:
            return math.fsum(r[key] * r[size] for r in rows if r[size]) / n

    valid = [r for r in rows if r["accepted"]]
    within = None
    if accepted and all(r["within"] is not None for r in valid):
        within = sum(r["within"] for r in valid)
    return {
        "total": total,
        "accepted": accepted,
        "common": common,
        "mae": mean("mae", "accepted", accepted),
        "paired_mae": mean("paired_mae", "common", common),
        "wrong": sum(r["wrong"] for r in valid),
        "within": within,
    }


def _hidden(data):
    seeds, count = data["seeds"], data["count"]
    cases = cross_phantom.SIGNAL + cross_phantom.NULL
    index = _index(data, cases, READERS)
    if (
        tuple(SITES) != cross_phantom.SIGNAL
        or type(count) is not int
        or count != cross_hidden.COUNT
        or tuple(seeds) != cross_hidden.SEEDS
    ):
        raise ValueError("Invalid hidden-slice design")
    for s in seeds:
        for c in cases:
            targets = c in SITES
            rows = [index[s, c, m] for m in READERS]
            for r in rows:
                n, k = r["accepted"], r["common"]
                if type(n) is not int or type(k) is not int or not 0 <= k <= n <= count:
                    raise ValueError("Invalid site counts")
                _error(r["mae"], targets and n)
                _error(r["paired_mae"], targets and k)
                if n == k and r["mae"] != r["paired_mae"]:
                    raise ValueError("Mismatched errors for identical subsets")
                for key in ("wrong", "within"):
                    v = r[key]
                    if not targets or (key == "within" and r["method"] == "linear"):
                        if v is not None:
                            raise ValueError("Unexpected outcome count")
                    elif type(v) is not int or not 0 <= v <= n:
                        raise ValueError("Invalid outcome count")
            if len({r["common"] for r in rows}) != 1:
                raise ValueError("Unmatched common subset")
            if rows[0]["common"] < sum(r["accepted"] for r in rows) - (len(rows) - 1) * count:
                raise ValueError("Impossible intersection")
    pools = [
        [
            _pool([index[s, c, m] for s in seeds for c in group], count)
            for group in [tuple(SITES), *((c,) for c in SITES)]
        ]
        for m in READERS
    ]
    metrics = {
        k: {"values": [[r[k] for r in group] for group in pools]} for k in ("paired_mae", "mae")
    }
    controls = {
        c: [sum(index[s, c, m]["accepted"] for s in seeds) for m in READERS]
        for c in cross_phantom.NULL
    }
    return {
        "seeds": seeds,
        "cases": SITES,
        "methods": READERS,
        "metrics": metrics,
        "pools": pools,
        "controls": controls,
        "count": count,
    }


def _mesh():
    if not (FOLDER / "validation.json").is_file():
        return None
    import compare_cross as trial
    from twin_report import LABELS

    choice = trial.verify(FOLDER)
    proof = json.loads((FOLDER / "validation.json").read_bytes())
    index = trial.checked(trial.read(FOLDER / "validation.csv"), choice)
    methods = {
        "fourteen": "Frozen 14",
        "repeat": "Repeat 14",
        "ablation": "No adjacent",
        choice: "15",
    }
    cases = {c: LABELS[c] for c in trial.SIGNAL}
    result = _paired(index, trial.TEST, cases, methods, trial.KEYS)
    result["p"] = dict(zip(proof["primary"], proof["joint"]["p_max"], strict=True))
    result["controls"] = [
        sum(float(index[s, c, m]["peak"]) > 0 for s in trial.TEST for c in trial.NULL)
        for m in methods
    ]
    result["count"] = len(trial.TEST) * len(trial.NULL)
    return result


def _calibration(data):
    seeds = data["seeds"]
    cases = cross_phantom.SIGNAL
    rows = data["rows"]
    expected = {(s, c) for s in cross_calibration.TEST for c in cases}
    if (
        seeds != list(cross_calibration.TEST)
        or data["calibration"] != list(cross_hidden.SEEDS)
        or data["count"] != cross_hidden.COUNT
        or len(rows) != len(expected)
        or {(r["seed"], r["case"]) for r in rows} != expected
        or len(data["scores"]) != len(cross_hidden.SEEDS)
        or data["multiplier"] != max(data["scores"])
        or data["target"] != 0.9
        or data["fallback"] != cross_calibration.FALLBACK
    ):
        raise ValueError("Incomplete interval check")
    for row in rows:
        if not 0 <= row["fallback"] <= row["accepted"] <= data["count"]:
            raise ValueError("Invalid fallback counts")
        for prefix in ("raw", "calibrated"):
            _error(row[prefix + "_width"], row["accepted"] > 0)
            if not 0 <= row[prefix + "_within"] <= row["accepted"]:
                raise ValueError("Invalid coverage")
    return data


def payload():
    hidden = _hidden(json.loads((FOLDER / "hidden.json").read_bytes()))
    hidden["intervals"] = _calibration(json.loads((FOLDER / "calibration.json").read_bytes()))
    return {
        "weave": _weave(json.loads((FOLDER / "weave.json").read_bytes())),
        "hidden": hidden,
        "mesh": _mesh(),
    }


def render() -> str:
    template = (HERE / "cross_report.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    body = json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*TRIAL*/", body)


if __name__ == "__main__":
    (FOLDER / "estadisticas.html").write_text(render())
