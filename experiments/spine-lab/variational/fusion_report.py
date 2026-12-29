"""Build a self-contained synthetic comparison only after verifying all three trials."""

import json
from pathlib import Path

import cross_phantom
import weave_trial
from cross_report import SITES, VOLUME, _error, _index, _paired, _pool

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "fusion-results"
VOLUMES = {"linear": "Linear", "parallel": "Parallel", "weave": "Weave", "fusion": "Fusion"}
READERS = {"linear": "Linear", "cross": "Cross", "kriging": "Kriging", "fusion": "Fusion"}
SURFACES = {
    "fifteen": "Frozen 15",
    "repeat": "Repeat 15",
    "twin": "Extra 14",
    "ablation": "No quadratic",
}


def _volume(data):
    index = _index(data, VOLUME, VOLUMES)
    for row in index.values():
        for key in weave_trial.METRICS:
            _error(row[key])
    return _paired(index, data["seeds"], VOLUME, VOLUMES, weave_trial.METRICS)


def _check_site(row, count, target):
    n, k = row["accepted"], row["common"]
    if type(n) is not int or type(k) is not int or not 0 <= k <= n <= count:
        raise ValueError("Invalid site counts")
    _error(row["mae"], target and n)
    _error(row["paired_mae"], target and k)
    if n == k and row["mae"] != row["paired_mae"]:
        raise ValueError("Different errors on identical sites")
    if target and k and k * row["paired_mae"] > n * row["mae"] + 1e-10:
        raise ValueError("Common error exceeds total error")
    for key in ("wrong", "within"):
        value = row[key]
        if not target or (key == "within" and row["method"] == "linear"):
            if value is not None:
                raise ValueError("Unexpected outcome count")
        elif type(value) is not int or not 0 <= value <= n:
            raise ValueError("Invalid outcome count")


def _sites(data):
    """Compare identical sites first and disclose the cost of abstentions separately."""
    seeds, count = data["seeds"], data["count"]
    if type(count) is not int or count <= 0:
        raise ValueError("Invalid number of sites")
    cases = (*SITES, *cross_phantom.NULL)
    index = _index(data, cases, READERS)
    for seed in seeds:
        for case in cases:
            rows = [index[seed, case, m] for m in READERS]
            for row in rows:
                _check_site(row, count, case in SITES)
            if len({r["common"] for r in rows}) != 1:
                raise ValueError("Unmatched common subset")
            if rows[0]["common"] < sum(r["accepted"] for r in rows) - (len(rows) - 1) * count:
                raise ValueError("Impossible intersection")

    groups = [tuple(SITES), *((c,) for c in SITES)]
    pools = [
        [_pool([index[s, c, m] for s in seeds for c in group], count) for group in groups]
        for m in READERS
    ]
    return {
        "seeds": seeds,
        "cases": SITES,
        "methods": READERS,
        "metrics": {
            k: {"values": [[r[k] for r in group] for group in pools]} for k in ("paired_mae", "mae")
        },
        "controls": {
            c: [sum(index[s, c, m]["accepted"] for s in seeds) for m in READERS]
            for c in cross_phantom.NULL
        },
        "count": count,
        "pools": pools,
    }


def _mesh():
    import compare_fusion as trial
    from twin_report import LABELS

    choice = trial.verify(FOLDER)
    receipt = json.loads((FOLDER / "validation.json").read_bytes())
    index = trial.checked(trial.read(FOLDER / "validation.csv"), choice)
    labels = {**LABELS, "saddle": "Saddle", "artifact": "Saddle with shifted view"}
    methods = {**SURFACES, choice: "Fusion"}
    cases = {c: labels[c] for c in trial.SIGNAL}
    result = _paired(index, trial.TEST, cases, methods, trial.KEYS)
    for key, metric in result["metrics"].items():
        reference = "repeat" if key == "harm" else "fifteen"
        if metric["stats"][reference] != receipt["stats"][key]:
            raise ValueError("Surface comparison differs from verified receipt")
    result["p"] = dict(zip(receipt["primary"], receipt["joint"]["p_max"], strict=True))
    result["controls"] = [
        sum(float(index[s, c, m]["peak"]) > 0 for s in trial.TEST for c in trial.NULL)
        for m in methods
    ]
    result["count"] = len(trial.TEST) * len(trial.NULL)
    return result


def _calibration():
    import fusion_calibration as cal

    data = json.loads((FOLDER / "calibration.json").read_bytes())
    rows = data["rows"]
    expected = {(s, c) for s in cal.TEST for c in SITES}
    if (
        data["code"] != cal.sources()
        or data["seeds"] != list(cal.TEST)
        or data["calibration"] != list(cal.CALIBRATION)
        or data["count"] != cal.COUNT
        or len(data["scores"]) != len(cal.CALIBRATION)
        or data["target"] != 0.9
        or data["multiplier"] != max(data["scores"])
        or len(rows) != len(expected)
        or {(r["seed"], r["case"]) for r in rows} != expected
    ):
        raise ValueError("Unmatched calibration")
    for r in rows:
        for k in ("raw", "calibrated"):
            if not 0 <= r[k + "_within"] <= r["accepted"] <= cal.COUNT:
                raise ValueError("Invalid coverage")
            _error(r[k + "_width"], r["accepted"])
    return {k: data[k] for k in ("seeds", "calibration", "multiplier", "rows")}


def payload():
    import compare_consensus
    import compare_hybrid
    import fusion_bench

    volume, sites = fusion_bench.verify(FOLDER)
    mesh = _mesh()
    folder = HERE / "hybrid-results"
    compare_hybrid.verify(folder)
    patch = json.loads((folder / "comparison.json").read_bytes())
    mesh["patch"] = {k: patch[k] for k in ("replay", "tiles")}
    folder = HERE / "consensus-results"
    compare_consensus.verify(folder)
    final = json.loads((folder / "comparison.json").read_bytes())
    mesh["consensus"] = {k: final[k] for k in ("replay", "strips")}
    return {
        "volume": _volume(volume),
        "sites": {**_sites(sites), "calibration": _calibration()},
        "mesh": mesh,
    }


def render() -> str:
    template = (HERE / "fusion_report.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    body = json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*TRIAL*/", body)


if __name__ == "__main__":
    (FOLDER / "estadisticas.html").write_text(render())
