"""R145: estimate the key return contribution from three release sequences."""
import csv

import numpy as np

from compare import Engine, Event, inputs, rms
from diagnose import RATE, energy, sample


def db(x):
    # Keep the original R145 floor and precision for levels.csv.
    return 20 * np.log10(max(x, 1e-12))


def levels(x):
    return db(rms(x)), db(np.sqrt(energy(x, 0, 300)))


def trial(engine, name, key, room, soft, velocity=80):
    cc = Event.cc
    start, off = sample(100), sample(300)
    seq = [cc(0, 67, soft), Event.on(start, key, velocity)]
    release = Event.off(off, key)

    def run(events):
        engine.set_parameters(room=room, resonance=1)
        engine.reset()
        x = engine.render(off + sample(400), seq + events).astype(float)
        if not np.isfinite(x).all() or np.max(abs(x)) >= .85:
            raise ArithmeticError((name, key, room, soft))
        return x

    # Order within the note-off sample is part of the intervention.
    a = run([release])
    b = run([cc(off, 66, 127), release, cc(off, 66, 0)])
    c = run([cc(off, 123, 0)])
    if not np.array_equal(a[:off], b[:off]) or not np.array_equal(b[:off], c[:off]):
        raise ValueError("A/B/C differ before note-off")
    immediate = (a - b) / .43
    landing = a - c - immediate
    row = dict(lib=name, key=key, v=velocity, room=room, soft=soft,
               k0=db(rms(landing[off:off + sample(35)])),
               k1=db(rms(landing[off + sample(36):off + sample(120)])))
    for letter, x in zip("ABCIKX", (a, b, c, immediate, landing, a - landing)):
        full, low = levels(x[off + sample(120):off + sample(300)])
        row[letter] = full
        row[letter + "low"] = low
    row["Cdiff"] = row["Clow"] - row["Alow"]
    row["Xdiff"] = row["Xlow"] - row["Alow"]
    return row


def main():
    out, (j, f) = inputs(__doc__)
    rows = []
    # Preserve the original library labels: u = unison129, f = felt143.
    for name, lib, keys in (("u", j, (60, 70, 71, 76, 84, 87, 88)),
                            ("f", f, (88, 89, 90, 91))):
        with Engine(lib, RATE, "avx2") as engine:
            for key in keys:
                for room in (0, 1):
                    for soft in (0, 127):
                        rows.append(trial(engine, name, key, room, soft))
    with (out / "levels.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
