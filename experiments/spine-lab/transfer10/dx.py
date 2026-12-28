"""Independent 2D DX/CR previews. No registration, anatomical labels or 3D inference.

Only technical attributes are requested. PNGs contain no copied metadata, overlays
or generated text. Pixel content still needs private review before any sharing.
In particular a missing or incorrect BurnedInAnnotation tag cannot rule out text.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pydicom
from PIL import Image, ImageDraw
from pydicom.pixels import apply_modality_lut
from scipy import ndimage as nd
from scipy.special import expit

from trasluz.core.hashing import write_sidecar

_TAGS = [
    "Modality",
    "ViewPosition",
    "PresentationIntentType",
    "BurnedInAnnotation",
    "LossyImageCompression",
    "Rows",
    "Columns",
    "NumberOfFrames",
    "SamplesPerPixel",
    "PhotometricInterpretation",
    "BitsAllocated",
    "BitsStored",
    "HighBit",
    "PixelRepresentation",
    "PixelData",
    "ExtendedOffsetTable",
    "ExtendedOffsetTableLengths",
    "PixelPaddingValue",
    "PixelPaddingRangeLimit",
    "ModalityLUTSequence",
    "RescaleSlope",
    "RescaleIntercept",
    "VOILUTSequence",
    "VOILUTFunction",
    "WindowCenter",
    "WindowWidth",
    "PresentationLUTShape",
    "PresentationLUTSequence",
    "PixelSpacing",
    "PixelSpacingCalibrationType",
    "ImagerPixelSpacing",
    "NominalScannedPixelSpacing",
    "ShutterShape",
    "ShutterLeftVerticalEdge",
    "ShutterRightVerticalEdge",
    "ShutterUpperHorizontalEdge",
    "ShutterLowerHorizontalEdge",
    "CenterOfCircularShutter",
    "RadiusOfCircularShutter",
    "VerticesOfThePolygonalShutter",
]
_VIEWS = {"AP", "PA", "LL", "RL", "LAT", "RLD", "LLD", "RAO", "LAO", "RPO", "LPO", "OBL"}
_SCALES = (1.0, 2.2)


def _spacing(ds, key):
    try:
        sy, sx = map(float, ds.get(key, []))
    except (TypeError, ValueError):
        return None
    return [sx, sy] if np.isfinite([sx, sy]).all() and min(sx, sy) > 0 else None


def _calibration(ds):
    """All pitch pairs use PNG order (column, row), in mm per native pixel."""
    declared = _spacing(ds, "PixelSpacing")
    detector = _spacing(ds, "ImagerPixelSpacing")
    scanned = _spacing(ds, "NominalScannedPixelSpacing")
    source = detector or scanned
    kind = ds.get("PixelSpacingCalibrationType", "")
    calibration = "unknown"
    pitch = None
    if declared and kind in ("FIDUCIAL", "GEOMETRY"):
        pitch, calibration = declared, kind.lower()
    elif declared and source and not np.allclose(declared, source, rtol=1e-5, atol=0):
        # A corrected spacing without an explicit method cannot establish the depth.
        pitch, calibration = declared, "corrected_unspecified"
    elif source:
        calibration = "detector_only" if detector else "scanner_only"
    return {
        "pitch_mm": pitch,
        "calibration": calibration,
        "declared_pitch_mm": declared,
        "detector_pitch_mm": detector,
        "scanner_pitch_mm": scanned,
    }


def _mask(ds, pixels):
    # Padding belongs to the stored value domain, before modality conversion.
    valid = np.ones(pixels.shape, dtype=bool)
    if "PixelPaddingValue" in ds:
        base = int(ds.PixelPaddingValue)
        lo, hi = sorted((base, int(ds.get("PixelPaddingRangeLimit", base))))
        valid &= (pixels < lo) | (pixels > hi)
    shapes = ds.get("ShutterShape", [])
    for shape in [shapes] if isinstance(shapes, str) else shapes:
        # DICOM shutter coordinates are one-based.
        if shape == "RECTANGULAR":
            valid[:, : max(0, int(ds.ShutterLeftVerticalEdge) - 1)] = False
            valid[:, max(0, int(ds.ShutterRightVerticalEdge)) :] = False
            valid[: max(0, int(ds.ShutterUpperHorizontalEdge) - 1), :] = False
            valid[max(0, int(ds.ShutterLowerHorizontalEdge)) :, :] = False
        elif shape == "CIRCULAR":
            r, c = map(int, ds.CenterOfCircularShutter)
            y, x = np.ogrid[: pixels.shape[0], : pixels.shape[1]]
            valid &= (x + 1 - c) ** 2 + (y + 1 - r) ** 2 <= int(ds.RadiusOfCircularShutter) ** 2
        elif shape == "POLYGONAL":
            coords = np.array(ds.VerticesOfThePolygonalShutter, dtype=int).reshape(-1, 2)
            image = Image.new("L", pixels.shape[::-1])
            ImageDraw.Draw(image).polygon((coords[:, ::-1] - 1).ravel().tolist(), fill=1)
            valid &= np.asarray(image, dtype=bool)
        else:
            raise ValueError("Unsupported display shutter")
    if not valid.any():
        raise ValueError("No usable image pixels")
    return valid


def _first(ds, key):
    elem = ds[key]
    return float(elem.value[0] if elem.VM > 1 else elem.value)


def _voi(ds, values, valid):
    """First VOI table, first display window, or robust limits from usable pixels."""
    if ds.get("VOILUTSequence"):
        lut = ds.VOILUTSequence[0]
        count, first, bits = map(int, lut.LUTDescriptor)
        count = count or 65536
        if not 8 <= bits <= 16:
            raise ValueError("Unsupported VOI table depth")
        if isinstance(lut.LUTData, bytes):
            dtype = "<u2" if ds.file_meta.TransferSyntaxUID.is_little_endian else ">u2"
            table = np.frombuffer(lut.LUTData, dtype=dtype)
        else:
            table = np.atleast_1d(lut.LUTData)
        if table.size != count:
            raise ValueError("Invalid VOI table length")
        # Index width is independent of the table's output bit depth.
        indices = np.clip(values - float(first), 0, count - 1).astype(np.int32)
        return table[indices].astype(np.float32) / (2**bits - 1), "lut"

    x = values.astype(np.float32)
    if "WindowCenter" in ds and "WindowWidth" in ds:
        center, width = _first(ds, "WindowCenter"), _first(ds, "WindowWidth")
        fn = str(ds.get("VOILUTFunction", "LINEAR")).upper()
        if not np.isfinite([center, width]).all() or width <= 0:
            raise ValueError("Invalid VOI window")
        if fn == "SIGMOID":
            return expit((x - center) * (4.0 / width)), "sigmoid"
        if fn == "LINEAR":
            if width < 1:
                raise ValueError("Invalid linear VOI width")
            center -= 0.5
            width -= 1
            if width == 0:
                return (x > center).astype(np.float32), "linear"
        elif fn != "LINEAR_EXACT":
            raise ValueError("Unsupported VOI function")
        x -= center
        x /= width
        x += 0.5
        return x, fn.lower()

    sample = x[valid]
    lo, hi = np.percentile(sample, (0.5, 99.5))
    if hi <= lo:
        lo, hi = sample.min(), sample.max()
    if hi == lo:
        return np.full_like(x, 0.5), "constant"
    x -= lo
    x /= hi - lo
    return x, "percentile"


def _presentation(ds, pixels, valid):
    if ds.get("PresentationLUTSequence"):
        raise ValueError("Unsupported presentation table")
    if ("RescaleSlope" in ds) != ("RescaleIntercept" in ds):
        raise ValueError("Incomplete modality rescale")
    if ds.get("ModalityLUTSequence"):
        pixels = pixels.astype(np.int32)
    values = apply_modality_lut(pixels, ds)
    if not np.isfinite(values).all():
        raise ValueError("Invalid modality values")
    x, method = _voi(ds, values, valid)
    np.clip(x, 0, 1, out=x)
    # In DX the presentation shape may already specify the MONOCHROME1 inversion.
    shape = ds.get("PresentationLUTShape") or None
    if shape not in (None, "IDENTITY", "INVERSE"):
        raise ValueError("Unsupported presentation shape")
    invert = shape == "INVERSE" if shape else ds.PhotometricInterpretation == "MONOCHROME1"
    if invert:
        np.subtract(1, x, out=x)
    x[~valid] = 0
    return x, method, invert


def _ridges(x, interior, sigma):
    """Thin local gradient peaks along the dominant gradient axis."""
    blurred = nd.gaussian_filter(x, sigma, truncate=3)
    gx = np.abs(nd.sobel(blurred, axis=1))
    gy = np.abs(nd.sobel(blurred, axis=0))
    horizontal = gx >= gy
    g = np.hypot(gx, gy, out=blurred)
    del gx, gy
    floor = max(0.04, np.percentile(g[interior], 90))
    peaks = np.where(
        horizontal,
        (g > np.roll(g, 1, axis=1)) & (g >= np.roll(g, -1, axis=1)),
        (g > np.roll(g, 1, axis=0)) & (g >= np.roll(g, -1, axis=0)),
    )
    return interior & peaks & (g >= floor)


def _edges(x, valid):
    # Keep each filter footprint and its peak test away from padding and shutters.
    radius = round(3 * max(_SCALES)) + 2
    interior = nd.minimum_filter(valid, size=2 * radius + 1, mode="constant", cval=0)
    if not interior.any():
        return np.zeros_like(valid)
    fine = _ridges(x, interior, _SCALES[0])
    coarse = _ridges(x, interior, _SCALES[1])
    return fine & nd.maximum_filter(coarse, size=5)


def _detail(x, valid):
    # Normalise the neighbourhood at the valid image boundary to avoid a bright rim.
    weight = nd.uniform_filter(valid.astype(np.float32), 31)
    local = nd.uniform_filter(x, 31)
    np.divide(local, weight, out=local, where=valid)
    y = x + 0.65 * np.clip(x - local, -0.15, 0.15)
    y[~valid] = 0
    return np.clip(y, 0, 1)


def _save(path, image):
    if image.dtype == np.bool_:
        pixels = image.astype(np.uint8) * 255
    else:
        pixels = np.rint(image * 255).astype(np.uint8)
    Image.fromarray(pixels).save(path, format="PNG")
    write_sidecar(path)
    return path.name


def _render(path, folder, number):
    ds = pydicom.dcmread(path, specific_tags=_TAGS)
    if ds.get("Modality") not in ("DX", "CR"):
        raise ValueError("Expected DX or CR")
    if int(ds.get("NumberOfFrames", 1)) != 1 or ds.get("SamplesPerPixel") != 1:
        raise ValueError("Expected a single grayscale frame")
    if ds.get("PhotometricInterpretation") not in ("MONOCHROME1", "MONOCHROME2"):
        raise ValueError("Expected a monochrome image")
    if str(ds.get("BurnedInAnnotation", "")).strip().upper() == "YES":
        raise ValueError("Burned-in annotations declared. Private review required")
    pixels = ds.pixel_array
    if pixels.ndim != 2 or pixels.shape != (ds.Rows, ds.Columns):
        raise ValueError("Unexpected pixel shape")
    valid = _mask(ds, pixels)
    x, method, inverted = _presentation(ds, pixels, valid)
    size = list(pixels.shape[::-1])
    del pixels, ds.PixelData
    edges = _edges(x, valid)
    view = str(ds.get("ViewPosition", "")).strip().upper()
    if view == "LATERAL":
        view = "LAT"
    name = f"view-{number:03}"
    return {
        "file": _save(folder / f"{name}.png", x),
        "edges": _save(folder / f"{name}-edges.png", edges),
        "detail": _save(folder / f"{name}-detail.png", _detail(x, valid)),
        "size": size,
        "original_size": size.copy(),
        **_calibration(ds),
        "view": view if view in _VIEWS else "unknown",
        "modality": str(ds.Modality),
        "voi": method,
        "inverted": inverted,
        "burned_in": "no" if ds.get("BurnedInAnnotation") == "NO" else "unknown",
        "for_processing": ds.get("PresentationIntentType") == "FOR PROCESSING",
        "edge_pct": float(100 * edges.sum() / valid.sum()),
        "valid_pct": float(100 * valid.mean()),
        "edge_scales_px": list(_SCALES),
    }


def process(files: list[Path], out: Path) -> list[dict]:
    """Return input-ordered private 2D previews. Never overwrite existing files.

    edge_pct is the fraction of non-padding, non-shutter pixels with a persistent
    edge, expressed as a percentage. It measures contrast only. pitch_mm is a
    plane-specific calibration when supported by metadata, never a 3D scale.
    """
    if not files:
        raise ValueError("No radiographs supplied")
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        rows = [_render(path, folder, i) for i, path in enumerate(files, 1)]
        targets = [(path, out / path.name) for path in folder.iterdir()]
        if any(dest.exists() or dest.is_symlink() for _, dest in targets):
            raise FileExistsError("Preview files already exist")
        for src, dest in targets:
            dest.hardlink_to(src)
    return rows
