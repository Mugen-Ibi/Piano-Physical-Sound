"""Absolute onset and release power for the local radiation transition test."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

from research.framework.native import Engine, Event
from .collect import field

RATE = 48000
FILTER = butter(3, 20, 'highpass', fs=RATE, output='sos')
GROUPS = [(56, 65), (66, 68), (69, 75), (76, 80), (81, 88)]
NAMES = ['first8', 'attack', 'body', 'off30', 'off130', 'off12']


def render(engine, k, v, off, repeat):
    engine.reset()
    events = [Event.on(0, k, v), Event.off(48*off, k)]
    if repeat:
        events += [Event.cc(48*(off+3), 67, 127), Event.on(48*(off+12), k, 56),
                   Event.off(48*(off+95), k)]
    return engine.render(48*(off+310), events)


def level(x, start, end):
    part = x[:, 48*start:48*end]
    hann = np.hanning(part.shape[1])
    hz = np.fft.rfftfreq(len(hann), 1/RATE)
    # Same one-sided convention as V07 attack.spectra. No level matching.
    power = (abs(np.fft.rfft(part.transpose(0, 2, 1)*hann))**2).sum(axis=1)
    power /= len(hann) * np.sum(hann**2)
    total = field.db(power.sum(axis=1))
    air = field.db(power[:, (hz >= 3500) & (hz < 8500)].sum(axis=1))
    return np.stack([total, air, air-total], axis=-1)


def row(engines, k, v, off, repeat):
    raw = np.stack([render(e, k, v, off, repeat) for e in engines])
    if not np.isfinite(raw).all() or abs(raw).max() > .991:
        raise ValueError((k, v, 'invalid output'))
    if not 66 <= k <= 77 and not np.all(raw[2:] == raw[1]):
        raise ValueError((k, v, 'unexpected difference from H'))
    windows = [(0, 8), (3, 48), (40, 120), (off+30, off+120), (off+130, off+210), (off+12, off+20)]
    filtered = sosfiltfilt(FILTER, raw, axis=1)
    return np.stack([level(filtered, a, b) for a, b in windows], axis=1)


def sweep(engines, v, off, repeat):
    keys = np.arange(56, 109)
    # Dimensions are key, model, time window, power type.
    data = np.stack([row(engines, int(k), v, off, repeat) for k in keys])
    changes = data-data[:, :1]
    equal = int(np.count_nonzero((keys < 66) | (keys > 77)))
    result = dict(velocity=v, off_ms=off, repeat=repeat, equal_outside_66_77=equal, groups={})
    for low, high in GROUPS:
        subset = changes[(keys >= low) & (keys <= high)]
        release = subset[:, :, 3, 0]
        result['groups'][f'{low}-{high}'] = dict(
            mean=subset.mean(axis=0).round(5).tolist(),
            off30_max=release.max(axis=0).round(5).tolist(),
            off30_key=(low+release.argmax(axis=0)).tolist())
    if not repeat and off == 165:
        band = (keys >= 64) & (keys <= 80)
        jumps = abs(np.diff(data[band, :, :3, 0], axis=0))
        uneven = abs(np.diff(changes[band, :, :3, 0], axis=0))
        result.update(max_jump=jumps.max(axis=0).round(5).tolist(),
                      upper_key=(65+jumps.argmax(axis=0)).tolist(),
                      max_jump_in_change=uneven.max(axis=0).round(5).tolist(),
                      upper_key_in_change=(65+uneven.argmax(axis=0)).tolist())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path, nargs=4, metavar='dll')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with ExitStack() as stack:
        engines = [stack.enter_context(Engine(dll, RATE)) for dll in args.libraries]
        cases = [sweep(engines, v, off, repeat) for v, off, repeat in [
            (102, 165, False), (34, 165, False), (127, 165, False), (102, 30, False),
            (102, 70, True), (34, 70, True)]]
    result = dict(names=['base', 'boardH', 'boardI', 'boardJ'],
                  sha=[field.sha(dll) for dll in args.libraries], windows=NAMES,
                  columns=['total', '3500-8500', '3500-8500/total'], cases=cases)
    with args.output.open('x', encoding='utf8') as out:
        json.dump(result, out, allow_nan=False, separators=(',', ':'))
        out.write('\n')


if __name__ == '__main__':
    main()
