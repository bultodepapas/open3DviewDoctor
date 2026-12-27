"""Faults that ingest showed on public data, each rebuilt here with generated files.

The conditions are those written down in docs/research/09-more-public-data.md: how vendors mark
projections, where geometry may stand, which series hold several volumes. No value comes from a
real study.
"""

import copy
import tracemalloc

import numpy as np
import pytest
import synthetic_dicom as sd
from pydicom.dataset import Dataset
from pydicom.encaps import encapsulate
from pydicom.sequence import Sequence
from pydicom.uid import (
    ComputedRadiographyImageStorage,
    EnhancedMRImageStorage,
    JPEGExtended12Bit,
    SegmentationStorage,
    generate_uid,
)

from trasluz.cli import main
from trasluz.core.gates import Outcome
from trasluz.core.volume import load_nifti
from trasluz.ingest import Limits, ingest_study, memory, pixels
from trasluz.ingest import second_reader as reader2
from trasluz.triage import TriageRecord, triage


def ingest(tmp_path, **kw):
    return ingest_study(tmp_path / "in", tmp_path / "out", **kw)


def only(study):
    ((_, stack),) = study.stacks()
    return stack


def failures(stack):
    return {g.check for g in stack.gates if g.stops_pipeline}


def gate(stack, check):
    return next(g for g in stack.gates if g.check == check)


def outcomes(stack):
    return {g.check: g.outcome for g in stack.gates}


# -- 1: where the geometry of an image may stand ---------------------------------------------


def _item(**groups):
    """A functional groups item: name of the sequence -> attributes of its one item."""
    item = Dataset()
    for name, attributes in groups.items():
        inner = Dataset()
        for key, value in attributes.items():
            setattr(inner, key, value)
        setattr(item, name, Sequence([inner]))
    return item


@pytest.mark.parametrize("stated", [None, 1])
def test_a_plain_image_with_a_functional_group_is_not_multi_frame(tmp_path, stated):
    """One item with coil data only, beside the geometry at the top level."""
    slices = sd.regular()
    datasets = sd.classic_datasets(slices, sd.Tags())
    for ds in datasets:
        ds.PerFrameFunctionalGroupsSequence = Sequence(
            [_item(MRReceiveCoilSequence={"ReceiveCoilName": "COIL"})]
        )
        if stated is not None:
            ds.NumberOfFrames = stated
    sd.write_all(datasets, tmp_path / "in")
    study = ingest(tmp_path)
    stack = only(study)
    assert stack.usable, failures(stack)
    assert study.series[0].encoding == "classic"
    assert outcomes(stack)["second_reader_geometry"] is Outcome.PASS
    volume = load_nifti(tmp_path / "out" / stack.volume_file)
    assert np.array_equal(volume.data.transpose(2, 1, 0), slices.pixels)
    assert np.allclose(volume.origin, slices.positions[0], atol=1e-4)


def _stated_twice(tmp_path, change):
    datasets = sd.classic_datasets(sd.regular(), sd.ct())
    for k, ds in enumerate(datasets):
        groups = {
            "PlanePositionSequence": {"ImagePositionPatient": list(ds.ImagePositionPatient)},
            "PlaneOrientationSequence": {
                "ImageOrientationPatient": list(ds.ImageOrientationPatient)
            },
            "PixelMeasuresSequence": {"PixelSpacing": list(ds.PixelSpacing)},
            "PixelValueTransformationSequence": {"RescaleSlope": 1, "RescaleIntercept": -1024},
        }
        if k == 4:
            for sequence, attributes in change.items():
                groups[sequence] = {**groups[sequence], **attributes}
        ds.PerFrameFunctionalGroupsSequence = Sequence([_item(**groups)])
    sd.write_all(datasets, tmp_path / "in")


def test_geometry_stated_twice_with_equal_values_is_read(tmp_path):
    _stated_twice(tmp_path, {})
    stack = only(ingest(tmp_path))
    assert stack.usable, failures(stack)


@pytest.mark.parametrize(
    "change",
    [
        {"PlanePositionSequence": {"ImagePositionPatient": [-30, -40, 58.5]}},
        {"PlaneOrientationSequence": {"ImageOrientationPatient": [1, 0, 0, 0, 0, 1]}},
        {"PixelMeasuresSequence": {"PixelSpacing": [0.8, 0.8]}},
        {"PixelValueTransformationSequence": {"RescaleSlope": 2}},
    ],
)
def test_geometry_stated_twice_with_other_values_stops(tmp_path, change):
    _stated_twice(tmp_path, change)
    # A slice with another orientation or pixel size becomes a stack of its own, refused too.
    refused = [
        k for _, k in ingest(tmp_path).stacks() if "header_agrees_with_itself" in failures(k)
    ]
    assert len(refused) == 1
    assert not refused[0].usable


def test_an_enhanced_file_that_contradicts_itself_stops(tmp_path):
    """The pixel size in the shared groups and another one at the top of the file."""
    tags = sd.Tags(sop_class=EnhancedMRImageStorage, extra={"PixelSpacing": [1.6, 1.0]})
    sd.write_enhanced([sd.regular()], tmp_path / "in" / "a", tags)
    assert "header_agrees_with_itself" in failures(only(ingest(tmp_path)))


def test_enhanced_files_of_one_frame_each_are_read(tmp_path):
    slices, uids = sd.regular(), sd.Tags(sop_class=EnhancedMRImageStorage)
    for k in range(12):
        one = sd.Slices(slices.pixels[k : k + 1], slices.positions[k : k + 1], slices.axes)
        sd.write_enhanced([one], tmp_path / "in" / str(k), uids)
    study = ingest(tmp_path)
    assert study.series[0].encoding == "multi-frame"
    assert only(study).shape == (24, 20, 12)


# -- 2: memory --------------------------------------------------------------------------------


def test_a_stack_too_large_for_the_machine_is_refused_before_a_pixel_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(pixels, "decode_frames", None)  # calling it would raise TypeError
    sd.write_classic(sd.regular(), tmp_path / "in")
    stack = only(ingest(tmp_path, limits=Limits(max_memory_bytes=30_000)))
    assert failures(stack) == {"volume_size_within_limit"}
    found = gate(stack, "volume_size_within_limit")
    assert "memory" in found.message and "It was not read" in found.message
    assert found.values["voxels"] == 12 * 20 * 24


def test_the_estimate_counts_both_readers(tmp_path):
    from trasluz.ingest.discover import discover
    from trasluz.ingest.frames import read_image

    def frames(folder, tags):
        sd.write_classic(sd.regular(), tmp_path / folder, tags)
        files = discover(tmp_path / folder, tmp_path / "w").files
        return [f for file in files for f in read_image(file).frames]

    voxels = 12 * 20 * 24
    whole = frames("a", sd.Tags())  # 16 bits, no rescale: fits int16 for both readers
    assert memory.bytes_needed(whole, second_reader=False) == 2 * voxels
    assert memory.bytes_needed(whole, second_reader=True) == (2 + 2 + 2) * voxels
    shifted = frames("b", sd.ct())  # -1024 leaves the range of int16 at its lower end
    assert memory.bytes_needed(shifted, second_reader=True) == (2 + 4 + 2) * voxels
    scaled = frames("c", sd.ct(RescaleSlope=0.5))
    assert memory.bytes_needed(scaled, second_reader=True) == (4 + 4 + 2) * voxels


def test_reading_and_comparing_do_not_copy_the_volume_many_times(tmp_path):
    slices = sd.regular(n=60, rows=200, cols=200, step=1.0)
    sd.write_classic(slices, tmp_path / "in", sd.ct())
    from trasluz.ingest.discover import discover
    from trasluz.ingest.frames import read_image
    from trasluz.ingest.stacks import group_series

    files = discover(tmp_path / "in", tmp_path / "w").files
    ((stack,),) = [s.stacks for s in group_series([read_image(f) for f in files])]
    tracemalloc.start()
    volume, _ = pixels.load_volume(stack)
    gates = reader2.cross_check(stack, volume, series_was_split=False)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert all(g.outcome is Outcome.PASS for g in gates)
    # NumPy's own arrays: two bytes a voxel for the volume, the rest for one slice at a time.
    assert peak / volume.data.size < 4


def test_values_beyond_int16_are_kept(tmp_path):
    slices = sd.regular()
    slices.pixels = slices.pixels.astype(np.uint16)
    slices.pixels[7, 3, 4] = 60_000
    tags = sd.Tags(extra={"PixelRepresentation": 0})
    datasets = sd.classic_datasets(slices, tags)
    for ds, plane in zip(datasets, slices.pixels, strict=True):
        ds.PixelData = plane.astype("<u2").tobytes()
    sd.write_all(datasets, tmp_path / "in")
    stack = only(ingest(tmp_path))
    assert stack.usable, failures(stack)
    volume = load_nifti(tmp_path / "out" / stack.volume_file)
    assert volume.data.dtype == np.int32
    assert np.array_equal(volume.data.transpose(2, 1, 0), slices.pixels)
    # Widening needs both arrays for a moment; a budget that leaves no room for it refuses.
    voxels = slices.pixels.size
    small = only(ingest(tmp_path, limits=Limits(max_memory_bytes=5 * voxels), second_reader=False))
    assert failures(small) == {"volume_size_within_limit"}


@pytest.mark.parametrize(
    ("limit", "expected"),
    [("max", None), ("8000", 8000 - 5000 + 1500), ("4000", 500), ("3000", 1)],
)
def test_memory_left_in_a_container(tmp_path, limit, expected):
    (tmp_path / "memory.max").write_text(f"{limit}\n")
    (tmp_path / "memory.current").write_text("5000\n")
    (tmp_path / "memory.stat").write_text("anon 3500\ninactive_file 1500\nactive_file 0\n")
    assert memory._left_in_cgroup(str(tmp_path)) == expected


def test_a_large_nifti_is_refused_from_its_header(tmp_path):
    import nibabel as nib

    (tmp_path / "in").mkdir()
    image = nib.Nifti1Image(np.arange(20 * 18 * 12, dtype=np.int16).reshape(20, 18, 12), np.eye(4))
    nib.save(image, tmp_path / "in" / "a.nii")
    stack = only(ingest(tmp_path, limits=Limits(max_memory_bytes=10_000)))
    assert failures(stack) == {"volume_size_within_limit"}


# -- 3: nothing to read -------------------------------------------------------------------------


def test_the_ingest_command_refuses_without_a_traceback(tmp_path, capsys):
    tags = sd.Tags("SEG", SegmentationStorage)
    sd.write_classic(sd.regular(n=3), tmp_path / "in", tags)
    assert main(["ingest", str(tmp_path / "in"), str(tmp_path / "out")]) == 3
    printed = capsys.readouterr()
    assert "refused: no readable medical image was found in the input" in printed.out
    assert "Traceback" not in printed.out + printed.err
    record = TriageRecord.load(tmp_path / "out" / "triage.json")
    assert record.primary is None and "no readable medical image" in record.reason


# -- 4: computed images ---------------------------------------------------------------------------

THIN = {"step": 1.0, "thickness": 1.0}


@pytest.mark.parametrize(
    ("modality", "image_type"),
    [
        ("CT", ["DERIVED", "PRIMARY", "AXIAL", "CT_SOM5 MIP"]),
        ("CT", ["DERIVED", "SECONDARY", "AXIAL", "MIP THIN", "CSAMANIPULATED", "PARALLEL"]),
        ("CT", ["DERIVED", "SECONDARY", "REFORMATTED", "AVERAGE"]),
        ("CT", ["DERIVED", "PRIMARY", "AXIAL", "CT_SOM5 MPR"]),
        ("CT", ["ORIGINAL", "PRIMARY", "AXIAL", "CT_SOM5 MPR"]),  # ORIGINAL does not excuse it
        ("CT", ["DERIVED", "PRIMARY", "AXIAL", "CT_SOM5 VRT"]),
        ("CT", ["DERIVED", "PRIMARY", "MIN_IP"]),
        ("MR", ["DERIVED", "SECONDARY", "PROJECTION IMAGE", "M", "FFE"]),
        ("MR", ["DERIVED", "PRIMARY", "ANGIO", "MAX_IP"]),
        ("MR", ["ORIGINAL", "PRIMARY", "ADC", "ND", "NORM"]),
        ("MR", ["DERIVED", "SECONDARY", "DIFFUSION MAP"]),
        ("MR", ["DERIVED", "PRIMARY", "M", "ND", "NORM", "SUB"]),
    ],
)
def test_computed_images_are_never_chosen(tmp_path, modality, image_type):
    tags = sd.ct(ImageType=image_type) if modality == "CT" else sd.Tags()
    tags.extra["ImageType"] = image_type
    sd.write_classic(sd.regular(n=20, **THIN), tmp_path / "in", tags)
    study = ingest(tmp_path)
    assert failures(only(study)) == {"not_computed_images"}
    assert study.series[0].reformat
    assert triage(study).primary is None


@pytest.mark.parametrize(
    "image_type",
    [
        ["ORIGINAL", "PRIMARY", "AXIAL", "CT_SOM5 SPI"],
        ["ORIGINAL", "PRIMARY", "AXIAL", "HELIX"],
        ["ORIGINAL", "PRIMARY", "OTHER"],
        ["ORIGINAL", "PRIMARY", "M", "NORM", "DIS2D", "FM3_2", "FIL"],
        ["ORIGINAL", "PRIMARY", "M_SE", "M", "SE"],
        ["DERIVED", "SECONDARY", "DECOMPRESSED 6_1"],
    ],
)
def test_ordinary_image_types_are_not_taken_for_computed(tmp_path, image_type):
    tags = sd.Tags(extra={"ImageType": image_type})
    sd.write_classic(sd.regular(n=20, **THIN), tmp_path / "in", tags)
    study = ingest(tmp_path)
    assert only(study).usable
    assert triage(study).primary == "s01-1"


def test_a_coded_derivation_says_computed(tmp_path):
    code = Dataset()
    code.CodeValue, code.CodingSchemeDesignator = "113072", "DCM"  # multiplanar reformatting
    tags = sd.ct(DerivationCodeSequence=Sequence([code]))
    sd.write_classic(sd.regular(n=20, **THIN), tmp_path / "in", tags)
    assert failures(only(ingest(tmp_path))) == {"not_computed_images"}


def test_one_reformat_in_a_series_does_not_cost_the_series(tmp_path):
    tags = sd.ct()
    sd.write_classic(sd.regular(n=20, **THIN), tmp_path / "in", tags)
    other = copy.deepcopy(tags)
    other.extra["ImageType"] = ["DERIVED", "SECONDARY", "REFORMATTED", "AVERAGE"]
    sd.write_classic(sd.regular(sd.CORONAL, n=1), tmp_path / "in", other, prefix="y")
    study = ingest(tmp_path)
    choice = triage(study)
    assert study.stack(choice.primary)[1].n_slices == 20
    assert sorted(k.usable for _, k in study.stacks()) == [False, True]


def test_free_text_is_only_a_hint(tmp_path):
    thin, thick = {"n": 20, **THIN}, {"n": 20, "step": 3.0, "thickness": 3.0}
    described = sd.ct(SeriesDescription="LUNG MIP 8mm")
    sd.write_classic(sd.regular(**thin), tmp_path / "in", described, prefix="a")
    study = ingest(tmp_path)
    stack = only(study)
    assert stack.usable and stack.tier_cap == "B"
    assert outcomes(stack)["possibly_computed"] is Outcome.WARN
    assert triage(study).primary == "s01-1"  # nothing else to take
    sd.write_classic(sd.regular(**thick), tmp_path / "in", sd.ct(), prefix="b")
    study = ingest(tmp_path)
    assert study.stack(triage(study).primary)[1].slice_spacing_mm == pytest.approx(3.0)


def test_mpr_in_the_name_of_an_mr_sequence_is_no_hint(tmp_path):
    tags = sd.Tags(extra={"SeriesDescription": "T1 MPR SAG"})
    sd.write_classic(sd.regular(n=20, **THIN), tmp_path / "in", tags)
    assert "possibly_computed" not in outcomes(only(ingest(tmp_path)))


def test_original_and_map_at_once_is_a_doubt(tmp_path):
    tags = sd.Tags(extra={"ImageType": ["ORIGINAL", "PRIMARY", "T1 MAP"]})
    sd.write_classic(sd.regular(n=20, **THIN), tmp_path / "in", tags)
    stack = only(ingest(tmp_path))
    assert stack.usable
    assert outcomes(stack)["possibly_computed"] is Outcome.WARN


# -- 5: not a volume --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        {"ImageType": ["ORIGINAL", "PRIMARY", "CTINTERVENTION", "FLUORO"]},
        {"ScanOptions": "FLUORO MODE"},
    ],
)
def test_fluoroscopy_is_not_a_volume(tmp_path, extra):
    sd.write_classic(sd.regular(n=20), tmp_path / "in", sd.ct(**extra))
    study = ingest(tmp_path)
    assert failures(only(study)) == {"not_fluoroscopy"}
    assert triage(study).primary is None


@pytest.mark.parametrize(
    ("n", "step", "chosen"), [(9, 5.0, False), (10, 5.0, True), (12, 0.5, False), (20, 0.5, True)]
)
def test_a_thin_slab_does_not_carry_a_model(tmp_path, n, step, chosen):
    """At least 10 slices and 10 mm of depth."""
    sd.write_classic(sd.regular(n=n, step=step, thickness=step), tmp_path / "in", sd.ct())
    study = ingest(tmp_path)
    assert only(study).usable
    choice = triage(study)
    assert (choice.primary is not None) is chosen
    if not chosen:
        assert "thin slab" in choice.reason
        assert choice.best_possible_tier is None


def test_a_second_reader_that_gives_up_stops_the_stack(tmp_path, monkeypatch):
    def fails(stack):
        raise RuntimeError("SECRET^NAME")

    monkeypatch.setattr(reader2, "_read_simpleitk", fails)
    sd.write_classic(sd.regular(), tmp_path / "in")
    stack = only(ingest(tmp_path))
    assert not stack.usable
    assert failures(stack) == {"second_reader_ran"}
    assert "SECRET" not in stack.model_dump_json()


def test_without_a_second_reader_tier_a_is_out_of_reach(tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_DCM2NIIX", "no-such-program")
    sd.write_enhanced([sd.regular(n=20, **THIN)], tmp_path / "in" / "a", slope=1, intercept=0)
    study = ingest(tmp_path)
    assert only(study).usable
    assert outcomes(only(study))["second_reader_ran"] is Outcome.NOT_RUN
    choice = triage(study)
    assert choice.best_possible_tier == "B"
    assert "second reader" in choice.reason


def test_the_second_reader_places_a_stack_elsewhere(tmp_path):
    """SimpleITK does not read positions from this class of file; ours does. No one is believed."""
    tags = sd.Tags("MR", ComputedRadiographyImageStorage)
    sd.write_classic(sd.regular(), tmp_path / "in", tags)
    assert failures(only(ingest(tmp_path))) == {"second_reader_geometry"}


# -- 6: inverted grey -----------------------------------------------------------------------------------


def _inverted(bits, signed):
    return {
        "PhotometricInterpretation": "MONOCHROME1",
        "BitsStored": bits,
        "HighBit": bits - 1,
        "PixelRepresentation": int(signed),
    }


@pytest.mark.parametrize(("bits", "signed"), [(16, False), (12, False), (16, True)])
@pytest.mark.parametrize("rescale", [{}, {"RescaleSlope": 2, "RescaleIntercept": -1024}])
def test_inverted_grey_keeps_the_stored_values(tmp_path, bits, signed, rescale):
    slices = sd.regular()
    extra = {**_inverted(bits, signed), **rescale}
    tags = sd.ct(**extra) if rescale else sd.Tags(extra=extra)
    sd.write_classic(slices, tmp_path / "in", tags)
    stack = only(ingest(tmp_path))
    assert stack.usable, failures(stack)
    assert "inversion undone" in gate(stack, "second_reader_pixels").values["compared"]
    assert outcomes(stack)["intensity_direction"] is Outcome.WARN
    volume = load_nifti(tmp_path / "out" / stack.volume_file)
    slope, offset = (2, -1024) if rescale else (1, 0)
    assert np.array_equal(
        volume.data.transpose(2, 1, 0), slices.pixels.astype(int) * slope + offset
    )


def test_undoing_the_inversion_does_not_hide_a_wrong_value(tmp_path):
    from trasluz.ingest.discover import discover
    from trasluz.ingest.frames import read_image
    from trasluz.ingest.stacks import group_series

    sd.write_classic(sd.regular(), tmp_path / "in", sd.Tags(extra=_inverted(16, False)))
    files = discover(tmp_path / "in", tmp_path / "w").files
    ((stack,),) = [s.stacks for s in group_series([read_image(f) for f in files])]
    volume, _ = pixels.load_volume(stack)
    data = volume.data.copy()
    data[2, 3, 4] += 1
    found = reader2.cross_check(stack, volume.with_data(data), series_was_split=False)
    assert {g.check for g in found if g.stops_pipeline} == {"second_reader_pixels"}


def test_a_stack_with_both_directions_of_grey_stops(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    datasets[3].PhotometricInterpretation = "MONOCHROME1"
    sd.write_all(datasets, tmp_path / "in")
    assert "intensity_direction" in failures(only(ingest(tmp_path)))


# -- 7 and 8: reasons that say what was found -------------------------------------------------------------


def test_the_reason_names_a_compression_that_cannot_be_read(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.ct(BitsStored=12, HighBit=11))
    for ds in datasets:
        ds.file_meta.TransferSyntaxUID = JPEGExtended12Bit
        ds.PixelData = encapsulate([b"\xff\xd8\xff\xd9"])
        ds["PixelData"].is_undefined_length = True
    sd.write_all(datasets, tmp_path / "in")
    found = gate(only(ingest(tmp_path)), "pixels_decoded")
    assert found.stops_pipeline
    assert "JPEG Extended" in found.message and "12 bits" in found.message


def test_the_reason_counts_the_coordinate_systems(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    for ds in datasets:
        ds.FrameOfReferenceUID = generate_uid()
    sd.write_all(datasets, tmp_path / "in")
    found = gate(only(ingest(tmp_path)), "one_frame_of_reference")
    assert "12 slices name 12 different coordinate systems" in found.message


# -- series that hold several volumes --------------------------------------------------------------------------


def _private(ds, creator, group, element, vr, value):
    ds.private_block(group, creator, create=True).add_new(element, vr, value)


def _b_standard(ds, b):
    ds.DiffusionBValue = float(b)


def _b_siemens(ds, b):
    _private(ds, "SIEMENS MR HEADER", 0x0019, 0x0C, "IS", str(b))


def _b_ge(ds, b):
    _private(ds, "GEMS_PARM_01", 0x0043, 0x39, "IS", [1_000_000_000 + b if b else 0, 8, 0, 0])


def _b_name(ds, b):
    ds.SequenceName = f"*ep_b{b}t"


@pytest.mark.parametrize("state", [_b_standard, _b_siemens, _b_ge, _b_name])
def test_diffusion_is_split_wherever_the_b_value_stands(tmp_path, state):
    tags = sd.Tags(extra={"ScanningSequence": "EP", "EchoTime": 70, "RepetitionTime": 5000})
    for n, b in enumerate((0, 500, 1000)):
        datasets = sd.classic_datasets(sd.regular(seed=n), tags)
        for ds in datasets:
            state(ds, b)
        sd.write_all(datasets, tmp_path / "in", prefix=f"b{n}")
    study = ingest(tmp_path)
    assert [(k.n_slices, k.usable) for _, k in study.stacks()] == [(12, True)] * 3
    assert study.series[0].sequence == "DWI"
    split = gate(study.stacks()[0][1], "series_is_one_stack")
    assert split.values["differ_in"] == ["diffusion weighting"]


def test_a_private_tag_of_an_unknown_maker_is_not_read(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    for ds in datasets:
        _private(ds, "SOMEONE ELSE", 0x0019, 0x0C, "IS", "1000")
    sd.write_all(datasets, tmp_path / "in")
    assert ingest(tmp_path).series[0].sequence is None


def test_heart_phases_with_other_times_on_every_slice_are_split(tmp_path):
    """Four phases; the heart beats at another rate for each slice, so no time repeats."""
    tags, phases = sd.Tags(), [sd.regular(seed=s) for s in range(4)]
    for n, slices in enumerate(phases):
        datasets = sd.classic_datasets(slices, tags)
        for k, ds in enumerate(datasets):
            ds.TriggerTime = 10 + n * (200 + 3 * k) + 0.1 * k
        sd.write_all(datasets, tmp_path / "in", prefix=f"p{n}")
    study = ingest(tmp_path)
    assert [k.n_slices for _, k in study.stacks()] == [12] * 4
    assert "phase of the heartbeat" in gate(study.stacks()[0][1], "series_is_one_stack").message
    read = [load_nifti(tmp_path / "out" / k.volume_file).data for _, k in study.stacks()]
    for slices in phases:
        assert any(np.array_equal(v.transpose(2, 1, 0), slices.pixels) for v in read)


@pytest.mark.parametrize(
    ("name", "values", "n_stacks"),
    [
        ("EchoTime", (10.0, 90.0), 2),
        ("DiffusionBValue", (0.0, 800.0), 2),
        ("TemporalPositionIdentifier", (1, 2), 2),
        ("EchoTime", (10.0, 10.4), 1),  # rounding, not a second echo
    ],
)
def test_two_volumes_end_to_end_are_not_one(tmp_path, name, values, n_stacks):
    """The lower half of one volume and the upper half of another: no position repeats."""
    datasets = sd.classic_datasets(sd.regular(n=24), sd.Tags())
    for k, ds in enumerate(datasets):
        setattr(ds, name, values[k // 12])
    sd.write_all(datasets, tmp_path / "in")
    assert len(ingest(tmp_path).stacks()) == n_stacks


def test_one_slice_of_another_volume_stops_the_stack(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    for k, ds in enumerate(datasets):
        ds.EchoTime = 90.0 if k == 6 else 10.0
    sd.write_all(datasets, tmp_path / "in")
    assert failures(only(ingest(tmp_path))) == {"one_volume_per_stack"}


def test_a_tag_that_numbers_the_slices_does_not_split_them(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    for k, ds in enumerate(datasets):
        ds.TemporalPositionIdentifier = k + 1
    sd.write_all(datasets, tmp_path / "in")
    assert only(ingest(tmp_path)).usable


def test_mosaics_are_refused_once_and_by_name(tmp_path):
    tags = sd.Tags(extra={"ImageType": ["ORIGINAL", "PRIMARY", "M", "ND", "MOSAIC"]})
    datasets = sd.classic_datasets(sd.regular(n=5), tags)
    for k, ds in enumerate(datasets):
        ds.ImagePositionPatient, ds.AcquisitionNumber = [0, 0, 0], k + 1
    sd.write_all(datasets, tmp_path / "in")
    stack = only(ingest(tmp_path))
    assert failures(stack) == {"not_a_mosaic"}
    assert "mosaic" in gate(stack, "not_a_mosaic").message


# -- planning views -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["SCANO L-SPINE", "Scanogram", "AX LOCATOR", "3 PLANE LOC", "scout"]
)
def test_a_described_planning_view_of_few_slices_is_not_usable(tmp_path, text):
    tags = sd.Tags(extra={"SeriesDescription": text})
    slices = sd.regular(n=5, step=12.0, thickness=6.0)
    sd.write_classic(slices, tmp_path / "in", tags)
    study = ingest(tmp_path)
    assert failures(only(study)) == {"not_a_localizer"}
    assert study.series[0].localizer


def test_a_deep_stack_described_as_a_planning_view_is_only_warned_about(tmp_path):
    tags = sd.Tags(extra={"SeriesDescription": "SCOUT 3D"})
    sd.write_classic(sd.regular(n=20), tmp_path / "in", tags)
    study = ingest(tmp_path)
    assert only(study).usable
    assert outcomes(only(study))["localizer_by_description"] is Outcome.WARN
    assert triage(study).primary is None


# -- gates that no public data set tripped ------------------------------------------------------------------------------


def test_slices_that_turn_little_by_little_stop(tmp_path):
    """Each within the limit of the first one read, the two ends beyond it."""
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    for k, ds in enumerate(datasets):
        row, col = sd.turned(0.04 * np.sign(k - 5))
        ds.ImageOrientationPatient = [f"{v:.10f}" for v in (*row, *col)]
    # The files are read in the order of their names: an unturned slice comes first.
    sd.write_all(datasets[5:6], tmp_path / "in", prefix="a")
    sd.write_all(datasets[:5] + datasets[6:], tmp_path / "in", prefix="b")
    assert "orientation_uniform" in failures(only(ingest(tmp_path)))
