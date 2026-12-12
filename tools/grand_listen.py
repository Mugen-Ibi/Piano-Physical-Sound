"""Prepare 12 anonymous stereo A/B pairs locally, never for redistribution."""
import argparse
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt

FS = 48000
KEYS = [22, 28, 34, 40, 46, 52, 58, 64, 70, 79, 85, 97]


def take(path):
    rate, data = wavfile.read(path)
    if data.ndim != 2 or data.shape[1] != 2:
        raise ValueError("need stereo")
    x = resample_poly(data.astype(float), FS, rate, axis=0)
    x = sosfiltfilt(butter(3, 20, btype="highpass", fs=FS, output="sos"), x, axis=0)
    peak = abs(x).max()
    if not np.isfinite(peak) or peak <= 0:
        raise ValueError("bad recording")
    onset = np.argmax(abs(x).max(axis=1) >= .12*peak)
    # Retain a small part of the attack preceding the onset detector.
    x = np.pad(x, ((960, 0), (0, 0)))[onset:onset+int(2.5*FS)]
    if len(x) != 120000:
        raise ValueError("too short")
    x[:240] *= np.linspace(0, 1, 240)[:, None]
    x[-7200:] *= np.linspace(1, 0, 7200)[:, None]
    return x/np.sqrt(np.mean(x*x))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('exe', type=Path)
    ap.add_argument('destination', type=Path)
    ap.add_argument('--ref', type=Path, default=Path('build-grand/ref/plath'))
    args = ap.parse_args()
    out = args.destination
    exe = args.exe.resolve(strict=True)
    order = KEYS.copy()
    positions = list('AB'*6)
    rand = secrets.SystemRandom()
    rand.shuffle(order)
    rand.shuffle(positions)
    trials = {}
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        for i, (k, side) in enumerate(zip(order, positions, strict=True), 1):
            wav = Path(tmp)/f"{k}.wav"
            subprocess.run([exe, 'tone', str(k), '102', '3', wav.name], check=True, cwd=tmp,
                           stdout=subprocess.DEVNULL)
            real, model = take(args.ref/f'{k}-f.wav'), take(wav)
            a, b = (real, model) if side == 'A' else (model, real)
            y = np.vstack([a, np.zeros((36000, 2)), b])
            name = f'trial-{i:02}'
            trials[name] = {'midi': k, 'recording': side}
            wavfile.write(out/(name+'.wav'), FS, np.rint(29500*y/abs(y).max()).astype('<i2'))
    (out/'answer-key.json').write_text(json.dumps({'trials': trials}, indent=2)+'\n', encoding='utf8')
    shutil.copyfile(Path(__file__).with_name('audition.html'), out/'index.html')


if __name__ == '__main__':
    main()
