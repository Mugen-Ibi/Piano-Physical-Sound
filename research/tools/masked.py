"""Control listening test with short, mono, matched-bandwidth clips and low noise on both sides."""
import argparse
import csv
import json
import secrets
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt

from acoustics import listening_dir


def test_clip(stereo, rng):
    # Remove DC and near-inaudible room rumble. The same filter is used on both sources.
    x = resample_poly(stereo.mean(axis=1), 1, 2)
    y = sosfiltfilt(butter(4, [45, 9600], fs=24000, btype="bandpass", output="sos"), x)
    y = y[:32400] / np.std(y[960:5280])
    # Limit the influence of different idle noise at the end of a held note.
    y[-1920:] *= np.linspace(1, 0, 1920)
    noise = sosfiltfilt(butter(1, 820, fs=24000, output="sos"), rng.normal(size=y.shape))
    out = y + 10**(-41/20)*noise/np.std(noise)
    out[:120] *= np.linspace(0, 1, 120)
    out[-240:] *= np.linspace(1, 0, 240)
    return out


def prepare(source, target):
    base = listening_dir(source)
    folder = listening_dir(target)
    answers = json.loads((base / "answer-key.json").read_text(encoding="utf-8"))
    if len(answers["trials"]) != 12:
        raise ValueError("expected 12 trials")
    keys = [f"trial-{i:02d}" for i in range(1, 13)]
    secrets.SystemRandom().shuffle(keys)
    folder.mkdir(exist_ok=False)
    seed = secrets.randbits(63)
    rng = np.random.default_rng(seed)
    positions = rng.permutation(["A", "B"] * 6)
    result = {}
    for index, name in enumerate(keys, 1):
        fs, x = wavfile.read(base / (name + ".wav"))
        if fs != 48000 or x.shape != (276000, 2) or x.dtype != np.int16:
            raise ValueError("expected acoustics.py A/B files")
        clips = [test_clip(segment, rng) for segment in (x[:120000], x[-120000:])]
        entry = answers["trials"][name].copy()
        if entry["recording"] != positions[index-1]:
            clips.reverse()
            entry["recording"] = {"A": "B", "B": "A"}[entry["recording"]]
        joined = np.concatenate([clips[0], np.zeros(12000), clips[1]])
        label = f"trial-{index:02d}"
        wavfile.write(folder/(label+".wav"), 24000,
                      np.rint(22000*joined/np.max(np.abs(joined))).astype(np.int16))
        result[label] = dict(entry, source=name)
    key = dict(run=answers["run"], seed=seed, balanced=True, trials=result)
    (folder / "answer-key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    with (folder/"responses.csv").open("x", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["trial", "recording", "a_naturalness", "b_naturalness", "comments"])
        for label in result:
            writer.writerow([label, "", "", "", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("target")
    args = parser.parse_args()
    prepare(args.source, args.target)
