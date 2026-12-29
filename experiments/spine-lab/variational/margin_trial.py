"""Rebuild the sealed model family on invented stacks using exactly the selected rule."""

from benchmark_shell import acquisitions, shape
from mixed_noise import adaptive
from patch_risk import Patch
from patch_trial import rebuild, scenes
from reverse_check import boundary

from trasluz.mesh import TriangleMesh


def baseline(origin, pairs):
    refs, raw, admitted, use, protected = rebuild(origin, pairs)
    state = Patch(refs, raw, admitted, use, protected)
    edit = state.edit("limited")
    before = TriangleMesh(refs[-1].points + edit.step, origin.triangles)
    views = [adaptive(v) for v in acquisitions(pairs)]
    return (*refs, before), views, protected, raw, admitted


def inputs(seed, held=False):
    yield from scenes(seed, held=True)
    if held:
        import band_cases

        origin = shape(*band_cases.label_map(seed))
        truth = boundary(lambda x: band_cases.distance(seed, x))
        for key, pairs in band_cases.scenarios(seed).items():
            yield band_cases, key, truth, origin, pairs
