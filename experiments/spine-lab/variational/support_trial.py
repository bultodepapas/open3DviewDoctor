"""Supply one additional measured outline per gap. Score only common hidden planes."""

import hashlib
import json
import platform
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np
import scipy
import support_shapes as shapes

SEEDS = range(24100, 24116)


def score(seed, group, case):
    truth = shapes.phantom(seed, group, case)
    planes = np.arange(len(truth))
    original = planes[:: shapes.STEP]
    # Offset alternates by seed, independent of the hidden shape.
    extra = original[:-1] + 2 + seed % 2
    indices = np.sort(np.r_[original, extra])
    hidden = ~np.isin(planes, indices)
    observations = truth[indices]
    sparse = shapes.interpolate(truth[original])
    dense = shapes.interpolate(observations, positions=indices)
    if not np.array_equal(dense.mask[indices], observations):
        raise ValueError("Changed observation")
    # Same additional information with no transport. Blend signed distances
    # in the original grid. This control assumes complete, single sections.
    fixed = np.zeros_like(truth)
    fields = [shapes._section(m)[2] for m in observations]
    for i, (a, b) in enumerate(pairwise(indices)):
        for j in range(a + 1, b):
            fixed[j] = shapes.inside(((b - j) * fields[i] + (j - a) * fields[i + 1]) / (b - a))

    def errors(mask):
        return int(np.count_nonzero((mask != truth)[hidden]))

    return Counter(
        sparse=errors(sparse.mask),
        fixed=errors(fixed),
        moving=errors(dense.mask),
        worse_than_fixed=int(errors(dense.mask) > errors(fixed)),
        worse_than_sparse=int(errors(dense.mask) > errors(sparse.mask)),
        skipped=len(dense.decisions) - dense.decisions.count("filled"),
    )


def benchmark():
    def totals(group, case):
        counts = Counter()
        for seed in SEEDS:
            counts.update(score(seed, group, case))
        return dict(counts)

    return {
        "scope": "Synthetic voxel errors on the same 18 hidden planes. Skipped gaps count as empty.",
        "ties": "Both distance blends include zero with 1e-10 pixel roundoff allowance.",
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(shapes.__file__))
        },
        "environment": [
            platform.machine(),
            platform.python_version(),
            np.__version__,
            scipy.__version__,
        ],
        "seeds": list(SEEDS),
        "cases": {
            case: {group: totals(group, case) for group in shapes.GROUPS}
            for case in ("oblique", "aligned", "alias")
        },
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), allow_nan=False, indent=2))
