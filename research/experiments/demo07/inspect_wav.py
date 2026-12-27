"""Read-only check of Atelier's 44-byte-header stereo PCM24 exports.

Pass WAVs or directories (nonrecursive). dBFS uses full-scale amplitude 1,
null for zero. Frame indices are zero based. Quiet intervals are half-open.
No perceptual, intersample peak or upstream floating point claims.
"""

import argparse
import hashlib
import json
import math
import struct
from pathlib import Path

import numpy as np

RATE = 48000
WINDOW = RATE // 10
FULL = 2**23
HANN = np.hanning(WINDOW)[:, None]


def db(value):
    return round(20 * math.log10(value), 4) if value else None


def decode(raw):
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
    signed = b[:, 2].view(np.int8).astype(np.int32)
    return ((signed << 16) | (b[:, 1].astype(np.int32) << 8) | b[:, 0]).reshape(-1, 2)


def inspect(path):
    size = path.stat().st_size
    frames, rem = divmod(size - 44, 6)
    total = np.zeros((2, 2))
    rails = np.zeros(2, dtype=np.int64)
    spectrum = np.zeros(WINDOW // 2 + 1)
    peak = step = -1
    offset = last_nonzero = 0
    tail = np.empty((0, 2))
    quiet = []
    quiet_start = None
    with path.open("rb") as stream:
        header = stream.read(44)
        if (
            frames <= 0
            or rem
            or struct.unpack("<4sI8sIHHIIHH4sI", header)
            != (b"RIFF", size - 8, b"WAVEfmt ", 16, 1, 2, RATE, RATE * 6, 6, 24, b"data", size - 44)
        ):
            raise ValueError("Expected nonempty canonical Atelier PCM24 stereo 48 kHz WAV")
        digest = hashlib.sha256(header)
        while raw := stream.read(6 * WINDOW * 20):
            digest.update(raw)
            samples = decode(raw)
            rails += ((samples == -FULL) | (samples == FULL - 1)).sum(axis=0)
            x = samples / FULL
            total += x.T @ x
            nz = np.flatnonzero(samples)
            if nz.size:
                last_nonzero = offset + int(nz[-1]) // 2 + 1
            if not offset:
                first = x[0].tolist()
            diffs = np.abs(np.diff(x, axis=0, prepend=tail[-1:] if offset else x[:1]))
            absolute = np.abs(x)
            if absolute.max() > peak:
                peak = absolute.max()
                peak_i, peak_ch = divmod(int(absolute.argmax()), 2)
                peak_i += offset
            if diffs.max() > step:
                step = diffs.max()
                step_i, step_ch = divmod(int(diffs.argmax()), 2)
                step_i += offset

            # 50% overlap across reads, zero pad the outer half windows.
            for i in range(0, len(x), WINDOW):
                w = x[i : i + WINDOW]
                start = offset + i
                if np.max(np.mean(w * w, axis=0)) <= 1e-8:
                    if quiet_start is None:
                        quiet_start = start
                elif quiet_start is not None:
                    if start - quiet_start >= RATE:
                        quiet.append([quiet_start / RATE, start / RATE])
                    quiet_start = None
            half = WINDOW // 2
            before = tail[-half:] if offset else np.zeros((half, 2))
            pad = half + (-len(x)) % half if offset + len(x) == frames else 0
            y = np.concatenate((before, x, np.zeros((pad, 2))))
            for i in range(0, len(y) - WINDOW + 1, half):
                power = np.abs(np.fft.rfft(y[i : i + WINDOW] * HANN, axis=0)) ** 2
                spectrum += power.sum(axis=1)
            tail = np.concatenate((tail, x[-WINDOW - 1 :]))[-WINDOW - 1 :].copy()
            offset += len(x)
    if offset != frames:
        raise ValueError("File length changed while reading")
    if quiet_start is not None and frames - quiet_start >= RATE:
        quiet.append([quiet_start / RATE, frames / RATE])
    spectrum[[0, -1]] *= 0.5
    bands = np.add.reduceat(spectrum, [0, 25, 200, 800])
    norm = math.sqrt(total[0, 0] * total[1, 1])
    return {
        "path": path.as_posix(),
        "sha256": digest.hexdigest(),
        "frames": frames,
        "seconds": frames / RATE,
        "rail_samples_lr": rails.tolist(),
        "rms_dbfs_lr": [db(v) for v in np.sqrt(total.diagonal() / frames)],
        "correlation_lr": round(float(total[0, 1] / norm), 6) if norm else None,
        "energy_fraction_lr_sum": (bands / bands.sum()).tolist() if bands.sum() else None,
        "peak_dbfs": db(peak),
        "peak_frame": peak_i,
        "peak_channel": "LR"[peak_ch],
        "max_step_dbfs": db(step),
        "step_frame": step_i,
        "step_channel": "LR"[step_ch],
        "first_lr": first,
        "last_lr": tail[-1].tolist(),
        "trailing_zero_frames": frames - last_nonzero,
        "last_100ms_peak_dbfs": db(np.abs(tail[-WINDOW:]).max()),
        "last_100ms_max_step_dbfs": db(np.abs(np.diff(tail, axis=0)).max(initial=0)),
        "last_10ms_peak_dbfs": db(np.abs(tail[-480:]).max()),
        "quiet_seconds": quiet,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    rows = []
    for source in args.inputs:
        files = (
            sorted(p for p in source.iterdir() if p.suffix.lower() == ".wav") if source.is_dir() else [source]
        )
        if not files:
            parser.error(f"No WAVs in {source}")
        for path in files:
            try:
                rows.append(inspect(path))
            except (OSError, ValueError, struct.error) as error:
                rows.append({"path": path.as_posix(), "error": str(error)})
    result = {
        "format": "48000 Hz PCM24 stereo; nonfinite impossible in integer PCM",
        "band_edges_hz": [0, 250, 2000, 8000, 24000],
        "quiet": "Both channels <= -80 dBFS RMS for >=1 s, 100 ms blocks incl. final partial",
        "files": rows,
    }
    report = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            print(report, file=output)
    else:
        print(report)
    return int(any("error" in r or any(r["rail_samples_lr"]) or None in r["rms_dbfs_lr"] for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
