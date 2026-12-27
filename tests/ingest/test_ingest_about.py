"""The description of a study: codes from the headers, and nothing that somebody typed."""

import pytest
import synthetic_dicom as sd

from trasluz.ingest import IngestError, describe_study, ingest_study
from trasluz.ingest.about import KINDS, PARTS


def write(folder, *series):
    for n, (tags, slices) in enumerate(series):
        sd.write_classic(sd.regular(n=slices), folder, tags, prefix=f"s{n}-")
    return folder


def test_kind_part_date_and_number_of_series(tmp_path):
    more = {"StudyDate": "20210305", "BodyPartExamined": "LSPINE"}
    found = describe_study(
        write(tmp_path / "in", (sd.Tags(extra=more), 6), (sd.Tags(extra=more), 4))
    )
    assert found.model_dump() == {
        "kinds": ["MR"], "parts": ["spine_low"], "date": "2021-03-05", "series": 2,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("written", "part"),
    [
        ("KNEE", "knee"),
        ("L-SPINE", "spine_low"),
        ("lumbar spine", "spine_low"),
        ("TÓRAX", "chest"),
        ("MUÑECA", "wrist"),
        ("TUMOR LEFT LUNG", None),
        ("<b>KNEE", None),
        ("", None),
    ],
)
def test_a_body_part_is_a_known_code_or_nothing(tmp_path, written, part):
    tags = sd.Tags(extra={"BodyPartExamined": written})
    assert describe_study(write(tmp_path / "in", (tags, 3))).parts == ([part] if part else [])


@pytest.mark.parametrize("date", ["18000101", "20210231", "99991231", "2021", None])
def test_a_date_that_cannot_be_one_is_left_out(tmp_path, date):
    tags = sd.Tags(extra={"StudyDate": date})
    assert describe_study(write(tmp_path / "in", (tags, 3))).date is None


def test_free_text_and_identity_are_not_in_it_and_the_date_is_not_in_the_record(tmp_path):
    tags = sd.ct(StudyDescription=sd.SECRET_TEXT, StudyDate="20210305")
    write(tmp_path / "in", (tags, 12))
    said = describe_study(tmp_path / "in").model_dump_json()
    for secret in (sd.SECRET, sd.SECRET_ID, sd.SECRET_TEXT, tags.study_uid, tags.series_uid):
        assert secret not in said
    ingest_study(tmp_path / "in", tmp_path / "out")
    for path in (tmp_path / "out").rglob("*.json"):
        assert "20210305" not in path.read_text() and "2021-03-05" not in path.read_text()


def test_the_kind_with_most_images_comes_first(tmp_path):
    found = describe_study(write(tmp_path / "in", (sd.Tags(modality="PT"), 3), (sd.ct(), 5)))
    assert found.kinds == ["CT", "PT"]


def test_codes_are_distinct_and_an_input_without_images_is_refused(tmp_path):
    assert len(set(PARTS)) == len(PARTS) and len(set(KINDS)) == len(KINDS)
    with pytest.raises(IngestError):
        describe_study(tmp_path / "nothing")
