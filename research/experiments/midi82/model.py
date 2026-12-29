"""R82. Deterministic receipt timing model, no audio, MIDI or host clock reads."""

import csv
from math import ceil
from pathlib import Path
from random import Random

HZ = 10_000_000
OUTPUT = Path(__file__).resolve().parents[2] / "measurements/midi82/errors.csv"


def summarize(errors):
    values = sorted(errors)
    return [sum(values) / len(values), values[ceil(.95 * len(values)) - 1], values[-1]]


def simulate(rate, blocks, jitter_us):
    # The same ordered receipt times are used for every condition.
    arrivals, wobble = Random(8201), Random(8202)
    index = end = cutoff = receipt = 0
    max_skew = 0
    previous = None
    groups = {"all": [], "same": [], "cross": []}
    offsets = []
    for _ in range(8193):
        # 0.125 to 17.1 ms, plus a small non-grid phase increment.
        receipt += 10 * arrivals.choice((125, 500, 1250, 2500, 5000, 7500, 10000, 17100))
        receipt += arrivals.randrange(37)
        while cutoff < receipt:
            begin = end
            frames = blocks[index % len(blocks)]
            index += 1
            end += frames
            cutoff = round(end * HZ / rate) + wobble.randint(-10 * jitter_us, 10 * jitter_us)
            max_skew = max(max_skew, abs(cutoff * rate - end * HZ))
        # Integer reference, half a frame rounds up. Keep the last frame
        # available even for an event at the exact QPC cutoff.
        phase = frames * HZ - (cutoff - receipt) * rate
        offset = min(frames - 1, max(0, (phase + HZ // 2) // HZ))
        floating = frames - (cutoff - receipt) * (1. / HZ) * rate
        assert offset == int(min(frames - 1, max(0., floating + .5)))
        offsets.append(offset)
        if previous:
            last, old, new = previous
            gap = (receipt - last) * rate
            error = (abs((begin - old) * HZ - gap), abs((begin + offset - new) * HZ - gap))
            assert begin + offset >= new
            assert error[1] <= 2 * max_skew + 3 * HZ // 2
            groups["all"].append(error)
            groups["same" if begin == old else "cross"].append(error)
        previous = receipt, begin, begin + offset
    us = 1e6 / (rate * HZ)
    for group, errors in groups.items():
        old, new = zip(*errors)
        if group == "all" and jitter_us <= 250:
            assert sum(new) < sum(old)
        measures = [x * us for x in summarize(old) + summarize(new)]
        mean = sum(offsets) / len(offsets) * 1e6 / rate
        yield [rate, "/".join(map(str, blocks)), jitter_us, group, len(errors),
               sum(a < b for a, b in errors), *[f"{x:.4f}" for x in measures],
               f"{mean:.4f}" if group == "all" else "", f"{(2 * max_skew + 1.5 * HZ) * us:.4f}"]


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["rate_hz", "frames", "jitter_us", "group", "intervals", "worse",
                         "immediate_mean_us", "immediate_p95_us", "immediate_max_us",
                         "timed_mean_us", "timed_p95_us", "timed_max_us",
                         "extra_mean_us", "timed_bound_us"])
        for rate in (44100, 48000, 96000):
            for blocks in ((round(rate * .004),), (rate // 100,), (1024,),
                           tuple(round(rate * ms / 1000) for ms in (4, 8, 6, 10, 3))):
                for jitter in (0, 250, 1250):
                    writer.writerows(simulate(rate, blocks, jitter))


if __name__ == "__main__":
    main()
