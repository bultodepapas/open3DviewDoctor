"""Alternative grayscale fits on a common lattice. One vote per acquisition."""

import bayes_gray
import elastic
import numpy as np
import robust_shell
import scale_gray

from trasluz.mesh import TriangleMesh

METHODS = ("prior", "plain", "A", "B", "C", "AC", "BC", "ABC")
MATCHERS = {"plain": elastic.match, "A": bayes_gray.match, "B": scale_gray.match}


def combine(votes):
    """A method majority can support one acquired view, never create a second one."""
    w = np.stack([v.weight for v in votes])
    x = np.stack([v.shift for v in votes])
    # Reject ambiguous arbitration when all three have support but disagree.
    width = np.where(w > 0, x, -np.inf).max(0) - np.where(w > 0, x, np.inf).min(0)
    accept = ((w > 0).sum(0) >= 2) & (width <= 0.45 + 1e-9)
    shift = np.sum(w * x, axis=0) / np.maximum(w.sum(0), 1e-12)
    return elastic.Evidence(np.where(accept, shift, 0), np.where(accept, np.median(w, axis=0), 0))


class Trial:
    """Cache only measurements made at the identical initial positions and normals."""

    def __init__(self, origin, views, locked):
        self.origin, self.views, self.locked = origin, views, locked
        self.edges, self.normal = elastic.frame(origin)
        self.cache = {}

    def votes(self, code):
        if code not in self.cache:
            if code == "ABC":
                layers = [self.votes(k) for k in MATCHERS]
                self.cache[code] = [combine(v) for v in zip(*layers, strict=True)]
            else:
                self.cache[code] = elastic.observations(
                    self.origin, self.normal, self.views, self.locked, MATCHERS[code]
                )
        return self.cache[code]

    def target(self, method):
        if method not in METHODS:
            raise ValueError("Unknown experimental arm")
        code = method if method == "ABC" else method.removesuffix("C")
        votes = self.votes(code if code in MATCHERS or code == "ABC" else "plain")
        solver = robust_shell.solve if method.endswith("C") else elastic.solve
        motion, eligible = elastic.displacement(self.edges, self.normal, self.locked, votes, solver)
        if method == "prior":
            motion = elastic.trim(self.origin, motion, eligible, strength=0.5)
        return motion, eligible, votes

    def previous(self):
        delta = elastic.preserve_faces(self.origin, self.target("prior")[0])
        return TriangleMesh(self.origin.points + delta, self.origin.triangles)

    def proposal(self, method, previous):
        # Fit an absolute offset from the original label mesh. Only supported
        # vertices may change on the previous copy. The two budgets never add.
        if not np.array_equal(previous.triangles, self.origin.triangles):
            raise ValueError("Different face indexing")
        target, eligible, votes = self.target(method)
        step = self.origin.points + target - previous.points
        step[~eligible] = 0
        step /= np.maximum(1, np.linalg.norm(step, axis=1, keepdims=True) / (elastic.BOUND - 0.001))
        delta = elastic.preserve_faces(previous, step)
        return delta, eligible, votes
