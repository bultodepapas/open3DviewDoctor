"""Known continuous scenes observed as zero-filled thick-slice stacks.

The simulator differs from the solver on purpose. It integrates the slice with
a smooth trapezoid profile and 16 samples, truncates in-plane k-space, pads the
spectrum with zeros, shades each stack, moves it rigidly and adds Rician noise.
"""

from dataclasses import dataclass

import numpy as np
from ortho_core import Stack, rigid


@dataclass(frozen=True)
class Scene:
    centres: np.ndarray
    axes: np.ndarray
    radii: np.ndarray
    levels: np.ndarray
    edge: np.ndarray
    texture: np.ndarray

    def __call__(self, points):
        """Intensity at world points of shape (..., 3)."""
        p = np.asarray(points, dtype=float)
        out = np.full(p.shape[:-1], 0.08)
        for c, a, r, level, e in zip(
            self.centres, self.axes, self.radii, self.levels, self.edge, strict=True
        ):
            q = (p - c) @ a.T / r
            rho = np.sqrt((q * q).sum(axis=-1))
            inside = 0.5 * (1 - np.tanh((rho - 1) * r.min() / e))
            out = out + (level - out) * inside
        for k, phase, amp in self.texture:
            out = out + amp * np.sin(p @ k + phase)
        return out


def scene(seed, extent=(48.0, 64.0, 40.0), bodies=9, sheets=0):
    """Blurred ellipsoids, thin plates and tubes of mixed contrast.

    `sheets` adds thin layers that run nearly along the first world axis, the
    slice direction of the sagittal reference. They draw fine lines that stay
    in almost the same place from one sagittal plane to the next, as fascia and
    cortical bone do.
    """
    rng = np.random.default_rng(seed)
    extent = np.asarray(extent)
    centres = (rng.random((bodies, 3)) - 0.5) * extent * 0.7
    radii = rng.uniform(3.0, 11.0, (bodies, 3))
    kind = rng.integers(0, 3, bodies)
    radii[kind == 1, rng.integers(0, 3)] = rng.uniform(0.9, 1.8)
    for i in np.flatnonzero(kind == 2):
        j = rng.integers(0, 3)
        radii[i] = rng.uniform(1.0, 2.2)
        radii[i, j] = rng.uniform(14.0, 30.0)
    axes = np.stack([np.linalg.qr(rng.standard_normal((3, 3)))[0] for _ in range(bodies)])
    levels = rng.uniform(0.15, 0.95, bodies)
    edge = rng.uniform(0.25, 0.7, bodies)
    for _ in range(sheets):
        angle = rng.uniform(0, np.pi)
        normal = np.array([rng.normal(0, 0.12), np.cos(angle), np.sin(angle)])
        normal /= np.linalg.norm(normal)
        first = np.cross(normal, [1.0, 0.0, 0.0])
        first /= np.linalg.norm(first)
        frame = np.stack([np.cross(first, normal), first, normal])
        centres = np.vstack([centres, (rng.random(3) - 0.5) * extent * 0.8])
        radii = np.vstack([radii, [40.0, rng.uniform(8.0, 25.0), rng.uniform(0.5, 0.9)]])
        axes = np.concatenate([axes, frame[None]])
        levels = np.append(levels, rng.choice([0.05, 0.9]))
        edge = np.append(edge, 0.25)
    texture = [
        (rng.standard_normal(3) * rng.uniform(0.15, 0.5), rng.uniform(0, 6.28), 0.012)
        for _ in range(4)
    ]
    return Scene(centres, axes, radii, levels, edge, texture)


def frame(orientation, tilt, extent, pitch, spacing, centre=(0.0, 0.0, 0.0), planes=None):
    """Affine and shape of a stack whose planes face one anatomical axis."""
    order = {"sagittal": (1, 2, 0), "coronal": (0, 2, 1), "axial": (0, 1, 2)}[orientation]
    r = rigid(np.concatenate([np.asarray(tilt, dtype=float), np.zeros(3)]), np.zeros(3))[:3, :3]
    basis = r @ np.eye(3)[:, order]
    size = np.asarray(extent)[list(order)]
    shape = (
        int(size[0] / pitch[0]) // 2 * 2,
        int(size[1] / pitch[1]) // 2 * 2,
        planes or int(size[2] / spacing),
    )
    step = np.array([pitch[0], pitch[1], spacing])
    a = np.eye(4)
    a[:3, :3] = basis * step
    a[:3, 3] = np.asarray(centre) - a[:3, :3] @ (0.5 * (np.array(shape) - 1))
    return a, shape


def acquire(
    truth,
    orientation,
    *,
    extent=(48.0, 64.0, 40.0),
    pitch=(0.8, 1.0),
    spacing=4.4,
    thickness=4.0,
    zero_fill=2,
    sigma=0.02,
    tilt=(0.0, 0.0, 0.0),
    pose=None,
    shade=0.0,
    gain=1.0,
    seed=0,
    name=None,
    planes=None,
    centre=(0.0, 0.0, 0.0),
):
    """Simulate one stack. `pose` is the unreported motion of the subject.

    Returns the stack in its nominal frame and the clean slab averages on the
    displayed, zero-filled matrix.
    """
    rng = np.random.default_rng(seed)
    affine, shape = frame(orientation, tilt, extent, pitch, spacing, centre, planes)
    fine = 2
    n0, n1 = shape[0] * fine, shape[1] * fine
    i = (np.arange(n0) + 0.5) / fine - 0.5
    j = (np.arange(n1) + 0.5) / fine - 0.5
    u = (np.arange(16) + 0.5) / 16 - 0.5
    # Trapezoid profile: flat over 80% of the nominal thickness, full width at
    # half maximum equal to it.
    half = 0.6 * thickness
    profile = np.clip((half - np.abs(u * 2 * half)) / (0.2 * thickness), 0, 1)
    profile /= profile.sum()
    true = affine if pose is None else np.linalg.inv(pose) @ affine
    clean = np.zeros(shape)
    for k in range(shape[2]):
        acc = np.zeros((n0, n1))
        for uu, w in zip(u * 2 * half / spacing, profile, strict=True):
            idx = np.stack(np.meshgrid(i, j, [k + uu], indexing="ij"), -1).reshape(-1, 3)
            acc += w * truth(idx @ true[:3, :3].T + true[:3, 3]).reshape(n0, n1)
        spectrum = np.fft.fftshift(np.fft.fft2(acc))
        c0, c1 = n0 // 2, n1 // 2
        kept = spectrum[
            c0 - shape[0] // 2 : c0 + shape[0] // 2, c1 - shape[1] // 2 : c1 + shape[1] // 2
        ]
        low = np.fft.ifft2(np.fft.ifftshift(kept)) / fine**2
        # Half-pixel shift from the fine grid origin to the coarse pixel centre.
        f0 = np.fft.fftfreq(shape[0])[:, None]
        f1 = np.fft.fftfreq(shape[1])[None, :]
        ramp = np.exp(2j * np.pi * (f0 + f1) * (0.5 - 0.5 / fine))
        clean[:, :, k] = np.real(np.fft.ifft2(np.fft.fft2(low) * ramp))
    grid = np.stack(np.meshgrid(*[np.linspace(-1, 1, s) for s in shape], indexing="ij"), -1)
    field = gain * np.exp(shade * (grid @ rng.standard_normal(3)))
    noisy = np.hypot(
        field * clean + sigma * rng.standard_normal(shape), sigma * rng.standard_normal(shape)
    )
    if zero_fill > 1:
        from scipy.signal import resample

        big = (shape[0] * zero_fill, shape[1] * zero_fill)
        shown, ideal = noisy, field * clean
        for axis in (0, 1):
            shown = resample(shown, big[axis], axis=axis)
            ideal = resample(ideal, big[axis], axis=axis)
        affine = affine.copy()
        affine[:3, 0] /= zero_fill
        affine[:3, 1] /= zero_fill
    else:
        shown, ideal = noisy, field * clean
    return Stack(name or orientation, shown.astype("f"), affine, thickness), ideal


def altered(truth, centre, radius, factor):
    """The same scene with one region brighter or darker, as inflow can make fluid."""

    def seen(points):
        d = np.asarray(points, dtype=float) - centre
        return truth(points) * (1 + (factor - 1) * np.exp(-0.5 * (d * d).sum(axis=-1) / radius**2))

    return seen


def session(
    seed, *, motion=0.6, shade=0.25, sigma=0.02, extent=(48.0, 64.0, 40.0), conflict=0.0, sheets=0
):
    """A sagittal reference, a coronal stack and two tilted axial blocks.

    With `conflict`, the other stacks see one region at a different brightness
    than the reference does. The returned scene is what the reference sees.
    """
    rng = np.random.default_rng(seed + 7919)
    truth = scene(seed, extent, sheets=sheets)
    reference_truth = truth
    if conflict:
        centre = (rng.random(3) - 0.5) * np.asarray(extent) * 0.4
        truth = altered(truth, centre, rng.uniform(5.0, 8.0), 1 + conflict)

    def moved():
        if not motion:
            return None
        return rigid(
            np.concatenate([rng.normal(0, 0.006, 3), rng.normal(0, motion, 3)]), np.zeros(3)
        )

    stacks = [
        acquire(reference_truth, "sagittal", extent=extent, sigma=sigma, seed=seed, name="sag")[0]
    ]
    stacks.append(
        acquire(
            truth,
            "coronal",
            extent=extent,
            sigma=sigma,
            seed=seed + 1,
            name="cor",
            tilt=(0.09, 0, 0.02),
            pose=moved(),
            shade=shade,
            gain=1.3,
        )[0]
    )
    for n, lift in enumerate((-14.0, 12.0)):
        stacks.append(
            acquire(
                truth,
                "axial",
                extent=extent,
                sigma=sigma,
                seed=seed + 2 + n,
                name=f"ax{n}",
                tilt=(0.12 * (-1) ** n, 0.05, 0),
                pose=moved(),
                shade=shade,
                gain=0.8,
                planes=5,
                centre=(0.0, 0.0, lift),
            )[0]
        )
    return reference_truth, stacks
