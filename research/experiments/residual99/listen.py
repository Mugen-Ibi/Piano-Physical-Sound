"""R99. Isolate the treble, then place it over slower bass attacks."""
import argparse
import json
from pathlib import Path
from secrets import SystemRandom

import numpy as np

from research.experiments.listening07.blind import RATE, pair, save
from research.experiments.level92.measure import sha
from research.framework.native import Engine, Event, Library

NAMES = ("soft", "hard", "repeated", "chords", "control")


def exercise(engine, name):
    engine.reset()
    events = []

    def note(t, k, v, gate):
        events.extend([Event.on(round(t*RATE), k, v), Event.off(round((t+gate)*RATE), k)])

    if name in ("soft", "hard"):
        velocity = 43 if name == "soft" else 103
        for i in range(12):
            note(.045 + i*.222, 97+i if velocity == 43 else 108-i, velocity, .169)
    elif name == "repeated":
        for i, key in enumerate((96, 101, 106)):
            for j in range(6):
                note(.045 + i*.907 + j*.121, key, (78, 87, 82, 100, 93, 111)[j], .08)
    elif name in ("chords", "control"):
        events.append(Event.cc(0, 64, 67))
        for i, key in enumerate((93, 96, 100, 105, 108, 105, 100, 96)):
            t = .045+i*.326
            top = key if name == "chords" else key-36
            note(t, top-36, 54, .247)
            note(t+.009, top-29, 37, .21)
            note(t+.016, top-12, 72, .192)
            note(t+.019, top, 95, .183)
        events.append(Event.cc(round(2.71*RATE), 64, 0))
    else:
        raise ValueError(name)
    return engine.render(round(RATE*3.18), sorted(events, key=lambda e: e.frame)).astype(float)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "trial", "out"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    answer = dict(libraries=[sha(args.base), sha(args.trial)], gains={})
    sounds = {}
    with Engine(Library(args.base)) as a, Engine(Library(args.trial)) as b:
        for name in NAMES:
            x, y = exercise(a, name), exercise(b, name)
            if np.array_equal(x, y) != (name == "control"):
                raise ValueError("Invalid negative control")
            sounds[name], answer["gains"][name] = pair(x, y)
    for seat in ("A", "B"):
        folder = args.out/seat
        folder.mkdir()
        order = [(name, index) for name in NAMES[:-1] for index in (0, 1)] + [("control", 0)]
        SystemRandom().shuffle(order)
        answer[seat] = order
        for i, (name, first) in enumerate(order, start=1):
            for j, side in enumerate("LR"):
                save(folder/f"{i}{side}.wav", sounds[name][j ^ first])
    (args.out/"answer.json").write_text(json.dumps(answer, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
