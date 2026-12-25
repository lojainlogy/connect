"""Write a SYNTHETIC test DICOM (a geometric phantom, not a real patient or real anatomy).

    python tools/make_sample_dicom.py out.dcm [frames]
Useful for trying uploads, the viewer (window/level, slices) and the pipeline.
"""
import struct
import sys

import numpy as np


def el(g, e, vr, val):
    if vr in (b"OW", b"OB"):
        return struct.pack("<HH2sHI", g, e, vr, 0, len(val)) + val
    if len(val) % 2:
        val += b" " if vr not in (b"UI",) else b"\x00"
    return struct.pack("<HH2sH", g, e, vr, len(val)) + val


def make(path, frames=1, size=256):
    yy, xx = np.mgrid[0:size, 0:size]
    data = []
    for f in range(frames):
        r = size * (0.15 + 0.25 * (f + 1) / frames)
        img = 800 + 1200 * (((xx - size / 2) ** 2 + (yy - size / 2) ** 2) < r ** 2) + 400 * (xx / size)
        img += 600 * (((xx - size * 0.65) ** 2 + (yy - size * 0.4) ** 2) < (size * 0.08) ** 2)
        data.append(img.astype("<u2"))
    pix = b"".join(d.tobytes() for d in data)
    ts = b"1.2.840.10008.1.2.1"
    meta_body = el(2, 0x10, b"UI", ts)
    meta = el(2, 0, b"UL", struct.pack("<I", len(meta_body))) if False else struct.pack("<HH2sHI", 2, 0, b"UL", 4, len(meta_body))
    out = b"\x00" * 128 + b"DICM" + meta + meta_body
    out += el(8, 0x20, b"DA", b"20260101") + el(8, 0x60, b"CS", b"OT") + el(0x18, 0x15, b"CS", b"PHANTOM")
    out += el(0x28, 2, b"US", struct.pack("<H", 1)) + el(0x28, 4, b"CS", b"MONOCHROME2")
    if frames > 1:
        out += el(0x28, 8, b"IS", str(frames).encode())
    out += el(0x28, 0x10, b"US", struct.pack("<H", size)) + el(0x28, 0x11, b"US", struct.pack("<H", size))
    out += el(0x28, 0x30, b"DS", b"0.5\\0.5")
    out += el(0x28, 0x100, b"US", struct.pack("<H", 16)) + el(0x28, 0x101, b"US", struct.pack("<H", 12)) + el(0x28, 0x103, b"US", struct.pack("<H", 0))
    out += el(0x28, 0x1050, b"DS", b"1500") + el(0x28, 0x1051, b"DS", b"2500")
    out += el(0x7FE0, 0x10, b"OW", pix)
    open(path, "wb").write(out)


if __name__ == "__main__":
    make(sys.argv[1] if len(sys.argv) > 1 else "phantom.dcm", int(sys.argv[2]) if len(sys.argv) > 2 else 1)
