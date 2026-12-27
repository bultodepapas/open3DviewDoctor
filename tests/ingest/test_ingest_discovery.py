"""Files are found by content, and hostile archives are refused."""

import io
import zipfile

import numpy as np
import pytest
import synthetic_dicom as sd
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MediaStorageDirectoryStorage, generate_uid

from trasluz.core.volume import Volume, save_nifti
from trasluz.ingest import IngestError, LimitExceeded, Limits, UnsafeArchive, discover, ingest_study
from trasluz.ingest.sequence import MrTiming, classify_mr


def zip_of(folder, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f"study/{f.name}.txt")
    return path


def test_content_decides_not_the_name(tmp_path):
    folder = tmp_path / "in"
    paths = sd.write_classic(sd.regular(), folder)
    paths[0].rename(folder / "readme.txt")
    (folder / "fake.dcm").write_bytes(b"MZ this is a program" * 40)
    (folder / "empty.dcm").write_bytes(b"")
    found = discover(folder, tmp_path / "w")
    assert len(found.files) == 12
    assert found.skipped == {"not an imaging file": 2}


def test_file_without_preamble_is_read(tmp_path):
    folder = tmp_path / "in"
    for path in sd.write_classic(sd.regular(), folder):
        path.write_bytes(path.read_bytes()[132:])
    study = ingest_study(folder, tmp_path / "out")
    ((_, stack),) = study.stacks()
    assert stack.usable


def test_bare_implicit_vr_dataset_is_read(tmp_path):
    """No preamble and no meta group, as very old exports write it."""
    slices, folder = sd.regular(), tmp_path / "in"
    folder.mkdir()
    for k, ds in enumerate(sd.classic_datasets(slices, sd.Tags())):
        plain = Dataset()
        plain.update(ds)
        plain.save_as(folder / str(k), implicit_vr=True, little_endian=True)
    study = ingest_study(folder, tmp_path / "out")
    ((_, stack),) = study.stacks()
    assert stack.usable
    assert study.series[0].transfer_syntax == "not stated"


def test_dicomdir_is_ignored(tmp_path):
    folder = tmp_path / "in"
    sd.write_classic(sd.regular(), folder)
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = MediaStorageDirectoryStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.FileSetID = "X"
    ds.save_as(folder / "DICOMDIR", enforce_file_format=True)
    found = discover(folder, tmp_path / "w")
    assert len(found.files) == 12
    assert found.skipped == {"DICOMDIR": 1}


def test_object_without_image_is_skipped(tmp_path):
    folder = tmp_path / "in"
    sd.write_classic(sd.regular(), folder)
    report = sd.classic_datasets(sd.regular(n=1), sd.Tags("SR", "1.2.840.10008.5.1.4.1.1.88.67"))[0]
    del report.Rows, report.Columns, report.PixelData
    report.save_as(folder / "sr", enforce_file_format=True)
    study = ingest_study(folder, tmp_path / "out")
    assert study.skipped == {"DICOM object without a scanner image": 1}
    assert len(study.series) == 1


def test_segmentation_object_is_not_an_image(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in")
    segmentation = sd.Tags("SEG", "1.2.840.10008.5.1.4.1.1.66.4")
    sd.write_enhanced([sd.regular()], tmp_path / "in" / "seg", segmentation)
    study = ingest_study(tmp_path / "in", tmp_path / "out")
    assert study.skipped == {"DICOM object without a scanner image": 1}


def test_symbolic_links_are_not_followed(tmp_path):
    folder = tmp_path / "in"
    path = sd.write_classic(sd.regular(), tmp_path / "elsewhere")[0]
    folder.mkdir()
    (folder / "link").symlink_to(path)
    assert discover(folder, tmp_path / "w").files == []


def test_zip_gives_the_same_result_as_the_folder(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in")
    archive = zip_of(tmp_path / "in", tmp_path / "a.zip")
    a = ingest_study(tmp_path / "in", tmp_path / "oa")
    b = ingest_study(archive, tmp_path / "ob")
    assert a.series[0].sha256 == b.series[0].sha256
    assert b.stacks()[0][1].usable


@pytest.mark.parametrize("name", ["../evil", "a/../../evil", "/etc/evil", "..\\evil", "C:\\evil"])
def test_zip_with_a_path_outside_is_refused(tmp_path, name):
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("ok", b"x")
        z.writestr(name, b"x")
    with pytest.raises(UnsafeArchive):
        discover(archive, tmp_path / "w")
    assert not (tmp_path / "w").exists()


def test_zip_with_a_symbolic_link_is_refused(tmp_path):
    entry = zipfile.ZipInfo("link")
    entry.external_attr = 0o120777 << 16
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr(entry, "/etc/passwd")
    with pytest.raises(UnsafeArchive):
        discover(tmp_path / "a.zip", tmp_path / "w")


def test_limits(tmp_path):
    folder = tmp_path / "in"
    sd.write_classic(sd.regular(), folder)
    with pytest.raises(LimitExceeded):
        discover(folder, tmp_path / "w", Limits(max_files=11))
    with pytest.raises(LimitExceeded):
        discover(folder, tmp_path / "w", Limits(max_total_bytes=5000))
    with zipfile.ZipFile(tmp_path / "bomb.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("zeros", bytes(5_000_000))
    with pytest.raises(LimitExceeded):
        discover(tmp_path / "bomb.zip", tmp_path / "w", Limits(ratio_exempt_bytes=1_000_000))


def test_claimed_size_is_limited(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in")
    study = ingest_study(tmp_path / "in", tmp_path / "out", limits=Limits(max_voxels=1000))
    failed = [g.check for g in study.stacks()[0][1].gates if g.stops_pipeline]
    assert failed == ["volume_size_within_limit"]


def test_input_without_images_is_refused(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a").write_bytes(b"hello")
    with pytest.raises(IngestError):
        ingest_study(tmp_path / "in", tmp_path / "out")


# -- NIfTI ------------------------------------------------------------------


def nifti_study(tmp_path, change=None, name="v.bin"):
    affine = np.array(
        [[0.0, 0.0, 4.4, -30.0], [0.5, 0.0, 0.0, -80.0], [0.0, -0.5, 0.0, 120.0], [0, 0, 0, 1.0]]
    )
    data = np.random.default_rng(0).integers(0, 500, size=(20, 22, 12)).astype(np.int16)
    volume = Volume(data, affine)
    (tmp_path / "in").mkdir()
    path = tmp_path / "v.nii.gz"
    save_nifti(volume, path)
    if change:
        import nibabel as nib

        img = nib.load(path)
        img = nib.Nifti1Image(np.asanyarray(img.dataobj), img.affine, img.header)
        img = change(img) or img
        path = tmp_path / "w.nii.gz"
        nib.save(img, path)
    (tmp_path / "in" / name).write_bytes(path.read_bytes())
    study = ingest_study(tmp_path / "in", tmp_path / "out")
    ((series, stack),) = study.stacks()
    return volume, series, stack


def test_nifti_input(tmp_path):
    from trasluz.core.volume import load_nifti

    volume, series, stack = nifti_study(tmp_path)
    assert series.source == "nifti"
    assert stack.usable
    assert (stack.orientation, stack.slice_axis) == ("sagittal", 2)
    assert {g.check: g.outcome.value for g in stack.gates}["dicom_facts_available"] == "not_run"
    assert load_nifti(tmp_path / "out" / stack.volume_file).same_grid(volume)


def _disagree(img):
    img.set_qform(np.diag([2.0, 2.0, 2.0, 1.0]), code=1)


def _no_position(img):
    img.set_sform(None, code=0)
    img.set_qform(None, code=0)


@pytest.mark.parametrize("change", [_disagree, _no_position])
def test_nifti_with_unclear_position_stops(tmp_path, change):
    _, _, stack = nifti_study(tmp_path, change)
    assert "position_present" in {g.check for g in stack.gates if g.stops_pipeline}


def test_nifti_without_unit_has_no_confirmed_scale(tmp_path):
    _, _, stack = nifti_study(tmp_path, lambda img: img.header.set_xyzt_units("unknown"))
    assert stack.usable
    assert not stack.scale_confirmed


# -- contrast class ---------------------------------------------------------


@pytest.mark.parametrize(
    ("timing", "expected"),
    [
        (MrTiming(echo_time_ms=8, repetition_time_ms=550, spin_echo=True), "T1"),
        (MrTiming(echo_time_ms=100, repetition_time_ms=3500, spin_echo=True), "T2"),
        (MrTiming(echo_time_ms=30, repetition_time_ms=3000, spin_echo=True), "PD"),
        (MrTiming(60, 4000, 160, inversion_recovery=True, stated_contrast="T2"), "STIR"),
        (MrTiming(120, 9000, 2500, inversion_recovery=True), "FLAIR"),
        (MrTiming(echo_time_ms=80, repetition_time_ms=5000, max_b_value=800), "DWI"),
        (MrTiming(stated_contrast="T1"), "T1"),
        (MrTiming(echo_time_ms=4, repetition_time_ms=20, gradient_echo=True), None),
        (MrTiming(), None),
        # An inversion time without the IR code, as Siemens and GE write some STIR series.
        (MrTiming(44, 4940, 170, spin_echo=True), "STIR"),
        (MrTiming(39, 5700, 150), "STIR"),
        (MrTiming(120, 9000, 2500, spin_echo=True), "FLAIR"),
        # An inversion time that is a preparation pulse of a gradient echo says nothing.
        (MrTiming(3, 7, 150, gradient_echo=True), None),
        (MrTiming(8, 550, 0, spin_echo=True), "T1"),
        # After an inversion the echo and repetition time alone do not give the weighting.
        (MrTiming(27, 2700, 830, inversion_recovery=True, spin_echo=True), "T1"),
        (MrTiming(70, 2700, 830, inversion_recovery=True, spin_echo=True), None),
        # Diffusion, also for the image with b = 0; other echo-planar images stay unknown.
        (MrTiming(80, 5000, max_b_value=0, diffusion=True, echo_planar=True), "DWI"),
        (MrTiming(80, 5000, spin_echo=True, echo_planar=True), None),
        (MrTiming(70, 6000, 250, inversion_recovery=True, max_b_value=800), "DWI"),
    ],
)
def test_contrast_class(timing, expected):
    assert classify_mr(timing) == expected


def test_no_warning_text_leaks(tmp_path, capfd):
    """Libraries like to print the offending value of a bad tag."""
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    for ds in datasets:
        ds.PatientBirthDate = "SECRETDATE"
    sd.write_all(datasets, tmp_path / "in")
    ingest_study(tmp_path / "in", tmp_path / "out")
    captured = capfd.readouterr()
    assert io.StringIO(captured.out + captured.err).read() == ""
