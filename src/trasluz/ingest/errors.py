"""Errors raised by the ingest stage. Messages never carry header values or file names."""


class IngestError(RuntimeError):
    """The input cannot be ingested."""


class LimitExceeded(IngestError):
    """The input is larger than the configured limits."""


class UnsafeArchive(IngestError):
    """The archive holds an entry that must not be extracted."""
