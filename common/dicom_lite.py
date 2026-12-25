"""Minimal DICOM reader (uncompressed Implicit/Explicit VR Little Endian).

pydicom could not be installed in the build environment, so this reads just what the
platform needs: non-identifying metadata and uncompressed pixel data for rendering.
Patient-identifying tags (name, ID, birth date, ...) are never read or returned.
Compressed transfer syntaxes (JPEG, JPEG2000, RLE) are reported as unsupported.
Swap this module for pydicom once it is available; keep the same three functions.
"""
import struct
from pathlib import Path

import numpy as np
from PIL import Image

UNDEF = 0xFFFFFFFF
TS_IMPLICIT = "1.2.840.10008.1.2"
TS_EXPLICIT_LE = "1.2.840.10008.1.2.1"
LONG_VR = {b"OB", b"OW", b"OF", b"OD", b"OL", b"OV", b"SQ", b"UC", b"UR", b"UT", b"UN"}

WANTED = {
    (0x0002, 0x0010): "str", (0x0008, 0x0060): "str", (0x0008, 0x0020): "str",
    (0x0018, 0x0015): "str", (0x0028, 0x0002): "us", (0x0028, 0x0004): "str",
    (0x0028, 0x0006): "us", (0x0028, 0x0008): "is", (0x0028, 0x0010): "us",
    (0x0028, 0x0011): "us", (0x0028, 0x0030): "ds", (0x0028, 0x0100): "us",
    (0x0028, 0x0101): "us", (0x0028, 0x0103): "us", (0x0028, 0x1050): "ds",
    (0x0028, 0x1051): "ds", (0x0028, 0x1052): "ds", (0x0028, 0x1053): "ds",
    (0x7FE0, 0x0010): "pixel",
}
MAX_PIXELS = 100_000_000


class DicomError(Exception):
    pass


class UnsupportedDicom(DicomError):
    pass


def _parse(buf, pos, end, explicit, collect, nested=False, max_group=None):
    while pos + 8 <= end:
        g, e = struct.unpack_from("<HH", buf, pos)
        if max_group is not None and g > max_group:
            return pos
        if g == 0xFFFE:
            length = struct.unpack_from("<I", buf, pos + 4)[0]
            if e == 0xE000:  # sequence item
                pos += 8
                if length == UNDEF:
                    pos = _parse(buf, pos, end, explicit, None, True)
                else:
                    _parse(buf, pos, min(pos + length, end), explicit, None, True)
                    pos += length
                continue
            return pos + 8  # item / sequence delimiter
        vr = None
        if explicit:
            vr = bytes(buf[pos + 4:pos + 6])
            if vr in LONG_VR:
                length = struct.unpack_from("<I", buf, pos + 8)[0]
                start = pos + 12
            else:
                length = struct.unpack_from("<H", buf, pos + 6)[0]
                start = pos + 8
        else:
            length = struct.unpack_from("<I", buf, pos + 4)[0]
            start = pos + 8
        tag = (g, e)
        if length == UNDEF:
            if tag == (0x7FE0, 0x0010):
                raise UnsupportedDicom("Compressed (encapsulated) pixel data is not supported by the built-in reader.")
            pos = _parse(buf, start, end, explicit, None, True)
            continue
        if collect is not None and tag in WANTED:
            collect[tag] = (start, length) if WANTED[tag] == "pixel" else bytes(buf[start:start + length])
        pos = start + length
        if pos > end:
            raise DicomError("Truncated DICOM element.")
    return pos


def _decode(kind, raw):
    if kind == "str":
        return raw.decode("latin-1", "ignore").strip(" \x00")
    if kind == "us":
        return struct.unpack("<H", raw[:2])[0] if len(raw) >= 2 else None
    if kind in ("is", "ds"):
        parts = [p for p in raw.decode("latin-1", "ignore").strip(" \x00").split("\\") if p.strip()]
        try:
            vals = [float(p) for p in parts]
        except ValueError:
            return None
        return vals if kind == "ds" else (int(vals[0]) if vals else None)
    return None


def parse(path):
    """Return (info dict, pixel_offset, buffer). Raises DicomError / UnsupportedDicom."""
    buf = Path(path).read_bytes()
    if len(buf) < 140 or buf[128:132] != b"DICM":
        raise DicomError("Not a DICOM Part-10 file (missing DICM preamble).")
    raw = {}
    pos = _parse(buf, 132, len(buf), True, raw, max_group=0x0002)
    ts = _decode("str", raw.get((0x0002, 0x0010), b"")) or TS_EXPLICIT_LE
    if ts not in (TS_IMPLICIT, TS_EXPLICIT_LE):
        raise UnsupportedDicom(f"Transfer syntax {ts} (compressed or big-endian) is not supported by the built-in reader.")
    _parse(buf, pos, len(buf), ts == TS_EXPLICIT_LE, raw)
    info = {k: None for k in ("modality", "study_date", "body_part", "rows", "columns", "frames", "bits_allocated",
                              "bits_stored", "pixel_representation", "samples_per_pixel", "photometric",
                              "pixel_spacing", "window_center", "window_width", "slope", "intercept")}
    names = {(0x0008, 0x0060): "modality", (0x0008, 0x0020): "study_date", (0x0018, 0x0015): "body_part",
             (0x0028, 0x0010): "rows", (0x0028, 0x0011): "columns", (0x0028, 0x0008): "frames",
             (0x0028, 0x0100): "bits_allocated", (0x0028, 0x0101): "bits_stored",
             (0x0028, 0x0103): "pixel_representation", (0x0028, 0x0002): "samples_per_pixel",
             (0x0028, 0x0004): "photometric", (0x0028, 0x0030): "pixel_spacing",
             (0x0028, 0x1050): "window_center", (0x0028, 0x1051): "window_width",
             (0x0028, 0x1052): "intercept", (0x0028, 0x1053): "slope"}
    for tag, name in names.items():
        if tag in raw:
            info[name] = _decode(WANTED[tag], raw[tag])
    for k in ("window_center", "window_width", "slope", "intercept"):
        if isinstance(info[k], list):
            info[k] = info[k][0] if info[k] else None
    info["frames"] = info["frames"] or 1
    info["samples_per_pixel"] = info["samples_per_pixel"] or 1
    info["transfer_syntax"] = ts
    if (0x7FE0, 0x0010) not in raw:
        raise DicomError("DICOM file has no pixel data.")
    if not info["rows"] or not info["columns"] or info["bits_allocated"] not in (8, 16):
        raise UnsupportedDicom("Unsupported pixel layout (only 8/16-bit images are supported).")
    if info["rows"] * info["columns"] * info["frames"] > MAX_PIXELS:
        raise DicomError("Image dimensions exceed the allowed limit.")
    offset, length = raw[(0x7FE0, 0x0010)]
    need = info["rows"] * info["columns"] * info["samples_per_pixel"] * (info["bits_allocated"] // 8) * info["frames"]
    if length < need or offset + need > len(buf):
        raise DicomError("Pixel data is shorter than the header declares.")
    return info, offset, buf


def info(path):
    d, _, _ = parse(path)
    return d


def _frame_array(d, offset, buf, frame):
    n = max(0, min(int(frame), d["frames"] - 1))
    bytes_pp = d["bits_allocated"] // 8
    count = d["rows"] * d["columns"] * d["samples_per_pixel"]
    dtype = np.uint8 if bytes_pp == 1 else (np.int16 if d["pixel_representation"] == 1 else np.uint16)
    arr = np.frombuffer(buf, dtype=dtype, count=count, offset=offset + n * count * bytes_pp)
    shape = (d["rows"], d["columns"]) if d["samples_per_pixel"] == 1 else (d["rows"], d["columns"], d["samples_per_pixel"])
    return arr.reshape(shape)


def frame_gray(path, frame=0):
    """Frame as float32 array in stored units after rescale (used for quality metrics)."""
    d, off, buf = parse(path)
    a = _frame_array(d, off, buf, frame).astype(np.float32)
    if a.ndim == 3:
        a = a.mean(axis=2)
    return a * (d["slope"] if d["slope"] else 1.0) + (d["intercept"] or 0.0), d


def render(path, frame=0, wc=None, ww=None):
    """Render one frame to an 8-bit PIL image with window/level applied."""
    d, off, buf = parse(path)
    a = _frame_array(d, off, buf, frame)
    if a.ndim == 3:
        return Image.fromarray(a[:, :, :3].astype(np.uint8), "RGB"), d
    a = a.astype(np.float32) * (d["slope"] if d["slope"] else 1.0) + (d["intercept"] or 0.0)
    c = wc if wc is not None else d["window_center"]
    w = ww if ww is not None else d["window_width"]
    if c is None or not w or w < 1:
        lo, hi = float(a.min()), float(a.max())
    else:
        lo, hi = c - w / 2.0, c + w / 2.0
    hi = hi if hi > lo else lo + 1.0
    out = (np.clip((a - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)
    if (d["photometric"] or "").upper() == "MONOCHROME1":
        out = 255 - out
    return Image.fromarray(out, "L"), d


def default_window(d, arr_min=None, arr_max=None):
    return d["window_center"], d["window_width"]
