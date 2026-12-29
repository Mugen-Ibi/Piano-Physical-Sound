"""R69. Synthetic single notes only. Prepare level-matched private comparisons."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from research.experiments.listening07.blind import RATE, pair, save
from research.experiments.voicing07.collect import Batch


def main(libraries, output):
    output.mkdir(parents=True, exist_ok=False)
    models = [Batch(libraries/f'{name}.dll') for name in 'JI']
    summary = {}
    for key, velocity in [(36, 102), (48, 102), (60, 102), (66, 102), (48, 34), (60, 67), (74, 102)]:
        clips, gain = pair(*(model.tone(key, velocity, 1.6)[1] for model in models))
        data = np.concatenate((clips[0], np.zeros((RATE//4, 2)), clips[1]))
        name = f'{key}-{velocity}'
        digest = save(output/f'{name}.wav', data)
        mono = resample_poly(data.mean(axis=1), 1, 2)
        assert abs(mono).max() < 1
        wavfile.write(output/f'{name}-mono.wav', RATE//2, np.rint(32767*mono).astype('<i2'))
        summary[name] = dict(gain=gain, sha256=digest)
    (output/'levels.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path)
    parser.add_argument('output', type=Path)
    main(**vars(parser.parse_args()))
