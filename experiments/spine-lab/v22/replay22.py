"""Audit decisions in isolation. Call every disc specialist against a fresh V21T base."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare22 import ARMS, METHODS, provenance
from protocol22 import DISCS, start
from stress22 import CONDITIONS, SEEDS, trial

# isort: split
from protocol21 import HIDDEN

from trasluz.core.hashing import sha256_bytes


def replay(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    if (
        meta["sources"] != provenance()["sources"]
        or meta["recipe_ids"] != provenance()["recipe_ids"]
    ):
        raise ValueError("Changed recipes or comparison sources")
    rows = json.loads((folder / "results.json").read_text())
    expected = {(s, c, a) for s in SEEDS for c in CONDITIONS for a in ARMS}
    indexed = {(r["seed"], r["scenario"], r["arm"]): r for r in rows}
    if indexed.keys() != expected or len(rows) != len(expected):
        raise ValueError("Missing or repeated comparison")
    checks = 0
    for seed in SEEDS:
        for scenario in CONDITIONS:
            obs, truth = trial(seed, scenario)
            base = start(obs)
            for arm in ARMS:
                row = indexed[seed, scenario, arm]
                steps = row["steps"]
                supported = [k for k in DISCS if k in obs.keys]
                if [entry["key"] for entry in steps] != ([] if arm == "t" else supported):
                    raise ValueError("Wrong review order or unsupported part")
                arr = base.copy()
                for entry in steps:
                    key = entry["key"]
                    # Do not expose previous decisions. Reconstruct their cumulative
                    # digest only after obtaining the current independent decision.
                    mask, notes = METHODS[arm](obs, key, base)
                    arr[arr == key] = 0
                    arr[mask] = key
                    if sha256_bytes(arr.tobytes()) != entry["sha256"] or notes != entry["decision"]:
                        raise ValueError(f"Order-sensitive review: {seed} {scenario} {arm} {key}")
                    checks += 1
                if sha256_bytes(arr.tobytes()) != row["sha256"]:
                    raise ValueError("Assembly hash mismatch")
                if np.any(arr[obs.fixed] != obs.known[obs.fixed]):
                    raise ValueError("Fixed section changed")
                if np.count_nonzero((arr != truth) & HIDDEN) != row["hidden"]:
                    raise ValueError("Hidden label score changed")
                for d in row["discs"]:
                    key = d["key"]
                    errors = ((arr == key) ^ (truth == key)) & HIDDEN
                    prev = ((base == key) ^ (truth == key)) & HIDDEN
                    if np.count_nonzero(errors) != row["part_xor"][key - 1]:
                        raise ValueError("Independent disc score changed")
                    if (
                        np.count_nonzero(prev & ~errors) != d["fixed"]
                        or np.count_nonzero(errors & ~prev) != d["introduced"]
                    ):
                        raise ValueError("Revision count changed")
        print("Replayed", seed, flush=True)
    return {"assemblies": len(rows), "independent_reviews": checks, "matching": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    result = parser.parse_args().folder
    audit = replay(result)
    print(audit)
    (result / "replay.json").write_text(json.dumps(audit, indent=2) + "\n")
