"""R118. Check a complete score, its exported MIDI, and two continuous WAV renders."""
import argparse
import json
from pathlib import Path
import wave

import numpy as np

from research.experiments.recital07 import second, ties, verify
from research.tools import moonlight as score, moonlight_review as review
from tests import moonlight_audit as audit

RATE = 48000
FRAMES = 19899454


def band(x):
    """Hann-weighted mean square, both channels, within 12 Hz of G#3."""
    h = np.hanning(len(x))
    energy = np.mean(abs(np.fft.rfft(x * h[:, None], axis=0))**2, axis=1)
    hz = np.fft.rfftfreq(len(x), 1/RATE)
    use = abs(hz - 440*2**(-13/12)) < 12
    return float(review.db(2 * energy[use].sum() / (len(x)*np.dot(h, h))))


def releases(old, new):
    def rest(events):
        return [e for e in events if e[1:3] != [0, 56]]

    def offs(events):
        return [t for t, kind, k, _ in events if (kind, k) == (0, 56)]

    assert rest(old) == rest(new)
    pairs = [(t, u) for t, u in zip(offs(old), offs(new), strict=True) if t != u]
    assert len(pairs) == 6
    for t, u in pairs:
        nxt = min(e[0] for e in new if e[0] >= t and e[1:3] == [1, 56])
        assert t < u and nxt-u > .025
        yield t, u, nxt


def recordings(paths, spans):
    for path in paths:
        with wave.open(str(path), "rb") as f:
            assert f.getnframes() == FRAMES

    def window(t, u):
        return [review.read(w, t, u) for w in paths]

    for t, u, nxt in spans:
        x, y = window(t+.1, u-.05)
        a, b = window(nxt, nxt+.08)
        assert band(y) > band(x)
        yield dict(old_off=t, new_off=u, next_on=nxt, gap_ms=1000*(nxt-u),
                   fundamental_db=band(y)-band(x), mix_db=review.level(y)-review.level(x),
                   next_db=review.level(b)-review.level(a),
                   residual_to_mix_db=review.level(y-x)-review.level(x))


def whole(paths, spans):
    rest_max, peak, power = 0., 0., 0.
    for i in range(0, FRAMES, RATE*8):
        end = min(FRAMES, i+RATE*8)
        x, y = (review.read(w, i/RATE, end/RATE) for w in paths)
        peak = max(peak, np.max(abs(y)))
        residual = abs(y-x)
        power += np.sum(residual**2)
        # Quantify any changes outside the six releases and their tails.
        for t, _, nxt in spans:
            lo, hi = round(t*RATE), round((nxt+6)*RATE)
            if i < hi and end > lo:
                residual[max(0,lo-i):hi-i] = 0
        rest_max = max(rest_max, np.max(residual))
    assert peak < 1 - 2**-23
    return dict(peak_dbfs=20*np.log10(peak), residual_dbfs=review.db(power/(FRAMES*2)),
                outside_lsb=rest_max*2**23)


def check(a):
    old = second.perform(a.kern, concert=True)
    rows, clock = ties.perform(a.kern)
    assert a.before.read_text(encoding="utf8") == score.serialize(*old)
    assert a.held.read_text(encoding="utf8") == score.serialize(rows, clock)
    comparison = audit.audit(audit.read_mxl(a.mxl), audit.read_piano(a.held))
    assert not comparison["issue_count"] and comparison["performance_attacks"] == 6532
    inputs = (a.before, a.held, a.held.with_suffix(".mid"))
    before, held, midi = (verify.stream(a.exe, p) for p in inputs)
    assert len(before) == len(held) == len(midi) == 32897
    assert [e[1:] for e in held] == [e[1:] for e in midi]
    error = max(abs(e[0]-f[0]) for e, f in zip(held, midi, strict=True))
    assert error < .0001
    spans = list(releases(before, held))
    waves = [p.with_suffix(".wav") for p in inputs[:2]]
    return dict(attacks=comparison["performance_attacks"], events=len(held), midi_ms=error*1000,
                hands=verify.hands([n for _, bar in rows for n in bar], clock, held),
                ties=list(recordings(waves, spans)), whole=whole(waves, spans),
                sha256={p.name: review.digest(p) for p in (*inputs, *waves)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("exe", "kern", "mxl", "before", "held"):
        parser.add_argument(name, type=Path)
    print(json.dumps(check(parser.parse_args()), indent=2))
