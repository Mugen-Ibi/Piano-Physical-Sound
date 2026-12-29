"""G6 shape comparison: print CSV, never save or play audio."""

import argparse
import ctypes as ct
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt


EXPECTED = "60b05ba9a40725ad04d59334950abbc7428e9ef76b3a2778dc077111b0056f98"
RATE = 48000
MS = RATE // 1000


def checked_engine(path, expected=EXPECTED):
    path = path.resolve(strict=True)
    if sha256(path.read_bytes()).hexdigest() != expected.lower():
        raise ValueError("Unexpected Atelier DLL")
    dll = ct.CDLL(str(path))
    u, p, f = ct.c_uint32, ct.c_void_p, ct.c_float
    dll.atelier_create.argtypes = [ct.POINTER(u), ct.POINTER(p)]
    dll.atelier_destroy.argtypes = [p]
    dll.atelier_destroy.restype = None
    dll.atelier_set_parameter.argtypes = [p, u, f]
    dll.atelier_reset.argtypes = [p]
    dll.atelier_note_on.argtypes = [p, u, u]
    dll.atelier_process.argtypes = [p, ct.POINTER(f), u, p, u]
    return dll


def check(status):
    if status:
        raise RuntimeError(f"Atelier status {status}")


def render(dll, velocity, room):
    handle = ct.c_void_p()
    config = (ct.c_uint32 * 4)(16, 1, RATE, 1)  # ABI 1, SSE2
    check(dll.atelier_create(config, ct.byref(handle)))
    try:
        check(dll.atelier_set_parameter(handle, 4, room))
        check(dll.atelier_reset(handle))
        check(dll.atelier_note_on(handle, 91, velocity))
        raw = np.empty((800 * MS, 2), dtype=np.float32)
        check(dll.atelier_process(handle, raw.ctypes.data_as(ct.POINTER(ct.c_float)),
                                  len(raw), None, 0))
    finally:
        dll.atelier_destroy(handle)
    y = sosfiltfilt(butter(3, 20, "highpass", fs=RATE, output="sos"), raw, axis=0)
    peak = np.abs(y).max(axis=1)
    if not np.isfinite(peak).all() or peak.max() == 0:
        raise ValueError("Invalid G6 render")
    onset = int(np.flatnonzero(peak >= .12 * peak.max())[0])
    return onset, (y[:, 0], y[:, 1], y.mean(axis=1))


def levels(x, onset, width):
    # Centers at 0.5, 1.5, ... 599.5 ms. No slicing at 50 ms boundaries.
    n = width * MS
    padded = np.pad(x, (n // 2, 0))
    starts = onset + MS // 2 + np.arange(600) * MS
    frames = np.lib.stride_tricks.sliding_window_view(padded, n)[starts]
    spec = np.fft.rfft(frames * np.hanning(n), n=9600, axis=1)  # 5 Hz grid
    power = abs(spec[:, 300:329]) ** 2  # inclusive 1500..1640
    pair = np.stack((power[:, 10:23].max(axis=1), power.sum(axis=1)))
    if np.min(pair) <= 0:
        raise ValueError("Missing power")
    return np.median((10 * np.log10(pair)).reshape(2, 12, 50), axis=2)


def edge_control():
    # Constant amplitude cosine from the first frame. The first window extends
    # into the implicit silence preceding the render, unlike the later ones.
    cosine = np.cos(2 * np.pi * 1571 * np.arange(800 * MS) / RATE)
    print("hann_ms,peak_K_dB,sum_K_dB")
    for width in (25, 50, 100):
        a = levels(cosine, 0, width)
        k = a[:, 7] - a[:, 4] - a[:, 3] + a[:, 0]
        print(f"{width},{k[0]:.6f},{k[1]:.6f}")


def main(dll):
    print("v,room,ch,onset_samples,hann_ms,t0_ms,measure,early_dB,late_dB,K_dB")
    for v in (40, 80, 110):
        for room in (0, 1):
            onset, outputs = render(dll, v, room)
            for name, x in zip(("L", "R", "M"), outputs):
                for width in (25, 50, 100):
                    pair = levels(x, onset, width)
                    for i in (0, 1, 2, 4):  # +50 ms control excludes the left edge
                        for kind, row in zip(("peak", "sum"), pair):
                            early, late = row[i+3] - row[i], row[i+7] - row[i+4]
                            print(f"{v},{room},{name},{onset},{width},{50*i},{kind},"
                                  f"{early:.5f},{late:.5f},{late-early:.5f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dll", type=Path, nargs="?", help="original J DLL for the G6 comparison")
    parser.add_argument("--rebuilt-sha256", default=EXPECTED,
                        help="expected digest of an independently verified local J rebuild")
    parser.add_argument("--edge-control", action="store_true",
                        help="only analyze a constant-amplitude mathematical reference")
    args = parser.parse_args()
    if args.edge_control:
        edge_control()
    elif args.dll is None:
        parser.error("dll is required unless --edge-control is set")
    else:
        main(checked_engine(args.dll, args.rebuilt_sha256))
