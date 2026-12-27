"""Real runs in the lab container. Results stay there, under /srv/viewdoctor/out/segment/.

These tests print technical values only: structure names, volumes, check results, times.
"""

import os
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.gates import Outcome
from trasluz.core.volume import load_nifti, save_nifti
from trasluz.ingest import ingest_study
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


PUBLIC_MR = "idc-mr-spine/lumbar-hitachi"


def test_a_public_lumbar_mri_has_single_vertebrae_and_discs(tmp_path):
    """Needs TRASLUZ_SPINE_BIN and TRASLUZ_SPINE_DATA. The truth here is the anatomy, not a map."""
    if "TRASLUZ_SPINE_BIN" not in os.environ:
        pytest.skip("the spine model is not set up in this shell")
    study = Path(os.environ["TRASLUZ_LAB_PUBLIC"]) / PUBLIC_MR
    if not study.exists():
        pytest.skip("the public MRI is not on this machine")
    record = ingest_study(study, tmp_path / "ingest")
    _, stack = record.stack("s04-1")  # the sagittal T2
    volume = tmp_path / "ingest" / stack.volume_file
    result = segment(volume, OUT / "test-public-lumbar-mr", "total_mr")
    assert result.provenance["spine_model"]["used"]
    assert result.label_map.same_grid(load_nifti(volume))
    present = {s.key for s in result.table.structures if (result.label_map.data == s.label).any()}
    assert {f"vertebrae_L{n}" for n in range(1, 6)} <= present
    assert {"intervertebral_disc_L4_L5", "spinal_canal", "sacrum"} <= present
    assert not {"vertebrae", "intervertebral_discs"} & present
