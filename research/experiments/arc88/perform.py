"""One local voicing study for the supplied concert score. See plan.md."""
import argparse
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "examples/moonlight-iii.piano"
CONCERT = "43f3cc8d8e60a68c5b2604ae4d39dcce4bc8d37512cd99a0220224cce09c5ed2"

# Two left-hand answers per diminished chord. Release and overlap are
# intentional. Take weight out of the middle of the hand on the way up.
ROLLS = {
    164: ((83, 60, 65, 73, 92), (78, 69, 74, 80)),
    166: ((86, 63, 68, 77, 95), (80, 71, 76, 84)),
}

# (velocity, displacement in ms, gate in percent of score duration).
# The rows are grouped by implied harmony, across the barline and tuplets.
# Start by taking time *after* the low G#, let the inner C# emerge a
# little later and keep momentum through the last unbroken climb.
CLIMB = (
    # G#2 through B#2
    (75, 4, 88), (67, 13, 77), (64, 11, 74), (60, 6, 80), (63, 0, 71),
    # C#3
    (71, -2, 94), (62, 6, 81), (64, 2, 78),
    # E3
    (69, -3, 92), (63, -1, 83), (62, -5, 87), (68, -9, 74),
    # G#3
    (76, -6, 98), (69, 3, 84), (66, 5, 88), (62, 2, 90), (64, -3, 80),
    # C#4
    (73, 1, 97), (64, 8, 90), (62, 5, 84),
    # E4
    (69, 2, 98), (65, 6, 92), (65, 2, 94), (70, -2, 87),
    # G#4
    (79, -4, 99), (76, 0, 97), (75, -1, 95), (74, -5, 96), (79, -8, 92),
    # C#5
    (85, -6, 102), (82, -1, 99), (85, 1, 98),
    # E5 to the upper G#
    (92, 0, 102), (93, 2, 102), (99, 3, 102), (103, 3, 102), (103, 3.7, 102),
)


def perform():
    raw = SOURCE.read_bytes()
    if sha256(raw).hexdigest() != CONCERT:
        raise ValueError("Expected the unmodified concert score at b53cfb1")
    lines = raw.decode("utf-8").splitlines(keepends=True)
    climb = iter(CLIMB)
    # Beat addresses refer to the played bars, including the repeat.
    # Leave the second landing on the next downbeat untouched.
    weights = {
        f"{measure + 63}:{start + i / 8:g}": velocity
        for measure, answers in ROLLS.items()
        for start, answer in zip((2.5, 4.5), answers, strict=True)
        for i, velocity in enumerate(answer)
    }
    for i, line in enumerate(lines):
        if not line.startswith("n "):
            continue
        row = line.split()
        if row[1] in weights and row[5] == "roll":
            row[4] = str(weights.pop(row[1]))
        elif row[1].startswith(("249:", "250:")) and row[5] == "ascent":
            velocity, shift, gate = next(climb)
            row[4], row[6], row[7] = str(velocity), str(shift), str(gate / 100)
        else:
            continue
        lines[i] = " ".join(row) + "\n"
    if weights or next(climb, None) is not None:
        raise ValueError("Unexpected roll or ascent length")
    return "".join(lines).encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    score = perform()
    with output.open("xb") as stream:
        stream.write(score)
    print(sha256(score).hexdigest())
