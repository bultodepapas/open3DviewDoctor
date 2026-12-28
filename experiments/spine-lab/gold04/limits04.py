"""Mark display limits in native coordinates, without changing topology."""

import numpy as np


class Limits:
    def __init__(self, cards, models):
        source = [c for c in cards if c["series"] == "source"]
        first = source[0]
        self.inv = np.linalg.inv(first["matrix"])
        self.last = len(source) - 1
        self.bottom = first["size"][1] - 1
        self.ends = {
            k: self.project(models[k][0])[:, 1].max() for k in ("spinal_canal", "spinal_cord")
        }

    def project(self, p):
        return p @ self.inv[:3, :3].T + self.inv[:3, 3]

    def mask(self, key, p):
        if key not in ("sacrum", "vertebrae_T12", *self.ends) and not key.startswith(
            ("iliopsoas", "autochthon")
        ):
            return np.zeros(len(p), bool)
        _x, y, z = self.project(p).T
        limit = (y < 5) | (y > self.bottom - 5) | (z < 0.02) | (z > self.last - 0.02)
        if key in self.ends:
            limit |= y > self.ends[key] - 7
        return limit


def segments(verts, flags):
    """Partition a circular polyline at boundaries, retaining every edge once."""
    states = flags & np.roll(flags, -1)
    cuts = np.flatnonzero(states != np.roll(states, 1))
    if not len(cuts):
        yield bool(states[0]), verts, True
        return
    for i, j in zip(cuts, np.r_[cuts[1:], cuts[0] + len(verts)], strict=True):
        yield bool(states[i]), verts[np.arange(i, j + 1) % len(verts)], False
