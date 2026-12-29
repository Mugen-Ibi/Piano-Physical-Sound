"""R120. Compare pickup residuals at identical positions from two host builds."""
import argparse
from pathlib import Path
from statistics import median

from .entrances import level, positions, read


def compare(previous, proposed):
    for song, starts in positions().items():
        old, new = (dict(read(path, song, starts)) for path in (previous, proposed))
        for i in range(len(starts)):
            for tail in ("through", "immediate"):
                name = Path(song) / f"{i}-{tail}.f32"
                if (previous / name).read_bytes() != (proposed / name).read_bytes():
                    raise ValueError(f"control signal changed at {name}")
        labels = [key for key in old if key[1] > 0]
        for stop in (20, 500):
            a, b = ([data[k]["pickup"][0, stop]["error_rms"] for k in labels] for data in (old, new))
            inc = [k[1] for k, x, y in zip(labels, a, b, strict=True) if y > x]
            print(song, stop, "ms n", len(a), "smaller", sum(y < x for x, y in zip(a, b)),
                  "unchanged", sum(y == x for x, y in zip(a, b)), "larger", inc,
                  "median dBFS", level(median(a)), level(median(b)),
                  "max dBFS", level(max(a)), level(max(b)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("proposed", type=Path)
    args = parser.parse_args()
    compare(args.previous, args.proposed)
