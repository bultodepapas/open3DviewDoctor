"""Real runs in the lab container. Results stay there, under /srv/viewdoctor/out/segment/.

These tests print technical values only: structure names, volumes, check results, times.
"""

import os
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.gates import Outcome
from trasluz.core.volume import load_nifti, save_nifti
from trasluz.segment import Settings, segment
from trasluz.segment.totalseg import introspect
from trasluz.verify.anatomy import check_anatomy
from trasluz.verify.orientation import check_orientation

pytestmark = pytest.mark.lab

OUT = Path("/srv/viewdoctor/out/segment")


def test_environment():
    info = introspect(Settings.from_env(), "total_mr")
    assert info["versions"]["TotalSegmentator"] == "2.18.0"
    assert not info["versions"]["torch"].startswith("2.9.")  # known memory regression
    assert info["gpu"] is not None
    assert not info["licence_required"]


PUBLIC_CT = "idc-cmb-lca/MSB-02936/nifti/CT_CHEST_ABDOMEN_PELVIS_WITH_8.nii.gz"


@pytest.fixture
def public_ct():
    path = Path(os.environ["TRASLUZ_LAB_PUBLIC"]) / PUBLIC_CT
    if not path.exists():
        pytest.skip("the public CT is not on this machine")
    return path


def test_public_ct(public_ct):
    result = segment(public_ct, OUT / "test-public-ct", "total")
    image = load_nifti(public_ct)
    assert result.label_map.same_grid(image)
    gates = {g.check: g for g in check_orientation(result.label_map, result.table)}
    assert {g.outcome for g in gates.values()} == {Outcome.PASS}
    anatomy = check_anatomy(result.label_map, result.table, image, "CT")
    row = next(g for g in anatomy if g.check == "vertebra_sequence" and g.structure is None)
    assert row.outcome == Outcome.PASS


def test_a_mirrored_public_ct_is_stopped(public_ct, tmp_path):
    image = load_nifti(public_ct)
    axis = int(np.argmax(np.abs(image.direction[0])))
    path = tmp_path / "mirrored.nii.gz"
    save_nifti(image.with_data(np.flip(image.data, axis=axis).copy()), path)
    result = segment(path, OUT / "test-public-ct-mirrored", "total")
    gates = check_orientation(result.label_map, result.table)
    assert [g.check for g in gates if g.stops_pipeline] == ["heart_tip"]
