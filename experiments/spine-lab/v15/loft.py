"""A fixed constructive surface vocabulary for visual stand-ins. No generated code."""

import itertools

import numpy as np
from PIL import Image, ImageDraw
from scipy.interpolate import PchipInterpolator

from trasluz.mesh import TriangleMesh, mesh_stats, signed_volume_mm3
from trasluz.simulate.section import Plane, contours

N = 64
RINGS = 14
ANGLES = np.arange(N) * 2 * np.pi / N
R = np.repeat(np.arange(1, RINGS + 1) / RINGS, N)
U = np.tile(np.cos(ANGLES), RINGS)
T = np.tile(np.sin(ANGLES), RINGS)


def surfaces(row):
    if len(row) != 12:
        raise ValueError("Expected 12 entries")
    a, b, top, bottom, z, w, p, skew, roll, bow, rim, sweep = row
    if len(top) != 5 or len(bottom) != 5:
        raise ValueError("Five controls per face")
    numbers = [a, b, *top, *bottom, z, w, p, skew, roll, bow, rim, sweep]
    if (
        any(type(x) not in (float, int) or abs(x) > 1000 for x in numbers)
        or not np.isfinite(numbers).all()
    ):
        raise ValueError("Invalid controls")
    if not (
        0 <= a < b <= 260
        and b - a > 4
        and abs(z) <= 2
        and 1.5 <= w <= 7
        and 1.6 <= p <= 4
        and max(map(abs, [skew, roll, bow, sweep])) <= 12
        and 0 <= rim <= 0.65
        and min(top) >= 0
        and max(bottom) <= 580
    ):
        raise ValueError("Controls outside vocabulary")
    scale = R / (abs(U) ** p + abs(T) ** p) ** (1 / p)
    u, t = np.r_[0, scale * U], np.r_[0, scale * T]
    x = (a + b) / 2 + (b - a) / 2 * u + skew * t + sweep * t * t
    y = PchipInterpolator(np.linspace(-1, 1, 5), [top, bottom], axis=1)(u)
    mid = y.mean(0) + roll * t + bow * t * t
    half = (y[1] - y[0]) * 0.5 * (1 - rim * np.r_[0, R] ** 8)
    if np.any(half <= 0):
        raise ValueError("Inverted end face")
    return [np.column_stack((x, mid + sign * half, z + t * w)) for sign in (-1, 1)]


def strip(i, j):
    k = np.arange(N)
    n = (k + 1) % N
    return np.vstack(
        (np.column_stack((i + k, j + k, j + n)), np.column_stack((i + k, j + n, i + n)))
    )


def join(upper, lower, waist=None):
    k = np.arange(N)
    cap = [np.column_stack((np.zeros(N, dtype=int), k + 1, (k + 1) % N + 1))]
    for i in range(1, len(upper) - N, N):
        cap.append(strip(i, i + N))
    a, b = upper[-N:], lower[-N:]
    if waist is None:
        levels = 4
        shape = np.zeros((N, 3))
    else:
        if len(waist) != 2 or not all(type(f) in (float, int) and -5 <= f <= 9 for f in waist):
            raise ValueError("Invalid waist")
        levels = 12
        shape = np.zeros((N, 3))
        shape[:, 0] = np.where(np.cos(ANGLES) < 0, -waist[0], -waist[1]) * np.cos(ANGLES)
        if (b[:, 1] - a[:, 1]).min() <= 0:
            raise ValueError("Body between bands has no room")
    walls = [(1 - t) * a + t * b + np.sin(np.pi * t) * shape for t in np.arange(1, levels) / levels]
    pts = np.vstack([upper, lower, *walls])
    starts = [len(upper) - N, *range(2 * len(upper), len(pts), N), 2 * len(upper) - N]
    tris = np.vstack(
        [
            *cap,
            np.vstack(cap)[:, ::-1] + len(upper),
            *[strip(i, j) for i, j in itertools.pairwise(starts)],
        ]
    )
    return outward(pts, tris)


def outward(points, triangles):
    m = TriangleMesh(points, triangles)
    if signed_volume_mm3(m) < 0:
        m = TriangleMesh(points, triangles[:, ::-1])
    stats = mesh_stats(m)
    if (
        not stats.watertight
        or stats.signed_volume_mm3 <= 0
        or np.min(np.linalg.norm(m.area_vectors(), axis=1)) < 1e-10
    ):
        raise ValueError("Open or degenerate surface")
    return m


def stack(design):
    rows, waists = design["bands"], design["waists"]
    if not 2 <= len(rows) <= 9 or len(waists) != len(rows) - 1:
        raise ValueError("Expected 2-9 bands and one waist per intervening body")
    result = {}
    last = None
    for i, row in enumerate(rows):
        a, b = surfaces(row)
        if last is not None:
            result[f"body_{i}"] = join(last, a, waists[i - 1])
        result[f"disc_{i + 1}"] = join(a, b)
        last = b
    return result


def transform(mesh, matrix):
    affine = np.asarray(matrix)
    return outward(mesh.points @ affine[:3, :3].T + affine[:3, 3], mesh.triangles)


def preview(design):
    meshes = stack(design)
    plane = Plane(np.zeros((1, 1)), np.eye(4), 1)

    def lines(s):
        return [
            line
            for k, m in meshes.items()
            if k.startswith("disc")
            for line in contours(m, plane, s)
        ]

    im = Image.new("RGB", (900, 920), "#101d28")
    pen = ImageDraw.Draw(im, "RGBA")
    for i, angle in enumerate([0.78, -0.94]):
        for k, m in meshes.items():
            x, y, z = m.points.T
            v = (x - 130) * np.cos(angle) + z * 12 * np.sin(angle)
            h = (x - 130) * np.sin(angle) - z * 12 * np.cos(angle)
            xy = np.column_stack([225 + i * 450 + 1.7 * v, 50 + 1.4 * y + 0.25 * h])
            col = (255, 176, 76, 170) if k.startswith("disc") else (119, 203, 222, 130)
            n = 1 + RINGS * N
            for ring in [n - N, 2 * n - N, *range(2 * n, len(x), N * 2)]:
                pen.line([tuple(p) for p in xy[ring : ring + N]] + [tuple(xy[ring])], col, width=1)
            for j in range(0, N, 4):
                pen.line(
                    [tuple(xy[i + j]) for i in [n - N, *range(2 * n, len(x), N), 2 * n - N]], col
                )
    return lines, im
