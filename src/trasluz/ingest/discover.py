"""Find imaging files by content. Extensions and names are never trusted, nothing is executed."""

from __future__ import annotations

import gzip
import os
import re
import stat
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal

import pydicom
from pydicom.uid import MediaStorageDirectoryStorage

from ..core.hashing import sha256_file
from .errors import IngestError, LimitExceeded, UnsafeArchive
from .quiet import quiet_dicom

GIB = 1 << 30
_CHUNK = 1 << 20
_SYMLINK_MODE = 0o120000
_UID = re.compile(r"[0-2](\.\d+)+")


@dataclass(frozen=True)
class Limits:
    """Upper bounds on what one input may cost. Exceeding any of them refuses the input."""

    max_files: int = 50_000
    max_total_bytes: int = 32 * GIB
    #: Uncompressed size over compressed size, for the whole archive.
    max_compression_ratio: float = 100.0
    #: Archives that unpack to less than this are exempt from the ratio limit: small blank
    #: images compress by several hundred to one and are harmless.
    ratio_exempt_bytes: int = 64 << 20
    #: Pixels one stack may decode to. Headers can claim any size.
    max_voxels: int = 1_500_000_000


DEFAULT_LIMITS = Limits()

FileKind = Literal["dicom", "nifti"]


@dataclass(frozen=True)
class FoundFile:
    path: Path
    kind: FileKind
    sha256: str


@dataclass
class Discovery:
    files: list[FoundFile] = field(default_factory=list)
    n_files_seen: int = 0
    #: Reason -> number of files left out.
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def discover(source: str | Path, workdir: str | Path, limits: Limits = DEFAULT_LIMITS) -> Discovery:
    """List the DICOM and NIfTI files in a folder, a ZIP or a single file.

    A ZIP is unpacked under ``workdir``, with generated file names. Byte-identical copies of a
    file are listed once and counted under ``identical copy``.
    """
    source = Path(source)
    if source.is_dir():
        paths = _walk(source, limits)
    elif source.is_file() and zipfile.is_zipfile(source):
        paths = _extract(source, Path(workdir), limits)
    elif source.is_file():
        paths = [source]
    else:
        raise IngestError("the input is neither a folder nor a file")

    found = Discovery(n_files_seen=len(paths))
    seen: set[str] = set()
    for path in paths:
        kind = sniff(path)
        if kind not in ("dicom", "nifti"):
            found.skip(kind)
            continue
        digest = sha256_file(path)
        if digest in seen:
            found.skip("identical copy")
            continue
        seen.add(digest)
        found.files.append(FoundFile(path, kind, digest))  # type: ignore[arg-type]
    return found


def sniff(path: Path) -> str:
    """``dicom``, ``nifti``, or the reason the file is left out."""
    try:
        with open(path, "rb") as f:
            head = f.read(560)
        if head[128:132] == b"DICM" or _starts_like_dicom(head):
            return _confirm_dicom(path)
        if head[:4] == b"PK\x03\x04":
            return "nested archive"
        if head[:2] == b"\x1f\x8b":
            with gzip.open(path, "rb") as g:
                head = g.read(560)
        return "nifti" if _is_nifti(head) else "not an imaging file"
    except (OSError, EOFError, ValueError):
        return "unreadable file"


def _starts_like_dicom(head: bytes) -> bool:
    """A data set without preamble starts with a low element of group 0002 or 0008."""
    if len(head) < 8:
        return False
    return any(
        group in (0x0002, 0x0008) and element <= 0x0070
        for group, element in (struct.unpack("<HH", head[:4]), struct.unpack(">HH", head[:4]))
    )


def _confirm_dicom(path: Path) -> str:
    try:
        with quiet_dicom():
            ds = pydicom.dcmread(
                path, force=True, specific_tags=["SOPClassUID"], stop_before_pixels=True
            )
            sop = str(ds.get("SOPClassUID", "") or ds.file_meta.get("MediaStorageSOPClassUID", ""))
    except Exception:  # noqa: BLE001 - any parser error means the same thing here
        return "unreadable file"
    if sop == MediaStorageDirectoryStorage:
        return "DICOMDIR"
    if not _UID.fullmatch(sop):
        return "not an imaging file"
    return "dicom"


def _is_nifti(head: bytes) -> bool:
    if len(head) < 348:
        return False
    sizes = {struct.unpack("<i", head[:4])[0], struct.unpack(">i", head[:4])[0]}
    if 348 in sizes:
        return head[344:348] == b"n+1\x00"
    return 540 in sizes and head[4:8] == b"n+2\x00"


def _walk(root: Path, limits: Limits) -> list[Path]:
    """Regular files below ``root``, sorted. Symbolic links are not followed."""
    paths: list[Path] = []
    total = 0
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs.sort()
        for name in sorted(names):
            path = Path(folder) / name
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            paths.append(path)
            total += info.st_size
            _check_counts(len(paths), total, limits)
    return paths


def _check_counts(n_files: int, total: int, limits: Limits) -> None:
    if n_files > limits.max_files:
        raise LimitExceeded(f"more than {limits.max_files} files")
    if total > limits.max_total_bytes:
        raise LimitExceeded(f"more than {limits.max_total_bytes} bytes")


def _refuse_unsafe(entry: zipfile.ZipInfo) -> None:
    # orig_filename keeps what the archive says; filename has already been altered by zipfile.
    for name in (entry.orig_filename, entry.filename):
        unix = name.replace("\\", "/")
        if unix.startswith("/") or (len(unix) > 1 and unix[1] == ":"):
            raise UnsafeArchive("the archive holds an entry with an absolute path")
        if ".." in PurePosixPath(unix).parts:
            raise UnsafeArchive("the archive holds an entry that points outside its folder")
        if "\x00" in name:
            raise UnsafeArchive("the archive holds an entry with an invalid name")
    if (entry.external_attr >> 16) & 0o170000 == _SYMLINK_MODE:
        raise UnsafeArchive("the archive holds a symbolic link")
    if entry.flag_bits & 0x1:
        raise UnsafeArchive("the archive is encrypted")


def _extract(archive: Path, workdir: Path, limits: Limits) -> list[Path]:
    """Unpack under generated names. Every entry is checked before the first one is written."""
    out: list[Path] = []
    try:
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                _refuse_unsafe(entry)
            entries = [e for e in z.infolist() if not e.is_dir()]
            declared = sum(e.file_size for e in entries)
            packed = max(1, sum(e.compress_size for e in entries))
            _check_counts(len(entries), declared, limits)
            if (
                declared > limits.ratio_exempt_bytes
                and declared / packed > limits.max_compression_ratio
            ):
                raise LimitExceeded(
                    f"the archive expands more than {limits.max_compression_ratio:g} times"
                )
            folder = workdir / "unpacked"
            folder.mkdir(parents=True, exist_ok=True)
            written = 0
            for n, entry in enumerate(sorted(entries, key=lambda e: e.filename)):
                target = folder / f"{n:06d}"
                with z.open(entry) as src, open(target, "xb") as dst:
                    # Declared sizes are not trusted: the real count is checked while writing.
                    while chunk := src.read(_CHUNK):
                        written += len(chunk)
                        _check_counts(len(entries), written, limits)
                        dst.write(chunk)
                out.append(target)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, FileExistsError) as e:
        raise IngestError(f"the archive cannot be unpacked ({type(e).__name__})") from None
    return out
