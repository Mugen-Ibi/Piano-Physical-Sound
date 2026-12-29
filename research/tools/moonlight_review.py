"""Controlled listening set for Atelier's Op. 27/2 finale. NumPy, SciPy, Python 3.10+.

The four main renders cross two builds with two performances. Always take
clips from uninterrupted renders, including preceding pedal and room state.
See docs/moonlight.md for cue numbers, measurement windows and limitations.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import wave

import numpy as np
from scipy.signal import sosfilt

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from moonlight_audit import read_piano, tempo_map

RATE = 48000
# Printed measures, first pass, stop exclusive. m.188 spans 16 quarters.
CLIPS = [(1, 5), (9, 14), (21, 25), (49, 53), (76, 80), (95, 101),
         (164, 168), (182, 186), (188, 189), (189, 191), (197, 202)]
VOICE = [(21, 25), (43, 47), (49, 53), (57, 61), (76, 80), (80, 84),
         (95, 101), (117, 121), (144, 148), (168, 172), (191, 195)]
# Roll bars with sf + damper marks on the fourth beat, verified independently
# by moonlight_audit.py. Numbers include the exposition repeat.
CATCHES = (2, 4, 6, 7, 8, 16, 18, 66, 68, 70, 71, 72, 80, 82, 130, 132, 133,
           134, 167, 169, 171, 172, 173, 224, 226)
ARC = [(1, 9), (9, 14), (21, 25), (33, 43), (43, 49), (49, 53), (57, 61),
       (72, 76), (76, 80), (84, 88), (95, 101), (101, 103), (103, 111),
       (117, 121), (144, 148), (160, 164), (164, 166), (166, 168), (168, 172),
       (172, 178), (178, 182), (182, 184), (184, 186), (186, 188), (188, 189),
       (189, 191), (191, 197), (197, 200), (200, 202)]
MELODY = {"cantus", "tenor", "ornament"}
# K weighting at 48 kHz. No gating or loudness normalization.
K = [[1.53512485958697, -2.69169618940638, 1.19839281085285, 1, -1.69065929318241, .73248077421585],
     [1, -2, 1, 1, -1.99004745483398, .99007225036621]]


def beat(m):
    return 4 * (m - 1 + (63 if m > 65 else 0)) + (12 if m > 188 else 0)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1048576):
            h.update(block)
    return h.hexdigest()


def db(power):
    return 10 * np.log10(np.maximum(power, 1e-18))


def level(x):
    return db(np.mean(x*x))


def read(wav, start, end):
    """Decode a stereo WAV slice as signed, normalized 24-bit PCM."""
    a, b = round(start * RATE), round(end * RATE)
    with wave.open(str(wav), "rb") as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (RATE, 2, 3):
            raise ValueError(f"Expected stereo 48 kHz 24 bit PCM in {wav}")
        f.setpos(a)
        raw = f.readframes(b-a)
    if len(raw) != (b-a)*6:
        raise ValueError(f"Short render in {wav}")
    v = np.frombuffer(raw, 'u1').reshape(-1, 3).astype(np.int32)
    x = (v[:, 0] << 8) | (v[:, 1] << 16) | (v[:, 2] << 24)
    return x.reshape(-1, 2) / 2**31


def spectrum(x):
    """Sum powers across channels, then normalize within each window."""
    power = (abs(np.fft.rfft(x * np.hanning(len(x))[:, None], axis=0))**2).sum(axis=1)
    if not power.sum():
        raise ValueError("Silent measurement window")
    return np.fft.rfftfreq(len(x), 1/RATE), power/power.sum()


class Take:
    def __init__(self, path):
        self.path = path
        self.lines = path.read_text(encoding="utf-8-sig").splitlines()
        self.clock = tempo_map(path)
        self.notes = read_piano(path)
        self.written = Counter((n.pos, n.pitch, n.length) for n in self.notes)
        self.trill = sorted([n for n in self.notes if n.source == "ornament" and
                             beat(188) <= n.pos < beat(188)+4], key=lambda n: n.pos)

    def time(self, n):
        return self.clock(n.pos) + n.shift * .001

    def bar(self, m):
        return self.clock(beat(m))

    def velocity(self, n):
        return int(self.lines[n.line-1].split()[4])

    def control(self, path, change):
        lines = self.lines.copy()
        for n in self.notes:
            f = lines[n.line-1].split()
            if change in ("line", "rest"):
                melody = n.source in MELODY
                if melody != (change == "line"):
                    lines[n.line-1] = ""
            if change == "lighter" and beat(178) <= n.pos < beat(188) and n.pitch >= 76:
                v = self.velocity(n)
                if v > 83:
                    f[4] = str(round(83 + .6*(v-83)))
                    lines[n.line-1] = " ".join(f)
        for n in self.trill:
            f = self.lines[n.line-1].split()
            if change == "rebalance":
                f[4] = str(self.velocity(n) + (-5 if n.pitch == 81 else 5))
            elif change == "even":
                f[6] = "0"
            else:
                continue
            lines[n.line-1] = " ".join(f)
        if change in ("pedal", "soft"):
            lines = [s for s in lines if not s.startswith((change+" ", "sweep "+change+" "))]
        path.write_text("\n".join(lines)+"\n", encoding="utf-8", newline="\n")
        return Take(path)


def adagio(wav, t):
    # Both octaves are still held at the end of this fixed interval in
    # both scores. Never include the attack of the following octave.
    x = read(wav, t, t+2.8)
    high, centroid = [], []
    for i in range(26):
        a = i*(RATE//10)
        f, w = spectrum(x[a:a+round(.22*RATE)])
        w[(f < 30) | (f > 3300)] = 0
        w /= w.sum()
        high.append(db(w[(f >= 800) & (f < 1500)].sum()))
        centroid.append(f @ w)
    return dict(attack_dbfs=level(x[:RATE//5]), late_dbfs=level(x[-RATE//5:]),
                upper_db_early=np.mean(high[7:11]), upper_db_late=np.mean(high[17:21]),
                centroid_sd_hz=np.std(centroid[1:]))


def analyze(take, wav, anchors):
    # Select positions on the original interpretation once. A touch moved
    # below the velocity threshold still belongs in all four comparisons.
    attacks = []
    for n in take.notes:
        if (n.pos, n.pitch) in anchors:
            t = take.time(n)
            x = read(wav, t+.003, t+.048)
            f, w = spectrum(x)
            attacks.append([level(x), db(w[(f >= 1600) & (f < 3600)].sum()),
                            db(w[f >= 3500].sum())])
    if len(attacks) != 26 or [n.pitch for n in take.trill] != [81, 83]*17+[81]:
        raise ValueError("Unexpected coda events")
    times = [take.time(n) for n in take.trill]
    energy = []
    for n, t in zip(take.trill, times, strict=True):
        x = read(wav, t+.006, t+.048)
        f, w = spectrum(x)
        fundamental = 440 * 2**((n.pitch-69)/12)
        energy.append(level(x) + db(w[abs(f-fundamental) < 52].sum()))
    a, b = np.array(energy[::2]), np.array(energy[1::2])
    advantage = a[1:-1] - .5*(b[:-1]+b[1:])
    dt = np.diff(times)*1000
    return dict(attack_db=np.mean(attacks, axis=0).tolist(),
                trill_ioi_ms=[dt.min(), dt.max()], trill_A_minus_B_db=advantage.mean(),
                trill_A_by_pair_db=advantage.tolist(),
                adagio=[adagio(wav, take.bar(m)-.006) for m in (189, 190)])


def movement(wav, score):
    frames = round((score.bar(202)+4)*RATE)
    with wave.open(str(wav), "rb") as f:
        length = f.getnframes()
    if abs(length-frames) > 1:
        raise ValueError("Duration differs from score plus 4 s")
    peak, total = 0, 0
    for a in range(0, length, 10*RATE):
        x = read(wav, a/RATE, min(a+10*RATE, length)/RATE)
        peak = max(peak, np.max(abs(x)))
        total += (x*x).sum()
    return dict(frames=length, peak_dbfs=db(peak*peak), rms_dbfs=db(total/(length*2)),
                sha256=digest(wav))


def weighted(take, wav, m, n):
    start, end = take.bar(m), take.bar(n)
    a = max(0, start-.1)
    return level(sosfilt(K, read(wav, a, end), axis=0)[round((start-a)*RATE):])


def arc(take, wav):
    return {f"{m}-{n-1}": weighted(take, wav, m, n) for m, n in ARC}


def balance(take, line, rest, plain, full):
    def difference(x, y, m, n):
        return weighted(take, x, m, n) - weighted(take, y, m, n)

    return {f"{m}-{n-1}": [difference(line, rest, m, n), difference(full, plain, m, n)]
            for m, n in VOICE}


def catches(take, plain, full):
    # Compare the last sixteenth of the catch to the first of the next
    # bar. Keep the full pedal history in both uninterrupted renders.
    def sample(wav, end):
        a, b, c = (take.clock(end+q) for q in (-.25, 0, .25))
        return [level(read(wav, a, b)), level(read(wav, b, c))]

    return {name: np.mean([sample(wav, bar*4) for bar in CATCHES], axis=0).tolist()
            for name, wav in (("no_CC64", plain), ("full", full))}


def assemble(dest, takes):
    """Make an A/B/C reel at unchanged gain with short fades between takes."""
    starts = {}
    with wave.open(str(dest), "wb") as f:
        f.setparams((2, 3, RATE, 0, "NONE", "not compressed"))
        for m, n in CLIPS:
            cue = []
            for take, path in takes:
                start = max(0, take.bar(m)-.08)
                end = take.bar(n) + (1 if n == 202 else -.035)
                x = read(path, start, end)
                if start > 0:
                    x[:720] *= np.linspace(0, 1, 720)[:, None]
                x[-1920:] *= np.linspace(1, 0, 1920)[:, None]
                cue.append(f.tell() / RATE)
                raw = np.rint(x * 2**23).astype("<i4")
                f.writeframesraw(raw.view("u1").reshape(-1, 4)[:, :3].tobytes())
                f.writeframesraw(bytes(6*RATE//2))
            starts[f"{m}-{n-1}"] = cue
            f.writeframesraw(bytes(6*RATE//2))
    return starts


def rounded(x):
    if isinstance(x, (float, np.floating)):
        return round(float(x), 5)
    if isinstance(x, list):
        return [rounded(v) for v in x]
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return x


def review(old_cli, new_cli, old_score, new_score, directory, jobs, controls):
    before, after = Take(old_score), Take(new_score)
    if len(before.notes) != 6532 or before.written != after.written:
        raise ValueError("The written positions, pitches and durations must all agree")
    anchors = {(n.pos, n.pitch) for n in before.notes if beat(178) <= n.pos < beat(188)
               and n.pitch >= 76 and before.velocity(n) >= 96}
    if len(anchors) != 26:
        raise ValueError("Use the unmodified 0.5.0 score as the baseline")
    directory.mkdir(parents=True, exist_ok=False)
    # The two scores often live in separate release folders. Give each
    # invocation only files inside the fresh working directory of the CLI.
    for take, name in ((before, "original"), (after, "revised")):
        take.path = shutil.copyfile(take.path, directory / (name + ".piano"))
    pairs = {"original": (old_cli, before), "engine": (new_cli, before),
             "performance": (old_cli, after), "revised": (new_cli, after)}

    def path(label):
        return directory / (label+".wav")

    renders = pairs.copy()
    options = {}
    if controls:
        def line_notes(take):
            return Counter((n.pos, n.pitch) for n in take.notes if n.source in MELODY and
                           any(beat(m) <= n.pos < beat(end) for m, end in VOICE))

        if line_notes(before) != line_notes(after):
            raise ValueError("Different melody membership in voice comparison")
        options = {"original-dry": ["--room", "0"], "original-plate0": ["--plate", "0"],
                   "revised-hall": ["--room", "155"]}
        for name in options:
            renders[name] = pairs[name.split("-")[0]]
        for label in ("original", "engine", "revised"):
            exe, take = pairs[label]
            changes = ["line", "rest", "pedal"]
            if label == "original":
                changes.extend(["soft", "lighter", "rebalance", "even"])
            for change in changes:
                name = label+"-"+change
                renders[name] = exe, take.control(directory / (name+".piano"), change)

    def render(name):
        exe, take = renders[name]
        subprocess.run([exe.resolve(), "render", take.path.name, path(name).name,
                        *options.get(name, [])], check=True, cwd=directory)

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(render, renders))
    summary = {
        "cli_sha256": [digest(old_cli), digest(new_cli)],
        "score_sha256": [digest(old_score), digest(new_score)],
        "matching_written_events": len(before.notes),
        "attack_db_fields": ["rms_dbfs", "1600-3600_Hz_fraction_db", "3500_Hz_up_fraction_db"],
        "attack_windows": len(anchors),
        "main": {name: {**movement(path(name), take), **analyze(take, path(name), anchors)}
                 for name, (_, take) in pairs.items()},
        "section_k_weighted_db": {name: arc(take, path(name)) for name, (_, take) in pairs.items()},
        "clip_order": ["original", "engine", "revised"],
    }
    if controls:
        summary["balance_fields_db"] = ["line minus rest", "full minus no CC64"]
        summary["balance"] = {
            label: balance(pairs[label][1], path(label+"-line"), path(label+"-rest"),
                           path(label+"-pedal"), path(label))
            for label in ("original", "engine", "revised")}
        summary["sf_fields_dbfs"] = ["last sixteenth", "next first sixteenth"]
        summary["sf_rms_dbfs"] = {
            label: catches(pairs[label][1], path(label+"-pedal"), path(label))
            for label in ("original", "engine", "revised")}
        summary["options"] = options
        summary["controls"] = {
            name: analyze(take, path(name), anchors) for name, (_, take) in renders.items()
            if name in options or name in ("original-pedal", "original-soft", "original-lighter",
                                           "original-rebalance", "original-even")}
    out = directory / "moonlight-iii-comparison.wav"
    summary["clip_times_s"] = assemble(out, [(pairs[k][1], path(k)) for k in summary["clip_order"]])
    summary["comparison_sha256"] = digest(out)
    (directory / "review.json").write_text(json.dumps(rounded(summary), indent=2)+"\n",
                                            encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old_cli", "new_cli", "old_score", "new_score", "directory"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--controls", action="store_true",
                        help="also isolate voicing, pedal, forte touch and trill effects (20 renders in total)")
    review(**vars(parser.parse_args()))
