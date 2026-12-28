"""Repeat paired contrast after in-plane offsets without refitting guides or registration."""

import sys
from pathlib import Path

import numpy as np
from bundles import paired
from field import document, put, sealed
from routes import RING, Review


def move(review, k, record, delta):
    # Project the same physical displacement into the respective planes.
    M = review.first[k]
    B = M[:3, :2]
    offset = B @ np.linalg.lstsq(B, delta, rcond=None)[0]
    hits = review.audit(k, np.asarray(record["path"]) + offset)
    return {(h["card"], h["index"]): h for h in hits}


def test_offsets(review, record, audit):
    trials = []
    for radius in (0.0, 0.75, 1.5, 3.0):
        for direction in RING[:1] if radius == 0 else RING[::2]:
            delta = np.r_[0.0, direction * radius]
            observations = []
            for k in ("t1", "source"):
                points = move(review, k, record, delta)
                for h in audit["hits"]:
                    if h["series"] == k:
                        key = (h["card"], h["index"])
                        if key not in points:
                            raise ValueError("Shift moved a control off the acquired plane")
                        observations.append(points[key])
            found = paired({"hits": observations})
            if radius == 0 and found != audit["pairs"]:
                raise ValueError("Control did not reproduce the centre")
            trials.append(
                {
                    "radius": radius,
                    "delta": delta.tolist(),
                    "retained": [v for v in audit["pairs"] if v in found],
                    "extra": [v for v in found if v not in audit["pairs"]],
                }
            )
    return trials


def run(old, out, volumes):
    audit = document(out / "audit.json")
    if document(out / "basis.json")["files"]["release.json"] != sealed(
        old / "release.json"
    ) or audit["guides"] != sealed(out / "guides.json"):
        raise ValueError("Unmatched input")
    review = Review(old, volumes)
    paths = document(out / "guides.json")["records"]
    records = {
        key: test_offsets(review, paths[key], r)
        for key, r in audit["records"].items()
        if r["level"] < 6
    }
    put(out / "shifts.json", {"audit": sealed(out / "audit.json"), "records": records})
    for n in [0, 0.75, 1.5, 3.0]:
        tests = [x for rows in records.values() for x in rows if x["radius"] == n]
        print(n, sum(len(t["retained"]) for t in tests), sum(len(t["extra"]) for t in tests))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
