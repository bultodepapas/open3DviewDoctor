"""Render the four synthetic contour fits from the checked holdout."""

import json

import compare_margin as trial
from compare_gray import HERE
from paired_stats import summarize
from weak_report import LABELS

from trasluz.core.hashing import sha256_file

FOLDER = HERE / "margin-results"
ARMS = {"eleven": "11", "reuse": "Reutilizar", "box": "Perfil uniforme", "shrink": "12"}


def payload():
    method = trial.verify(FOLDER)
    if (*trial.REFERENCES, method) != tuple(ARMS):
        raise ValueError("The report describes the selected shrink rule")
    proof = json.loads((FOLDER / "validation.json").read_bytes())
    index = trial.checked(trial.read(FOLDER / "validation.csv"), method)
    labels = {
        **LABELS,
        "tilt": "Sólido inclinado",
        "blur": "Sólido con desenfoque",
        "rim": "Cinco lóbulos · banda",
        "fuzzy": "Cinco lóbulos · desenfoque",
    }
    if set(labels) != set(trial.SIGNAL):
        raise ValueError("Missing stress label")
    cases = tuple(labels)
    results = {}
    for key in trial.KEYS:
        arrays = [trial.matrix(index, m, key, cases) for m in ARMS]
        reference = "reuse" if key == "harm" else "eleven"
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
    sweep = json.loads((FOLDER / "sweep.json").read_bytes())
    if any(sha256_file(HERE / k) != v for k, v in sweep["code"].items()):
        raise ValueError("Changed site experiment")
    return {
        "sweep": sweep,
        "arms": ARMS,
        "labels": list(labels.values()),
        "seeds": trial.TEST,
        "metrics": results,
        "p": dict(zip(proof["primary"], proof["joint"]["p_max"], strict=True)),
        "controls": len(trial.NULL) * len(trial.TEST),
        "active": [
            sum(
                float(r["peak"]) > 0 for (_, c, v), r in index.items() if c in trial.NULL and v == m
            )
            for m in ARMS
        ],
    }


def render():
    template = (HERE / "margin_report.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    body = json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*TRIAL*/", body)


if __name__ == "__main__":
    (FOLDER / "estadisticas.html").write_text(render())
