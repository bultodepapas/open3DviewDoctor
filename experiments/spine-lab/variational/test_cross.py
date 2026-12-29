"""No context-only motion, no self-voting, no geometry changes outside local constraints."""

import base64

import cross
import cross_hidden
import cross_phantom
import cross_read
import margins
import numpy as np
import pytest
import twin
from publish_shell import check_margin
from test_twin import inputs

from trasluz.mesh import TriangleMesh


def prepared():
    args = inputs()
    prior = twin.edit(*args)
    samples = np.zeros((len(prior.allowed), len(prior.votes), 3, 5))
    for slot, x in enumerate((-3, 0, 3)):
        samples[prior.allowed, 0, slot] = [x, 0, 0.18, 0.07, 1.0]
        samples[prior.allowed, 1, slot] = [0, x, 0.16, 0.07, -1.0]
    axes = np.eye(3)[np.arange(len(prior.votes)) % 3]
    return args, prior, samples, axes


def test_chart_has_unit_tangent_axes_and_omits_erased_slice():
    _, views, p, n, _ = next(cross_phantom.scenes(187, 12))
    u, v = cross_read.chart(n)
    basis = np.stack((n, u, v), axis=1)
    np.testing.assert_allclose(
        basis @ basis.transpose(0, 2, 1), np.broadcast_to(np.eye(3), basis.shape)
    )
    observed = cross_read.observe(views, p, n, np.zeros(len(n)), hide_primary=True)
    assert not observed[:, 0, 1].any()
    assert (observed[:, 0, ::2, 3] > 0).sum() > 12
    estimates = list(cross_hidden.estimates(views, p, n))
    views[0].image.data[:, :, 3] = 1.0e9
    for old, new in zip(estimates, cross_hidden.estimates(views, p, n), strict=True):
        np.testing.assert_array_equal(old[1], new[1])


def test_prior_controls_sign_support_and_context():
    args, prior, samples, axes = prepared()
    refs = args[0]
    ctx = cross.context(prior, samples, axes)
    assert (ctx[prior.allowed, 2:] == 1).all()
    samples[prior.allowed, 0, 1, 2] = 0.90
    np.testing.assert_allclose(ctx, cross.context(prior, samples, axes))
    decision = cross.edit(refs, prior, ctx, "relay")
    assert decision.allowed.any() and not decision.allowed[~prior.allowed].any()
    margins.verify(refs, prior, decision.step)
    margins.verify(refs, decision, decision.step)
    dissent = ctx.copy()
    dissent[:, 0] *= -1
    reduced = cross.edit(refs, prior, dissent, "relay")
    assert np.all(reduced.upper <= decision.upper)
    assert reduced.upper.sum() < decision.upper.sum()
    samples[~prior.allowed, 0, 0, 0] = 1
    with pytest.raises(ValueError, match="contextual"):
        cross.context(prior, samples, axes)


def test_display_uses_reconstructed_chart_and_rejects_tampered_context():
    args, prior, samples, axes = prepared()
    refs, raw, dual, extra, test, _, fixed = args
    info = cross.context(prior, samples, axes)
    edit = cross.edit(refs, prior, info, "relay")
    before = refs[-1]
    after = TriangleMesh(before.points + edit.step, before.triangles)
    fields = {
        "a__origin": refs[0].points,
        "a__profiles": raw,
        "a__dual": dual,
        "a__extra": extra,
        "a__test": test,
        "a__protected": fixed,
        "a__shell": edit.step,
        "a__votes": np.stack([(v.shift, v.weight) for v in edit.votes]),
        "a__chart": samples,
        "a__axes": axes,
        "a__context": info,
        **{
            "a__" + name: getattr(edit, name)
            for name in ("lower", "upper", "allowed", "support", "adjacent")
        },
    }
    granted, layer = check_margin(before, after, fields, "a", "relay", [], cross_mode=True)
    np.testing.assert_array_equal(granted, edit.allowed)
    assert (np.frombuffer(base64.b64decode(layer), dtype="u1")[prior.allowed] == 3).all()
    fields["a__context"][40, 0] += 0.1
    with pytest.raises(ValueError, match="prediction"):
        check_margin(before, after, fields, "a", "relay", [], cross_mode=True)
