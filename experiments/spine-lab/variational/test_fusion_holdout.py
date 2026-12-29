"""The withheld samples cannot influence the mask normalization or either solver."""

import fusion_holdout as audit
import numpy as np
import pytest
import weave_trial


def test_poison_every_removed_plane_and_check_all_predictions():
    ref, other, _, _ = weave_trial.scene(412, "bands")
    slab, hidden, lo, hi = audit.mask(ref.image, ref.thickness)
    source = ref.image.data.copy()
    source[:, :, hidden] = np.nan
    redacted, which, low, high = audit.mask(ref.image.with_data(source), ref.thickness)
    np.testing.assert_array_equal(which, hidden)
    assert (lo, hi) == (low, high)
    assert np.isnan(slab.image.data[:, :, hidden]).all()
    np.testing.assert_array_equal(redacted.image.data, slab.image.data)
    before = dict(audit.predict(slab, hidden, [other]))
    after = dict(audit.predict(redacted, hidden, [other]))
    for name in ("linear", "weave", "fusion"):
        np.testing.assert_array_equal(before[name], after[name])
        assert np.isfinite(before[name]).all()
    with pytest.raises(ValueError, match="Target still present"):
        list(audit.predict(ref, hidden, [other]))


def test_holdout_uses_errors_on_observed_planes_and_offline_report():
    ref, other, _, _ = weave_trial.scene(386, "bands")
    scores = audit.audit(ref.image, ref.thickness, [other])
    assert list(scores) == ["linear", "weave", "fusion"]
    assert np.isfinite(list(scores.values())).all()
    _, hidden, lo, hi = audit.mask(ref.image, ref.thickness)
    x = ref.image.data
    midpoint = (x[:, :, hidden - 1] + x[:, :, hidden + 1]) * 0.5
    assert scores["linear"][0] == pytest.approx(abs(x[:, :, hidden] - midpoint).mean() / (hi - lo))
    page = audit.render(scores)
    assert "default-src 'none'" in page and "<script" not in page
    assert page.count("<td>") == 9 and "Percentil 95" in page
