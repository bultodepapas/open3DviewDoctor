"""Post-hoc signal registration stress. Replay votes, without generating new surfaces."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
from compare19 import ARMS, PLANES, challenge, predict
from interface19 import calibration, vote
from scipy.ndimage import shift


def replay(rows):
    groups = {(r["seed"], r["scenario"], r["arm"]): r for r in rows}
    counts = Counter()
    totals = Counter()
    for seed in sorted({r["seed"] for r in rows}):
        for scenario in ("patch", "real"):
            if any(groups[seed, scenario, arm]["failed"] for arm in ARMS):
                continue
            case, signal, _ = challenge(seed, scenario)
            bands = groups[seed, scenario, "o"]["decision"]["bands"]
            if not bands:
                continue
            prior = predict(case, signal)["ij"][0]
            for offset in (0, -1, 1, -2, 2):
                moved = shift(signal, (0, 0, offset), order=0, mode="constant", cval=np.nan)
                for x, y, lo, hi, original in bands:
                    col = (y - PLANES.start) // PLANES.step
                    levels = calibration(prior, case.cross, moved, col, y)
                    value = vote(
                        levels,
                        int(prior[x, y, lo]),
                        int(case.cross[x, col, lo]),
                        moved[x, col, lo:hi],
                    )
                    if offset == 0 and value != original:
                        raise ValueError("Replay failed to reproduce the original vote")
                    counts[scenario, offset, value] += 1
                    totals[scenario, offset] += 1
    return [
        (s, d, totals[s, d], *(counts[s, d, v] for v in ("primary", "secondary", "unresolved")))
        for s, d in totals
    ]


def sensitivity(folder):
    rows = json.loads((folder / "results.json").read_text())
    with (folder / "sensitivity.csv").open("x", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["scenario", "offset_z", "flagged", "primary", "secondary", "unresolved"])
        writer.writerows(replay(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    sensitivity(parser.parse_args().folder)
