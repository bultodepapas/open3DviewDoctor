import sys
from pathlib import Path

import pytest
from modeler_helpers import scene

from trasluz.modeler.rundir import RunFolder
from trasluz.run import run_study

# The workshop is a separate GPL program; the tests import its numpy part to compare the two.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio"))


@pytest.fixture(scope="session")
def run(tmp_path_factory):
    """A finished run of the phantom. Tests only read it."""
    folder = tmp_path_factory.mktemp("modeller")
    scene().save(folder / "phantom")
    result = run_study(
        folder / "phantom/image.nii.gz", folder / "run",
        labels_path=folder / "phantom/labels.nii.gz",
        table_path=folder / "phantom/structures.json",
    )  # fmt: skip
    assert result.status == "complete"
    return RunFolder(folder / "run")
