"""Export a single 48 kHz 24-bit stereo listening copy, current first in every pair."""
import argparse
from pathlib import Path

import numpy as np
import soundfile as sf

from research.experiments.graze94.listen import paired
from research.experiments.level92.measure import RATE
from research.framework.native import Engine, Library


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base', 'trial', 'out'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with Engine(Library(args.base)) as a, Engine(Library(args.trial)) as b:
        samples, _ = paired((a, b))
    block = int(3.5*RATE)
    wav = np.zeros((block*8, 2))
    fade = np.linspace(1., 0., round(.05*RATE))[:, None]
    for i, name in enumerate(('low', 'high', 'triad', 'repeat')):
        for j, x in enumerate(samples[name]):
            pos = block*(2*i+j)
            wav[pos:pos+len(x)] = x
            wav[pos+len(x)-len(fade):pos+len(x)] *= fade
    with args.out.open('xb') as stream:
        sf.write(stream, wav, RATE, format='WAV', subtype='PCM_24')


if __name__ == '__main__':
    main()
