"""Render the verified synthetic comparison and a separate two-view stress test."""

import json
import math
from dataclasses import asdict

import companion
import compare_companion as trial
from companion_stress import SEEDS
from compare_gray import HERE
from paired_stats import summarize

FOLDER = HERE / "companion-results"
LABELS = {
    "clean": "Clean signal",
    "weak": "Weak contrast",
    "magnitude": "Magnitude noise",
    "faint": "Curved · faint",
    "coils": "Curved · four channels",
    "decoy": "Outer edge",
    "mirror": "Inner edge",
    "offset": "Misalignment",
    "ringing": "Ringing",
    "oblique": "Oblique planes",
    "competing": "Nearby surface",
    "near": "Narrow gap",
    "far": "Wide gap",
    "tilt": "Tilted solid",
    "blur": "Tilted · blur",
    "rim": "Five lobes · band",
    "fuzzy": "Five lobes · blur",
    "crest": "Rounded crest",
    "shadow": "Crest · extra layer",
}
PROFILES = {
    "clean": "Clean · 10× noise",
    "invert": "Inverted and rescaled",
    "blur": "Blurred edge",
    **{f"snr{n}": f"Contrast · {n}× noise" for n in (5, 3, 2)},
    **{f"rival{d:+}": f"Rival at {d:+} mm" for d in (-3, -2, -1, -0.6, 0.6, 1, 2, 3)},
    "ramp": "Ramp only",
}


def _stress(method):
    """Check the secondary table independently of the versioned mesh trial."""
    table = json.loads((FOLDER / "stress.json").read_bytes())
    n = table["count"]
    if table["method"] != method or type(n) is not int or n <= 0:
        raise ValueError("Incompatible stress test")
    if set(table["seeds"]) != set(map(str, SEEDS)):
        raise ValueError("Incomplete stress seeds")
    for cases in table["seeds"].values():
        if set(cases) != set(PROFILES):
            raise ValueError("Incomplete stress cases")
        for case, result in cases.items():
            paired = result["paired"]
            for reader in ("12", "13"):
                row = result[reader]
                accepted, pooled, wrong = row["accepted"], row["pooled"], row["wrong"]
                if not (
                    all(type(x) is int for x in (paired, accepted, pooled))
                    and 0 <= paired <= accepted <= pooled <= n
                ):
                    raise ValueError("Invalid stress counts")
                if case == "ramp":
                    if wrong is not None:
                        raise ValueError("Ramp has no target")
                elif type(wrong) is not int or not 0 <= wrong <= accepted:
                    raise ValueError("Invalid stress misses")
                for key, size in (("mae", accepted), ("paired_mae", paired)):
                    value = row[key]
                    if case == "ramp" or not size:
                        if value is not None:
                            raise ValueError("Unexpected stress error")
                    elif not (type(value) in (int, float) and 0 <= value < math.inf):
                        raise ValueError("Invalid stress error")
    return table


def payload():
    method = trial.verify(FOLDER)
    arms = dict(zip(trial.arms(method), ("12", "Repeat 12", "Ablation", "13"), strict=True))
    proof = json.loads((FOLDER / "validation.json").read_bytes())
    index = trial.checked(trial.read(FOLDER / "validation.csv"), method)
    if set(LABELS) != set(trial.SIGNAL):
        raise ValueError("Missing condition label")
    results = {}
    for key in trial.KEYS:
        arrays = [trial.matrix(index, m, key, tuple(LABELS)) for m in arms]
        reference = "repeat" if key == "harm" else "twelve"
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
        "rule": asdict(companion.RULES[method]),
        "cap": companion.CAP,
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
    template = (HERE / "companion_report.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    body = json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*TRIAL*/", body)


if __name__ == "__main__":
    (FOLDER / "estadisticas.html").write_text(render())
