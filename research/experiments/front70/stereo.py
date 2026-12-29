"""Use the original row digests, without a new render or reference read."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from .measure import summarize


def review(source, version):
    path = Path(__file__).resolve().parents[2] / 'measurements' / 'front70'
    digest = path / ('G' if version == 'G' else '') / 'tones.json'
    original = json.loads(digest.read_bytes())
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != original['sha']:
        raise ValueError('Not the measured rows from R70')
    data = json.loads(raw)
    excluded = {(row['key'], row['velocity']) for row in data if row['stats'][0]['spread'] == 0}
    if excluded != {(46, 67), (58, 100)}:
        raise ValueError('Review the omitted takes')
    for group, velocity in [('main_100', 100), ('other_100', 100), ('main_67', 67)]:
        full = [r for r in data if r['velocity'] == velocity and 46 <= r['key'] <= 72 and
                (group != 'other_100' or r['key'] % 3 == 1)]
        if summarize(full) != original[group]:
            raise ValueError('Check unfiltered group')
        valid = [r for r in full if (r['key'], velocity) not in excluded]
        result = summarize(valid)
        print(version, group, result['n'], {k: result['mae'][k] for k in
              ('motion', 'spread', 'mono', 'side', 'balance')})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('F', type=Path)
    parser.add_argument('G', type=Path)
    args = parser.parse_args()
    review(args.F, 'F')
    review(args.G, 'G')
