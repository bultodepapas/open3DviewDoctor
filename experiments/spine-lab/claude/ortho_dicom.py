"""Read single-frame MR series into stacks in the scanner's patient frame.

The patient frame has x to the left, y to the back and z to the head, in
millimetres. One series may hold several separately angled groups of planes.
Each group becomes its own stack. Only geometry, pixel values and the series
description are read. Nothing that names a person is kept.
"""

from collections import defaultdict
from pathlib import Path

import numpy as np
import ortho_core as oc


def contrast_of(description):
    text = description.lower()
    for word, label in (("stir", "STIR"), ("t1", "T1"), ("t2", "T2")):
        if word in text:
            return label
    return "other"


def facing(normal):
    """Name the patient axis closest to a plane normal."""
    return ("sag", "cor", "ax")[int(np.argmax(np.abs(normal)))]


def affine_of(orientation, pixel_spacing, positions):
    """Index-to-millimetre matrix for an array indexed (row, column, plane).

    `orientation` holds the direction of increasing column, then of increasing
    row. `pixel_spacing` is the distance between rows, then between columns.
    """
    along_columns, along_rows = np.asarray(orientation, float).reshape(2, 3)
    first, last = np.asarray(positions[0], float), np.asarray(positions[-1], float)
    a = np.eye(4)
    a[:3, 0] = along_rows * float(pixel_spacing[0])
    a[:3, 1] = along_columns * float(pixel_spacing[1])
    a[:3, 2] = (last - first) / max(len(positions) - 1, 1)
    a[:3, 3] = first
    return a


def split(items, tolerance=0.2):
    """Group (orientation, position, payload) into evenly spaced parallel runs."""
    by_angle = defaultdict(list)
    for orientation, position, payload in items:
        by_angle[tuple(np.round(orientation, 3))].append((orientation, position, payload))
    groups = []
    for members in by_angle.values():
        o = np.asarray(members[0][0], float)
        normal = np.cross(o[:3], o[3:])
        members.sort(key=lambda m: float(normal @ np.asarray(m[1], float)))
        depth = np.array([normal @ np.asarray(m[1], float) for m in members])
        if len(members) < 3:
            continue
        step = np.diff(depth)
        pitch = float(np.median(step))
        cuts = np.flatnonzero(np.abs(step - pitch) > tolerance * pitch) + 1
        for run in np.split(np.arange(len(members)), cuts):
            if len(run) >= 3:
                groups.append([members[i] for i in run])
    groups.sort(key=lambda g: float(np.asarray(g[0][1], float)[2]))
    return groups


def read_study(folder, minimum=3):
    """Every evenly spaced group of planes under `folder`, as named stacks.

    Names are the series number, the plane facing, the contrast and, when a
    series holds several groups, a letter counted from the feet upwards.
    """
    import pydicom

    series = defaultdict(list)
    for path in sorted(Path(folder).rglob("*")):
        if not path.is_file():
            continue
        try:
            d = pydicom.dcmread(path)
        except (pydicom.errors.InvalidDicomError, OSError):
            continue
        if "ImageOrientationPatient" not in d or "PixelData" not in d:
            continue
        series[(int(d.SeriesNumber), str(d.get("SeriesDescription", "")))].append(d)
    stacks = {}
    for (number, description), files in sorted(series.items()):
        items = [
            ([float(v) for v in d.ImageOrientationPatient], list(d.ImagePositionPatient), d)
            for d in files
        ]
        groups = split(items)
        for letter, group in zip("abcdefghijklmnopqrstuvwxyz", groups, strict=False):
            if len(group) < minimum:
                continue
            first = group[0][2]
            planes = [
                d.pixel_array.astype("f") * float(d.get("RescaleSlope", 1))
                + float(d.get("RescaleIntercept", 0))
                for _, _, d in group
            ]
            affine = affine_of(group[0][0], first.PixelSpacing, [g[1] for g in group])
            name = f"{number}-{facing(affine[:3, 2])}-{contrast_of(description).lower()}"
            if len(groups) > 1:
                name += f"-{letter}"
            stacks[name] = oc.Stack(
                name,
                np.stack(planes, axis=2),
                affine,
                float(first.SliceThickness),
                contrast_of(description),
            )
    return stacks
