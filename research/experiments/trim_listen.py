"""Open R32 listening check. A diagnostic only, not a blind presentation."""
import argparse
from pathlib import Path

import numpy as np
from scipy.io.wavfile import write

from research.framework import provenance, variant
from research.framework.native import Event
from research.framework.pcm import RATE
from research.framework.render import Batch, frame_at

# (seconds, MIDI key, hammer command, seconds held)
GESTURE = ((.08, 100, 60, .29), (.54, 100, 105, .22), (.92, 96, 80, .30),
           (1.32, 99, 75, .33), (1.71, 100, 76, .31), (2.15, 102, 77, .55),
           (2.77, 60, 81, 1.22), (2.77, 72, 76, 1.22), (2.77, 88, 84, 1.22),
           (2.77, 100, 96, 1.22), (3.35, 103, 96, .5), (3.77, 98, 88, .51))
WINDOWS = ((0, .49), (.54, .9), (.92, 1.29), (1.32, 1.66), (1.7, 2.1), (2.15, 2.72), (2.77, 4.8))


def events():
    sequence = []
    for start, key, velocity, hold in GESTURE:
        sequence.extend([Event.on(frame_at(start), key, velocity), Event.off(frame_at(start+hold), key)])
    sequence.extend([Event.cc(frame_at(2.70), 64, 89), Event.cc(frame_at(4.17), 64, 0)])
    return sorted(sequence, key=lambda e: e.frame)


def energy_ratio(a, b):
    return float(10 * np.log10(np.sum(a**2) / np.sum(b**2)))


def render(variants, out):
    out.mkdir(parents=True, exist_ok=False)
    samples, records = {}, {}
    for name in ("base", "log"):
        library = variant.verify(variants/name)
        batch = Batch(library)
        full_hash, stereo = batch.performance(4.4, events())
        x = stereo[:frame_at(4.8)]
        samples[name] = x
        target = out/f"aud-{name}.wav"
        write(target, RATE, x.astype("float32"))
        records[name] = dict(full_pcm24=full_hash, excerpt=provenance.digest(target),
                             render=batch.descriptor, engine=provenance.digest(library))
    delta = samples["log"] - samples["base"]
    windows = []
    for a, b in WINDOWS:
        span = slice(frame_at(a), frame_at(b))
        windows.append(dict(start=a, stop=b, change_db=energy_ratio(samples["log"][span], samples["base"][span])))
    result = dict(schema=1, source=provenance.digest(__file__), records=records, windows=windows,
                  error_db=energy_ratio(delta, samples["base"]), peak_delta=float(np.max(np.abs(delta))))
    provenance.write_new(out/"result.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variants", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    print(render(args.variants, args.out)["windows"])
