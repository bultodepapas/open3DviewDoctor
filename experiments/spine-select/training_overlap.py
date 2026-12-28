"""Do images with the sizes and spacings of SPIDER occur among the training images of ``vertebrae_mr``?

    python training_overlap.py <dataset_fingerprint.json of the model> <SPIDER images.zip>

TotalSegmentator does not name the training images of that task. The fingerprint that comes with the
weights holds the number of voxels and the spacing of each one. An image is taken for the same when its
three pairs of (voxels, spacing) are: voxels within ``ROOM`` (borders of zeros are cropped away before
the fingerprint is made) and spacings within 0.002 mm. By chance some fit; how many is counted with the
in-plane spacing changed by 3 %. About half of the training images are stored on a 1.5 mm grid; there only
the size can be compared, to one voxel. Reads headers only, and none of the reserve patients.
"""

import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

RESERVE = {52, 55, 57, 65, 69, 78, 81, 98}


def spider(path):
    """Per series: patient, kind, (3, 2) voxels and spacing, thinnest axis of voxels first."""
    archive = zipfile.ZipFile(path)
    for name in archive.namelist():
        found = re.search(r"/(\d+)_(t1|t2|t2_SPACE)\.mha$", name)
        if not found or int(found[1]) in RESERVE or "MACOSX" in name:
            continue
        text = archive.open(name).read(2000).split(b"ElementDataFile")[0].decode("latin1")
        head = dict(line.split(" = ", 1) for line in text.splitlines() if " = " in line)
        size = np.array(head["DimSize"].split(), int)
        spacing = np.array(head["ElementSpacing"].split(), float)
        yield int(found[1]), found[2], np.column_stack([size, spacing])


def fits(series, sizes, spacings, room):
    """Some training image has the same voxels and spacings, in whatever order of the axes."""
    for order in ([0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]):
        a = series[order]
        same = (np.abs(spacings - a[:, 1]) <= 0.002).all(1)
        same &= (sizes <= a[:, 0]).all(1) & (sizes >= a[:, 0] * (1 - room)).all(1)
        if same.any():
            return True
    return False


def main():
    known = json.loads(Path(sys.argv[1]).read_text())
    sizes, spacings = np.array(known["shapes_after_crop"]), np.array(known["spacings"])
    print(len(sizes), "training images")
    ours = list(spider(sys.argv[2]))
    print(len(ours), "SPIDER series of", len({p for p, _, _ in ours}), "patients")
    for room in (0.0, 0.1):
        hit, chance = Counter(), Counter()
        for _, kind, s in ours:
            hit[kind] += fits(s, sizes, spacings, room)
            moved = s.copy()
            moved[moved[:, 1].argsort()[:2], 1] *= 1.03
            chance[kind] += fits(moved, sizes, spacings, room)
        for kind, n in Counter(k for _, k, _ in ours).items():
            print(f"voxels within {room:.0%}: {kind} {hit[kind]} of {n} fit; by chance {chance[kind]}")
    even = sizes[(np.abs(spacings - 1.5) < 0.01).all(1)]
    there = np.sort([s[:, 0] * s[:, 1] / 1.5 for _, _, s in ours], 1)
    print(len(even), "training images on a 1.5 mm grid")
    even = np.sort(even, 1)
    rng = np.random.default_rng(0)

    def same(a):
        return int((np.abs(a[:, None] - even[None]).max(2) <= 1.0).any(1).sum())

    moved = [same(np.sort(there + rng.integers(3, 9, there.shape) * [0, 1, 1], 1)) for _ in range(20)]
    print("same size there:", same(there), "of", len(there), "; by chance", np.mean(moved))


if __name__ == "__main__":
    main()
