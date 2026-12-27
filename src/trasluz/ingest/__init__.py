"""Stage 1: find and read DICOM and NIfTI, run gate 1, write volumes and a technical record."""

from .about import StudyAbout, describe_study
from .discover import Limits, discover
from .errors import IngestError, LimitExceeded, UnsafeArchive
from .frames import WITHOUT_IMAGE
from .pipeline import RECORD_NAME, ingest_study, orientation_class
from .records import SeriesRecord, StackRecord, StudyRecord
from .second_reader import Alignment, align, linear_agreement

__all__ = [
    "RECORD_NAME",
    "WITHOUT_IMAGE",
    "Alignment",
    "IngestError",
    "LimitExceeded",
    "Limits",
    "SeriesRecord",
    "StackRecord",
    "StudyAbout",
    "StudyRecord",
    "UnsafeArchive",
    "align",
    "describe_study",
    "discover",
    "ingest_study",
    "linear_agreement",
    "orientation_class",
]
