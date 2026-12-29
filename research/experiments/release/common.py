"""Shared, development-only MAPS key cohort and first-onset alignment for R37."""

from collections import Counter
from pathlib import Path
import sys

import numpy as np
from scipy.signal import butter, sosfiltfilt

from research.framework import provenance as ledger

sys.path.insert(0, str(ledger.ROOT / "research/tools"))
import maps_study as m

REFERENCE = m.maps.ROOT / "key"
BASELINE = ledger.ROOT / "out/rd07/mapsdevr32"
TIMELINE = {"NO": 90, "ST": 90, "RE": 28}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def destination(argv):
    if not __debug__:
        raise RuntimeError("R37 requires active assertions in the archived estimators")
    if len(argv) != 2:
        raise SystemExit(f"Usage: python {Path(argv[0]).name} EXPERIMENT_DIRECTORY")
    return Path(argv[1])


def identify(path):
    match = m.maps.KEY.fullmatch(path.name)
    require(match and match[5] == "wav" and match[1] in TIMELINE, "Not a MAPS isolated key recording")
    key = int(match[4])
    require(
        21 <= key <= 108 and key % 3 == 0 and m.partition([key]) == "dev",
        "Only development keys are available to R37",
    )
    return match


def cohort():
    paths = sorted(BASELINE.glob("MAPS_ISOL_*.wav"))
    # Check all filenames before reading even the first reference MIDI.
    validate = Counter(identify(path)[1] for path in paths)
    require(validate == TIMELINE, "Incomplete R37 development cohort")
    return paths


def event(path):
    match = identify(path)
    key = int(match[4])
    midi = (REFERENCE / path.with_suffix(".mid").name).read_bytes()
    notes, pedal = m.parse(midi)
    require(
        {n[2] for n in notes} == {key} and len(notes) == (15 if match[1] == "RE" else 1),
        "Unexpected keys or number of notes",
    )
    p = m.Performance("key", path.stem, match[1], "dev", notes, pedal, {})
    require(p.pressed == bool(int(match[3])), "MIDI disagrees with recorded pedal state")
    return match, key, midi, p


def highpass(rate, x):
    require(x.ndim == 2 and x.shape[1] == 2 and np.isfinite(x).all(), "Expected finite stereo channels")
    return sosfiltfilt(butter(3, 20, fs=rate, btype="high", output="sos"), x, axis=0)


def first_offset(y, rate, start, *, background_end):
    """2 ms bins. R37a and R37b/c use different pre-strike noise windows."""
    z = m.slices(rate, y, start - 0.1, start + 0.24)
    width = round(rate * 0.002)
    energy = (z[: len(z) // width * width] ** 2).reshape(-1, width * 2).mean(1)
    noise = m.power(m.slices(rate, y, 0.11, background_end))
    indices = np.flatnonzero(energy > max(0.004 * energy.max(), 10 * noise))
    return -0.1 + indices[0] * width / rate if len(indices) else 0.0


def record(path, data):
    ledger.write_new(path, data)
