"""Local A/B excerpts from the two synthetic renders only. J precedes M."""
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly


def pair(name, start, seconds):
    clips = []
    for tag in 'JM':
        rate, raw = wavfile.read(f'artifacts/{tag}/{name}.wav')
        mono = raw[round(start*rate):round((start+seconds)*rate)].mean(axis=1)
        assert rate == 48000 and len(mono) == round(seconds*rate)
        clips.extend([resample_poly(mono / np.sqrt(np.mean(mono*mono)), 1, 2), np.zeros(4800)])
    out = np.concatenate(clips)
    wavfile.write(f'artifacts/pairs/{name}.wav', 24000, (out * 27000 / abs(out).max()).astype('int16'))


if __name__ == '__main__':
    Path('artifacts/pairs').mkdir(exist_ok=True)
    for key in (48, 60, 66):
        pair(key, 0, 1.8)
    pair('touch', 0, 4)
    pair('prism', 11, 4)
    pair('echo', 24, 4)
