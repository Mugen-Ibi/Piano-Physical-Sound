"""Diagnostic only. No comparison here can replace the raw release SHA-256 check.
Run python -I -B oldkit_ranges.py <directory-containing-both-exes>.
File sizes select published offsets, never identity. All offsets are file offsets.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

# COFF stamp, two debug stamps (POGO and REPRO), 32-byte REPRO payload,
# eight-digit namespace identifiers in Window (if present) and Bank.
OFFSETS = {
    1251328: (0x110, 0x116d24, 0x116d40, 0x11982c,
              0x127e6d, 0x127f11, 0x127fd7, 0x128b24, 0x128c18, 0x128cde,
              0x128dfb, 0x128ec1, 0x128ff8, 0x1290be, 0x12938d, 0x1293c5),
    1136640: (0x108, 0xff9f4, 0xffa10, 0x101b14, 0x10e19d, 0x10e1d5),
    1208832: (0x110, 0x10cc64, 0x10cc80, 0x10f72c,
              0x11da6d, 0x11db11, 0x11dbd7, 0x11e724, 0x11e818, 0x11e8de,
              0x11e9fb, 0x11eac1, 0x11ebf8, 0x11ecbe, 0x11ef8d, 0x11efc5),
    1097728: (0x108, 0xf64f4, 0xf6510, 0xf8614, 0x10499d, 0x1049d5),
}


def record(path):
    data = path.read_bytes()
    offsets = OFFSETS.get(len(data))
    if offsets is None:
        raise ValueError("Offsets are specific to the 0.7.0 and 0.7.0-beta.2 builds")
    pe, = struct.unpack_from("<I", data, 60)
    if (data[pe:pe+6] != b"PE\0\0\x64\x86" or offsets[0] != pe+8
            or [struct.unpack_from("<I", data, p+8)[0] for p in offsets[1:3]] != [13, 16]
            or struct.unpack_from("<I", data, offsets[3]-4)[0] != 32
            or not all(data[:p].endswith(b"Window@?A0x") for p in offsets[4:-2])
            or not all(data[:p].endswith(b"UBank@?A0x") for p in offsets[-2:])):
        raise ValueError("Unexpected legacy PE fields")
    widths = (4, 4, 4, 32) + (8,) * (len(offsets) - 4)
    values = [data[p:p+n] for p, n in zip(offsets, widths)]
    if not values[0] == values[1] == values[2] == values[3][-4:]:
        raise ValueError("Inconsistent COFF, debug directory and REPRO stamps")
    if (not all(re.fullmatch(rb"[0-9a-f]{8}", v) for v in values[4:])
            or len(set(values[4:-2])) > 1 or values[-2] != values[-1]):
        raise ValueError("Unexpected type identifier layout")
    spans = []
    start = 0
    for p, n in zip((*offsets, len(data)), (*widths, 0)):
        spans.append([start, p, hashlib.sha256(data[start:p]).hexdigest()])
        start = p + n
    return dict(exe=path.name, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                fields=[[p, v.hex()] for p, v in zip(offsets[:4], values[:4])],
                ids=[[p, v.decode("ascii")] for p, v in zip(offsets[4:], values[4:])],
                spans=spans)


if __name__ == "__main__":
    for exe in ("Piano.exe", "atelier.exe"):
        print("Atelier-ranges", json.dumps(record(Path(sys.argv[1]) / exe), separators=(",", ":")))
