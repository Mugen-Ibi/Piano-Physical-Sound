"""Run the historical B1, grand and MAPS development analyses. No downloads."""
import argparse
from pathlib import Path
import sys

from research.framework.render import Batch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'research/tools'))
import field_study as field
import maps_study as maps


def sources(path):
    # Permit recordings outside this worktree. Output stays in the research tree.
    field.ROOT = path.resolve(strict=True)
    field.acoustics.CACHE = field.ROOT / 'build/reference'
    maps.maps.ROOT = field.ROOT / 'build-rd-ref/maps'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--sources', type=Path, default=ROOT)
    parser.add_argument('--groups', nargs='+', choices=['dev', 'b1', 'maps'], default=['dev', 'b1', 'maps'])
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    sources(args.sources)
    memory = Batch(args.library)
    for split in args.groups:
        out = args.output / split
        if split == 'maps':
            maps.run(args.library, 'dev', out, args.workers, memory=memory)
        else:
            field.run(args.library, split, out, args.workers, memory=memory)


if __name__ == '__main__':
    main()
