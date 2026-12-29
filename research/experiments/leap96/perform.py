"""Give six right-hand octave descents time to travel. Use only the supplied concert score."""
import argparse
from hashlib import sha256
from pathlib import Path

from research.experiments.arc88.perform import CONCERT, SOURCE

TARGETS = {41: (2.75, 2.80), 42: (2.58, 2.64), 105: (2.75, 2.80),
           106: (2.58, 2.64), 199: (2.75, 2.80), 200: (2.58, 2.64)}


def transfer():
    raw = SOURCE.read_bytes()
    if sha256(raw).hexdigest() != CONCERT:
        raise ValueError('Expected reading D')
    qpm, edits = {}, set()
    for line in raw.decode('utf8').splitlines(keepends=True):
        cells = line.split()
        if line.startswith('tempo '):
            qpm[cells[1]] = float(cells[2])
        if line.startswith('n '):
            _, start, _, length, _, role, delay, _ = cells
            bar, beat = start.split(':')
            bar = int(bar)
            if bar in TARGETS and beat == '1' and role in ('inner', 'cantus'):
                if float(length) != 2 or (bar, role) in edits:
                    raise ValueError(line)
                edits.add((bar, role))
                end = TARGETS[bar][role == 'cantus']
                # The file format applies delay to both ends of the note.
                release_beat = end - float(delay)*qpm[f'{bar}:2']/60000
                line = line.rsplit(' ', 1)[0]+f' {(release_beat-1)/2:.8f}\n'
        yield line
    if len(edits) != 12:
        raise ValueError('Expected exactly six octave pairs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    result = ''.join(transfer()).encode('utf8')
    with args.dest.open('xb') as f:
        f.write(result)
    print(sha256(result).hexdigest())
