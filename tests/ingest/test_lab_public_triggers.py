"""The smallest public files that once broke ingest, where they were downloaded.

Sources and licences: docs/research/09-more-public-data.md. The expected results were measured on
2026-12-27 with these files; the same conditions are generated in test_ingest_kinds.py.
"""

from pathlib import Path

import pytest

from trasluz.cli import main
from trasluz.ingest import ingest_study
from trasluz.triage import triage

pytestmark = pytest.mark.lab

PUBLIC = Path(__file__).parents[2] / "data" / "public"


def folder(name):
    path = PUBLIC / name
    if not path.is_dir():
        pytest.skip(f"public data {name} is not on this machine")
    return path


@pytest.mark.parametrize(
    "name", ["idc-mr-brain/brain-hitachi/02-mr-cor-t2-fse", "idc-awkward/inverted-grey-mr"]
)
def test_good_series_are_read(name, tmp_path):
    study = ingest_study(folder(name), tmp_path)
    assert triage(study).primary is not None


@pytest.mark.parametrize(
    ("name", "check"),
    [
        ("idc-awkward/ct-fluoroscopy", "not_fluoroscopy"),
        ("idc-awkward/jpeg-lossless-ct-mip", "not_computed_images"),
        ("idc-awkward/jpeg-lossy-ct", "pixels_decoded"),
        ("idc-awkward/jpeg2000-lossless-mr-dti", "not_a_mosaic"),
    ],
)
def test_other_series_are_refused_for_the_right_reason(name, check, tmp_path):
    study = ingest_study(folder(name), tmp_path)
    assert triage(study).primary is None
    stops = {g.check for _, k in study.stacks() for g in k.gates if g.stops_pipeline}
    assert check in stops


def test_a_planning_view_of_many_slices_is_not_chosen(tmp_path):
    study = ingest_study(folder("idc-awkward/big-endian-mr"), tmp_path)
    ((series, stack),) = study.stacks()
    assert series.localizer and stack.usable and stack.n_slices == 15
    assert triage(study).primary is None


def test_a_folder_without_images_is_refused_by_the_command(tmp_path):
    assert main(["ingest", str(folder("idc-not-images/key-object")), str(tmp_path)]) == 3
