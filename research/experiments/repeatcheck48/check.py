"""MAPS ENSTDkCl dev RE only. No inventory scan or playback."""
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "research/tools"))
import maps_study as m

KEYS = dict(P0=[21, 54, 69, 84, 93, 96], M0=[24, 27, 63, 66], F0=[45, 84, 102],
            P1=[57, 63, 72, 108], M1=[36, 81, 93, 96, 108], F1=[21, 30, 66, 72, 75, 105])
rows = []


def measure(tag, key):
    assert key % 3 == 0 and key in KEYS[tag]
    base = m.maps.ROOT / "key" / f"MAPS_ISOL_RE_{tag[0]}_S{tag[1]}_M{key}_ENSTDkCl"
    notes, cc = m.parse(base.with_suffix(".mid").read_bytes())
    on, off, pitch, v = np.array(notes).T
    assert set(pitch) == {key} and len(notes) == 15 and len(set(v)) == 1
    pedal = int(tag[1])
    assert all(max([(0, 0)] + [(s, a) for s, a in cc if s <= t])[1] == pedal*127
               for t in [*on, *off])
    up = min(s for s, a in cc if not a and s > off[-1])
    start, end, lab = np.loadtxt(base.with_suffix(".txt"), skiprows=1).T
    assert set(lab) == {key}
    r, x = wavfile.read(base.with_suffix(".wav"))
    assert x.shape[1] == 2 and r == 44100 and x.dtype == np.int16
    y = sosfiltfilt(butter(2, 20, fs=r, btype="highpass", output="sos"), x, axis=0)
    energy = np.r_[0, np.cumsum(np.mean(y*y, axis=1))]
    def power(t, a, b):
        l, h = [np.rint((t + j/1000)*r).astype(int) for j in (a, b)]
        return (energy[h]-energy[l]) / (h-l)

    # First six only. Even strike 6 is >290 ms before the next strike.
    t = on[:6]
    search = np.arange(-90, 91)
    grid = t[:, None] + search/1000
    def lag(w):
        peak = np.argmax(power(grid, 0, w) - power(grid, -w, 0), axis=1)
        return search[peak]
    short, peak, long = lag(5), lag(10), lag(20)
    def rise(t):
        return 10*np.log10(power(t, 5, 35)/power(t, -35, -5))
    fixed, local = rise(t + peak[0]/1000), rise(t + peak/1000)
    tail = 10*np.log10(power(off[:3], 90, 150)/power(off[:3], -70, -10))
    result = dict(tag=tag, key=key, v=v, on=on, off=off, txt=(end-off)*1000,
                  residual=(end-np.r_[on[1:], up])*1000, start=(start-on)*1000,
                  lag=peak[1:]-peak[0], lag5=short[1:]-short[0],
                  lag20=long[1:]-long[0], tail=tail,
                  fixed=fixed[1:], local=local[1:], first=peak[0], up=(up-off[-1])*1000)
    print(tag, key, np.unique(v), peak, tail.round(1))
    return result


for tag, keys in KEYS.items():
    for key in keys:
        rows.append(measure(tag, key))


def span(a):
    return np.round([np.min(a), np.median(a), np.max(a)], 4)


for ped in "01":
    group = [r for r in rows if r["tag"][1] == ped]
    for k in ("start", "txt", "tail") + (("up", "residual") if ped == "1" else ()):
        print(ped, k, span([r[k] for r in group]))
    for soft in (True, False):
        sub = [r for r in group if (r["tag"][0]=="P") == soft]
        print(ped, "P" if soft else "MF", len(sub))
        for k in ("lag5", "lag", "lag20", "fixed", "local", "tail"):
            print(k, span([np.median(r[k]) for r in sub]))
        print("local-fixed", span([np.median(r["local"]-r["fixed"]) for r in sub]))

ioi = np.array([np.diff(r["on"])*1000 for r in rows])
gap = np.array([(r["on"][1:] - r["off"][:-1])*1000 for r in rows])
print("IOI", ioi.min(axis=0).round(2), ioi.max(axis=0).round(2))
print("gap", gap.min(axis=0).round(2), gap.max(axis=0).round(2))
print("correlations", span([np.corrcoef(i, g)[0,1] for i, g in zip(ioi, gap)]))

print("unique pitches", len(set(r["key"] for r in rows)))
print("MIDI hold times ms", span([(r["off"] - r["on"])*1000 for r in rows]))
for a in rows:
    for b in rows:
        if a["key"] == b["key"] and a["tag"][1] < b["tag"][1]:
            print("pedal pair", a["key"], a["v"][0], b["v"][0],
                  "S1-S0 tail dB", round(np.median(b["tail"]-a["tail"]), 2))
