"""Hold the tied G#3 under the moving inner voice in the Durand finale."""
import argparse
from pathlib import Path

from research.experiments.recital07 import play, second
from research.tools import moonlight as score


def perform(source):
    rows, clock = second.perform(source, concert=True)
    notes = [n for _, bar in rows for n in bar]
    # Printed bars 9 and 11 occur twice. The left thumb would have to
    # reach a thirteenth semitone on beat two of each following bar.
    starts = (9, 11, 111, 113)
    bass = [n for n in notes if n.m in starts and n.role == "foundation"]
    thumbs = [n for n in notes if n.m - 1 in starts and n.role == "counter" and n.q == 1]
    assert len(bass) == len(thumbs) == 6
    for low, inner in zip(bass, thumbs, strict=True):
        assert low.hand == inner.hand == "L" and (low.key, inner.key) == (56, 69)
        assert low.dur in (7.5, 8) and inner.dur == .5 and low.beat + low.dur == inner.beat + 3
        # Transfer after voicing so the attack still belongs to the counterpoint.
        inner.hand = "R"
        low.gate = .98
    play.fingers(notes, clock)
    assert all(n.gate == .98 for n in bass)
    return rows, clock


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kern", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = score.serialize(*perform(args.kern))
    with args.output.open("x", encoding="utf8", newline="\n") as dest:
        dest.write(data)
