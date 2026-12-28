"""Compare limited profile updates at the cap, rim and cross-pass consensus regions."""

import os
import sys
from pathlib import Path

import numpy as np
from paired02 import select
from propose import barriers, bounded, frame, local_views
from recheck import protect, split_score
from reference import DISCS, load_views, put, save, sealed, surfaces
from rescan import SERIES, previous

# isort: split
from disc13 import arc_support, ramp, smooth


def alternatives(prior, key, views, a, b):
    m = prior[key]
    graph, n, z = frame(m)
    p = m.points
    steps = np.arange(-4, 5) * 0.15
    val = np.zeros((len(p), len(steps)))
    total = np.zeros(len(p))
    agree = np.zeros_like(val)
    for image, thick in local_views(views):
        signal, w = arc_support(image, thick, p, n, steps)
        val += signal * w[:, None]
        total += w
        agree += (signal > signal[:, 4:5] + 0.02) & (w[:, None] > 0.12)
    gain = smooth(graph, val, 8) / (0.10 + smooth(graph, total, 8)[:, None])
    benefit = gain - gain[:, 4:5] - 0.04 * np.abs(steps)
    best = benefit.argmax(1)
    idx = np.arange(len(p))
    conf = ramp(smooth(graph, agree, 8)[idx, best], 0.65, 1.55) * ramp(
        benefit[idx, best], 0.003, 0.06
    )
    delta = smooth(graph, steps[best] * conf, 8)
    cap = ramp(abs(n @ z), 0.35, 0.80)
    limit = 0.44 * np.minimum(5, np.min(list(barriers(prior, key).values()), axis=0)) + 0.06
    x = ((a.points - p) * n).sum(1)
    y = ((b.points - p) * n).sum(1)
    together = smooth(graph, np.where(x * y > 0, np.sign(x) * np.minimum(abs(x), abs(y)), 0), 6)
    options = {"prior": m}
    for name, change in {
        "rim": delta * (1 - cap),
        "caps": np.clip(delta, -0.20, 0.40) * cap,
        "agree": together,
    }.items():
        trial = bounded(m, change[:, None] * n, limit)
        options[name] = protect(trial, m)[0]
    return options


def compare(first, out, volumes):
    prior = previous(out)
    views = load_views(out, volumes, SERIES)
    for k in DISCS:
        a = surfaces(first / (k + ".npz"))[k]
        b = surfaces(out / (k + ".npz"))[k]
        models = alternatives(prior, k, views, a, b)
        scores = [split_score(models, views, x) for x in (False, True)]
        chosen = select(*scores)
        print(
            k,
            chosen,
            {n: [round(v["mean"][n] - v["mean"]["prior"], 2) for v in scores] for n in models},
            flush=True,
        )
        path = out / ("margin-" + k)
        put(
            path.with_suffix(".json"),
            {
                "first": scores[0],
                "second": scores[1],
                "selection": chosen,
                "a": sealed(first / (k + ".npz")),
                "b": sealed(out / (k + ".npz")),
                "selected": save(path.with_suffix(".npz"), {k: models[chosen]}),
            },
        )


if __name__ == "__main__":
    os.umask(0o077)
    compare(*map(Path, sys.argv[1:]))
