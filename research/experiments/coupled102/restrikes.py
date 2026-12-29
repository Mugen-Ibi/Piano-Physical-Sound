"""R102. Verify inactive region and test shifted restrikes across the transition."""
import argparse
import numpy as np

from research.framework.native import Engine, Event, Library


def probes(rate, low, high):
    result = [Event.cc(0, 64, 127)]
    for n in range(3):
        for first in range(low, high+1, 8):
            t = round(rate * (n * .54 + (first-low) * .0087))
            result.append(Event.cc(t, 67, (0, 64, 127)[n]))
            for key in range(first, min(high + 1, first + 8)):
                for i, jump in enumerate((0, .00125, .018, .074)):
                    velocity = 12 + (key * 31 + n * 11 + i * 47) % 116
                    onset = t + round(rate * jump)
                    result.append(Event.on(onset, key, velocity))
                    result.append(Event.off(onset + round(rate*.001), key))
    result.extend([Event.cc(int(rate*.72), 66, 127), Event.cc(int(rate*1.46), 66, 0),
                   Event.cc(int(rate*1.69), 64, 59), Event.cc(int(rate*1.81), 64, 0)])
    return sorted(result, key=lambda event: event.frame)


def split(piano, full, events):
    piano.reset()
    chunks = []
    sizes = [17, 127, 241, 64, 997, 480]
    offset = 0
    i = 0
    while offset < full:
        end = min(full, offset+sizes[len(chunks) % len(sizes)])
        part = []
        while i < len(events) and events[i].frame < end:
            e = events[i]
            part.append(Event(e.frame-offset, e.kind, e.number, e.value))
            i += 1
        chunks.append(piano.render(end-offset, part))
        offset = end
    return np.concatenate(chunks)


def check(base, trial):
    old, new = Library(base), Library(trial)
    for rate in (44100, 48000, 96000):
        reference = {}
        for backend in old.backends():
            if backend == 'auto':
                continue
            with Engine(old, rate, backend) as a, Engine(new, rate, backend) as b:
                for region in [(21, 76), (73, 108)]:
                    a.reset()
                    b.reset()
                    events = probes(rate, *region)
                    x, y = (p.render(2*rate, events) for p in (a, b))
                    z = split(b, len(x), events)
                    if not np.isfinite(y).all() or abs(y).max() > .991:
                        raise ArithmeticError("bad sample")
                    if (x.tobytes() == y.tobytes()) != (region[1] == 76):
                        raise ValueError("wrong region")
                    if y.tobytes() != z.tobytes():
                        raise ValueError("partition drift")
                    if region in reference:
                        levels = []
                        for previous, current in zip(reference[region], (x, y)):
                            diff = current.astype(float) - previous
                            levels.append(10*np.log10(1.e-20 + (diff**2).sum() / (previous.astype(float)**2).sum()))
                        print("backends relative dB old/trial", *map(float, levels))
                    else:
                        reference[region] = x, y
                    print(rate, backend, *region, len(events),
                          "peak/delta", round(float(abs(y).max()), 6), round(float(abs(y-x).max()), 6))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("trial")
    check(**vars(parser.parse_args()))
