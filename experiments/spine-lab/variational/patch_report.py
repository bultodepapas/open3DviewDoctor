"""Render the complete paired holdout as an interactive offline comparison."""

import json

import compare_patch as trial
from compare_gray import HERE
from weak_report import LABELS

FOLDER = HERE / "patch-results"


def payload():
    method = trial.verify(FOLDER)
    proof = json.loads((FOLDER / "validation.json").read_bytes())
    index = trial.checked(trial.read(FOLDER / "validation.csv"), method)
    labels = {**LABELS, "tilt": "Sólido inclinado", "blur": "Sólido con desenfoque"}
    if set(labels) != set(trial.SIGNAL):
        raise ValueError("Missing stress label")
    cases = tuple(labels)
    results = {}
    for key in trial.KEYS:
        arrays = [trial.matrix(index, m, key, cases) for m in ("ten", "repeat", method)]
        left = arrays[1 if key == "harm10" else 0]
        change = arrays[-1] - left
        results[key] = {
            "summary": proof["stats"][key],
            "means": [float(x.mean()) for x in arrays],
            "values": [x.T.tolist() for x in arrays],
            "better": int((change < -1e-10).sum()),
            "worse": int((change > 1e-10).sum()),
        }
    return {
        "labels": list(labels.values()),
        "seeds": trial.TEST,
        "metrics": results,
        "p": dict(zip(proof["metrics"], proof["joint"]["p_max"], strict=True)),
        "controls": len(trial.NULL) * len(trial.TEST),
    }


def render():
    template = (HERE / "patch_report.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    body = json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*TRIAL*/", body)


if __name__ == "__main__":
    (FOLDER / "estadisticas.html").write_text(render())
