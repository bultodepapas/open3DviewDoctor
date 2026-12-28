"""Labels of an earlier run count only while everything that made them is the same."""

import json

import numpy as np
import pytest

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, save_nifti
from trasluz.fuse import again

NOW = {
    "task": "total_mr",
    "preview": False,
    "pipeline_version": "1",
    "versions": {"model": "2"},
    "weights_sha256": "a" * 64,
    "handed_over_rule": "slices-between-1",
    "spine_model": {"used": True, "weights_sha256": "b" * 64},
}


@pytest.fixture
def study(tmp_path):
    image = tmp_path / "image.nii.gz"
    save_nifti(Volume(np.zeros((4, 5, 6), np.float32), np.eye(4)), image)
    folder = tmp_path / "first" / "fuse" / "s02-1"
    folder.mkdir(parents=True)
    labels = Volume(np.ones((4, 5, 6), np.uint8), np.eye(4))
    save_nifti(labels, folder / "labels.nii.gz")
    names = {n: "solid" for n in ("clinical_name", "name_en", "name_es")}
    StructureTable(structures=[Structure(label=1, key="solid", model="x", **names)]).save(
        folder / "structures.json"
    )
    write(folder, NOW | {"input_sha256": sha256_file(image), "step": "default"})
    again.note_code(folder)
    return image, folder, tmp_path / "second" / "fuse" / "s02-1"


def write(folder, said):
    (folder / "provenance.json").write_text(json.dumps(said))
    for name in again.FILES:
        write_sidecar(folder / name)


def test_an_earlier_run_gives_its_labels_and_the_new_folder_holds_them(study):
    image, folder, new = study
    labels, table = again.labels_made_before(image, new, NOW, [folder.parents[1]])
    assert labels.data.all()
    assert table.structures[0].key == "solid"
    # The new folder stands by itself: the next run can start from it.
    assert again.labels_made_before(image, new, NOW) is not None


@pytest.mark.parametrize(
    "change",
    [
        {"task": "total"},
        {"preview": True},
        {"pipeline_version": "2"},
        {"versions": {"model": "3"}},
        {"weights_sha256": "c" * 64},
        {"weights_sha256": None},
        {"handed_over_rule": None},
        {"handed_over_rule": "another"},
        {"spine_model": {"used": False}},
        {"spine_model": {"used": True, "weights_sha256": "d" * 64}},
    ],
)
def test_another_way_of_making_them_means_making_them_again(study, change):
    image, folder, new = study
    assert again.labels_made_before(image, new, NOW | change, [folder.parents[1]]) is None
    assert not new.exists()


def test_labels_from_before_the_images_were_filled_for_the_model_are_made_again(study):
    image, folder, new = study
    old = {k: v for k, v in NOW.items() if k != "handed_over_rule"}
    write(folder, old | {"input_sha256": sha256_file(image)})
    assert again.labels_made_before(image, new, NOW, [folder.parents[1]]) is None
    # How many samples a series got depends on its own slices and is no reason.
    write(folder, NOW | {"input_sha256": sha256_file(image), "handed_over": "as_they_are"})
    now = NOW | {"handed_over": "filled_along_slice_axis"}
    assert again.labels_made_before(image, new, now, [folder.parents[1]]) is not None


def test_other_images_other_code_and_changed_files_do_not_count(study, monkeypatch):
    image, folder, new = study
    runs = [folder.parents[1]]
    with monkeypatch.context() as patch:
        patch.setattr(again, "segment_code", lambda: "another")
        assert again.labels_made_before(image, new, NOW, runs) is None
    other = image.with_name("other.nii.gz")
    save_nifti(Volume(np.ones((4, 5, 6), np.float32), np.eye(4)), other)
    assert again.labels_made_before(other, new, NOW, runs) is None
    assert again.labels_made_before(image, new, None, runs) is None
    (folder / "structures.json").write_text("{}")
    assert again.labels_made_before(image, new, NOW, runs) is None
