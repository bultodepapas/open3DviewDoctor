"""Write the offline paired analysis from checked synthetic trials only."""

import csv
import json

import compare_unanimous as trial
import compare_weak as weak
import numpy as np
from compare_gray import HERE
from paired_stats import summarize
from stress_unanimous import SEEDS as TEXTURE

LABELS = {
    "clean": "Señal limpia",
    "weak": "Contraste débil",
    "magnitude": "Ruido de magnitud",
    "faint": "Forma curva · señal débil",
    "coils": "Forma curva · cuatro canales",
    "decoy": "Borde exterior",
    "mirror": "Borde interior",
    "offset": "Desalineación",
    "ringing": "Oscilaciones",
    "oblique": "Cortes oblicuos",
    "competing": "Superficie cercana",
    "near": "Separación menor",
    "far": "Separación mayor",
}


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def payload():
    dest = HERE / "unanimous-results"
    if trial.verify(dest) != "unanimous" or weak.verify(HERE / "weak-results") != "stable":
        raise ValueError("Unverified choice")
    rows = read(dest / "validation.csv")
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    result = {}
    for metric in weak.METRICS:

        def pair(cases, base="mixed", metric=metric):
            a, b = (weak.matrix(index, m, cases, metric, trial.SEEDS) for m in (base, "unanimous"))
            return {
                **summarize(a, b),
                "old": a.mean(axis=1).tolist(),
                "new": b.mean(axis=1).tolist(),
            }

        result[metric] = {
            "all": pair(trial.SIGNAL),
            "covered": pair(trial.SIGNAL, "covered"),
            "primary": pair(weak.PRIMARY),
            "replica": pair(weak.REPLICA),
            **{k: pair((k,)) for k in LABELS},
        }
    texture = read(dest / "texture.csv")
    if tuple(int(r["seed"]) for r in texture) != TEXTURE or any(
        int(r["new_move"]) for r in texture
    ):
        raise ValueError("Check texture trial")
    rejected = read(dest / "rejected.csv")
    misses = [
        int(r["seed"])
        for r in rejected
        if r["method"] == "unanimous" and r["case"] in trial.NULL and float(r["peak"]) > 0
    ]
    if misses != list(TEXTURE[:2]):
        raise ValueError("Missing failed controls")
    return {
        "data": result,
        "labels": LABELS,
        "seeds": trial.SEEDS,
        "controlCount": len(trial.NULL) * len(trial.SEEDS),
        "oldTexture": sum(int(r["old_move"]) for r in texture),
        "harm": float(np.mean(weak.matrix(index, "unanimous", trial.SIGNAL, "harm", trial.SEEDS))),
    }


def render():
    template = (HERE / "statistics.html.in").read_text()
    if template.count("/*TRIAL*/") != 1:
        raise ValueError("Bad template")
    return template.replace(
        "/*TRIAL*/",
        json.dumps(payload(), allow_nan=False, separators=(",", ":")).replace("<", r"\u003c"),
    )


if __name__ == "__main__":
    (HERE / "unanimous-results" / "estadisticas.html").write_text(render())
