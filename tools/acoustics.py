"""Compare held notes against University of Iowa MIS recordings. For testing only."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import struct
import subprocess
from urllib.request import Request, urlopen

import numpy as np
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "build" / "reference"
DATA = ROOT / "measurements"
BASE_URL = "https://theremin.music.uiowa.edu/sound%20files/MIS/Piano_Other/piano/"
LIMIT = 7 * 44100 * 4 + 512
VELOCITIES = {"pp": 32, "mf": 76, "ff": 116}
KEYS = [21, 23, 24, 33, 36, 45, 48, 57, 60, 69, 72, 81, 84, 93, 96, 105, 108]
VALIDATION_KEYS = list(range(29, 102, 12))  # F1..F7
TEST_KEYS = [base + step for base in range(24, 97, 12) for step in (2, 7)]  # D1..7, G1..7
RESERVE_KEYS = [base + step for base in range(24, 97, 12) for step in (4, 11)]  # E1..7, B1..7
AC_LISTEN = "A1 C2 A2 C3 A3 C4 A4 C5 A5 C6 A6 C7".split()
TEST_LISTEN = "D1 G1 D2 G2 D3 G3 D4 G4 D5 G5 D6 G7".split()
RESERVE_LISTEN = "E1 B1 E2 B2 E3 B3 E4 B4 E5 B5 E6 B6".split()


def add_subsets(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--validation", action="store_true", help="use F1 through F7")
    group.add_argument("--test-set", action="store_true", help="use D1..7, G1..7")
    group.add_argument("--reserve", action="store_true", help="use E1..7, B1..7")


def appendix(validation, test_set=False, reserve=False):
    if reserve:
        return "-reserve"
    return "-test" if test_set else ("-validation" if validation else "")


def collection(validation=False, test_set=False, reserve=False):
    keys = RESERVE_KEYS if reserve else TEST_KEYS if test_set else VALIDATION_KEYS if validation else KEYS
    names = {0: "C", 2: "D", 4: "E", 5: "F", 7: "G", 9: "A", 11: "B"}
    for midi in keys:
        key = names[midi % 12] + str(midi // 12 - 1)
        for dynamic, velocity in VELOCITIES.items():
            if midi != 21 or dynamic == "ff":  # A0 has only ff in the catalogue
                yield midi, key, dynamic, velocity


def decode_iowa(data):
    """Read a prefix of 44.1 kHz stereo signed PCM16 AIFF, no external codec."""
    if data[:4] != b"FORM" or data[8:12] != b"AIFF":
        raise ValueError("expected AIFF")
    pos, valid = 12, False
    while pos + 8 <= len(data):
        chunk, size = struct.unpack_from(">4sI", data, pos)
        pos += 8
        if chunk == b"COMM":
            valid = (data[pos:pos+2] == b"\0\x02"
                     and data[pos+6:pos+18] == bytes.fromhex("0010400eac44000000000000"))
        if chunk == b"SSND" and valid:
            offset, block = struct.unpack_from(">II", data, pos)
            start = pos + 8 + offset
            available = (min(len(data), pos + size) - start) // 4
            if block != 0 or available < 4 * 44100:
                raise ValueError("short or blocked AIFF")
            samples = np.frombuffer(data, dtype=">i2", count=available * 2, offset=start)
            return 44100, samples.reshape(-1, 2) / 32768.0
        pos += size + (size % 2)
    raise ValueError("expected 44.1 kHz PCM16 stereo")


def iowa(key, dynamic, fetch):
    name = f"Piano.{dynamic}.{key}.aiff"
    path = CACHE / (name + ".prefix")
    if not path.exists():
        if not fetch:
            raise FileNotFoundError("Missing Iowa prefix. Use --fetch to obtain copies.")
        request = Request(BASE_URL + name, headers={"Range": f"bytes=0-{LIMIT-1}"})
        with urlopen(request, timeout=30) as response:
            data = response.read(LIMIT)
        decode_iowa(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    data = path.read_bytes()
    return (*decode_iowa(data), hashlib.sha256(data).hexdigest())


def spectrum(audio, rate):
    nfft = 1 << math.ceil(math.log2(len(audio) * 4))
    windowed = audio * np.hanning(len(audio))[:, None]
    power = (np.abs(np.fft.rfft(windowed, n=nfft, axis=0)) ** 2).sum(axis=1)
    return np.fft.rfftfreq(nfft, 1 / rate), power


def estimate_partials(audio, rate, nominal):
    """Fit (f_n/n)^2 = intercept + slope n^2 to mutually consistent peaks."""
    from scipy.signal import find_peaks

    duration = 1.2 if nominal < 180 else (0.65 if nominal < 800 else 0.22)
    freq, power = spectrum(audio[:round(rate * duration)], rate)
    db = 10 * np.log10(power / power.max() + 1e-18)
    bins, _ = find_peaks(db, height=-46, prominence=7,
                         distance=max(2, round(nominal * 0.1 / freq[1])))
    # Parabolic peak interpolation in log power, independent of FFT-bin spacing.
    left, c, right = db[bins - 1], db[bins], db[bins + 1]
    peaks = (bins + 0.5 * (left - right) / (left - 2*c + right)) * freq[1]
    n = np.arange(1, min(16, int(14000 / nominal)) + 1)
    max_b = min(0.07, 0.001 * max(1, (nominal / 280)**1.8))
    candidates = []
    for order in n:
        lo = 0.94 * nominal * order
        hi = 1.06 * nominal * order * np.sqrt(1 + max_b * order**2)
        allowed = np.flatnonzero((peaks >= lo) & (peaks <= hi))
        candidates.extend((order, j) for j in allowed[np.argsort(-c[allowed])[:3]])
    anchors = [j for order, j in candidates if order == 1]
    fallback = (peaks[anchors[0]], None, 1) if anchors else (None, None, 0)
    if len(candidates) < 3 or len(peaks) < 3:
        return fallback
    keys, idx = np.array(candidates).T
    x, y = keys**2, (peaks[idx] / keys)**2
    i, j = np.where(x[:, None] < x[None, :])
    slope = (y[j] - y[i]) / (x[j] - x[i])
    intercept = y[i] - slope * x[i]
    use = ((intercept > (nominal * 0.94)**2) & (intercept < (nominal * 1.06)**2)
           & (slope >= 0) & (slope <= max_b * intercept))
    if not np.any(use):
        return fallback
    pred = n * np.sqrt(intercept[use, None] + slope[use, None] * n**2)
    right = np.clip(np.searchsorted(peaks, pred), 1, len(peaks)-1)
    nearest = right - (np.abs(pred - peaks[right-1]) < np.abs(pred - peaks[right]))
    error = (pred - peaks[nearest]) / (0.35 / duration + pred * 0.0016)
    weights = (1.1 + c[nearest] / 50) / np.sqrt(n)
    scores = np.sum(weights * np.maximum(0, 1 - (error / 2)**2), axis=1)
    best = np.argmax(scores)
    matches = np.abs(error[best]) < 1.75
    if matches.sum() < 3 or not matches[:3].any():
        return fallback
    orders, observed = n[matches], peaks[nearest[best, matches]]
    coeff, origin = np.polyfit(orders**2, (observed / orders)**2, 1,
                               w=np.sqrt(weights[best, matches]))
    if origin <= 0 or not 0 < coeff / origin <= max_b:
        return fallback
    return np.sqrt(origin + coeff), coeff / origin, int(matches.sum())


def measure(rate, audio, midi):
    from scipy.signal import butter, sosfiltfilt

    # Very quiet Iowa notes can have DC and subsonic background above the note itself.
    audio = sosfiltfilt(butter(3, 20, btype="highpass", fs=rate, output="sos"), audio, axis=0)
    magnitude = np.max(np.abs(audio), axis=1)
    if magnitude.max() < 1e-8:
        raise ValueError(f"silent tone {midi}")
    onset = np.argmax(magnitude >= 0.12 * magnitude.max())
    audio = audio[onset:]
    if len(audio) < 2.5 * rate:
        raise ValueError(f"insufficient sustain for {midi}")
    nominal = 440 * 2**((midi-69) / 12)
    f1, b, count = estimate_partials(audio, rate, nominal)
    cents = 1200 * np.log2(f1 / nominal) if f1 else None

    def section(start, end):
        return audio[round(start*rate):round(end*rate)]

    def level(segment):
        return 10 * np.log10(np.mean(segment**2) + 1e-20)

    body = section(.02, .20)
    amplitude = level(body)
    frequencies, power = spectrum(body, rate)
    band = (frequencies >= 20) & (frequencies <= 16000)
    frequencies, power = frequencies[band], power[band]
    centroid = np.average(frequencies, weights=power)
    high = 10 * np.log10(power[frequencies >= 2000].sum() / power.sum() + 1e-20)
    partials = {}
    if f1:
        for order in range(1, 9):
            target = f1 * order * np.sqrt((1 + (b or 0)*order**2) / (1 + (b or 0)))
            if target > 15900 or (not b and order > 1):
                continue
            mask = np.abs(frequencies - target) < max(10, target * .006)
            partials[f"h{order}_db"] = 10 * np.log10(power[mask].sum()/power.sum() + 1e-20)
    return {
        "onset_s": onset / rate, "f1_hz": f1, "cents": cents, "B": b, "partials": count,
        "body_dbfs": amplitude, "centroid_hz": centroid, "high_db": high,
        "change_1s_db": level(section(.90, 1.10)) - amplitude,
        "change_2s_db": level(section(2.10, 2.45)) - amplitude,
        **{f"h{i}_db": partials.get(f"h{i}_db") for i in range(1,9)}
    }


def rows(label, fetch=False, executable=None, validation=False, test_set=False, reserve=False):
    out = CACHE / suffix(label, validation, test_set, reserve)
    for midi, key, dynamic, velocity in collection(validation, test_set, reserve):
        if label == "iowa":
            fs, audio, checksum = iowa(key, dynamic, fetch)
        else:
            out.mkdir(parents=True, exist_ok=True)
            wav = out / f"{midi}-{velocity}.wav"
            if executable:
                if wav.exists():
                    raise FileExistsError(f"Choose a new run name, {wav} already exists")
                subprocess.run([str(executable.resolve()), "tone", str(midi), str(velocity),
                                "5", str(wav)], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
            checksum = hashlib.sha256(wav.read_bytes()).hexdigest()
            fs, data = wavfile.read(wav)
            if data.dtype.kind != "i" or data.ndim != 2 or data.shape != (5*fs, 2):
                raise ValueError(f"expected 5 seconds stereo integer PCM in {wav}")
            audio = data.astype(float) / (2 ** (8 * data.itemsize - 1))
        yield {"midi": midi, "key": key, "dynamic": dynamic, "velocity": velocity,
               **measure(fs, audio, midi), "sha256": checksum}


def serialize(label, results):
    DATA.mkdir(exist_ok=True)
    with (DATA / f"acoustic-{label}.csv").open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(results[0].keys()), lineterminator="\n")
        writer.writeheader()
        for row in results:
            writer.writerow({k: float(f"{v:.8g}") if isinstance(v, float) else v
                             for k,v in row.items()})


def suffix(label, validation, test_set=False, reserve=False):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,40}", label):
        raise ValueError("Use a short lowercase run name")
    return label + appendix(validation, test_set, reserve)


def read_results(label):
    with (DATA / f"acoustic-{label}.csv").open(encoding="utf-8") as source:
        return [{k: v if k in {"key", "dynamic", "sha256"} else (float(v) if v else None)
                 for k, v in row.items()} for row in csv.DictReader(source)]


def compare(reference, model):
    """Return errors over paired observations, leaving missing partials unscored."""
    metrics = {}
    dynamics = {}

    def add(name, error):
        metrics.setdefault(name, []).append(abs(error))

    for ref, synth in zip(reference, model, strict=True):
        midi = ref["midi"]
        if (midi, ref["velocity"]) != (synth["midi"], synth["velocity"]):
            raise ValueError("mismatched files")
        if midi >= 105 or ref["cents"] is None or abs(ref["cents"]) > 55:
            continue
        if synth["cents"] is None:
            raise ValueError(f"no detectable pitch for model key {midi}")
        add("pitch_cents", synth["cents"] - ref["cents"])
        add("centroid_pct", 100 * (synth["centroid_hz"] / ref["centroid_hz"] - 1))
        for field in ("high_db", "change_1s_db", "change_2s_db"):
            add(field, synth[field] - ref[field])
        if ref["B"] and synth["B"]:
            add("B_pct", 100 * (synth["B"] / ref["B"] - 1))
        for i in range(1, 9):
            field = f"h{i}_db"
            if ref[field] is not None and ref[field] >= -40 and synth[field] is not None:
                add("partial_db", synth[field] - ref[field])
        dynamics.setdefault(midi, {})[ref["dynamic"]] = synth["body_dbfs"] - ref["body_dbfs"]
    for pair in dynamics.values():
        if "pp" in pair and "ff" in pair:
            add("ff_pp_span_db", pair["ff"] - pair["pp"])
    return metrics


def report(reference, model):
    print("metric              n    mean  median     p90    worst  (absolute errors)")
    for field, values in compare(reference, model).items():
        print(f"{field:18s}{len(values):3d} {np.mean(values):7.2f} {np.median(values):7.2f}"
              f" {np.percentile(values,90):7.2f} {max(values):8.2f}")


def check_estimator():
    """Known partials, including a missing bass fundamental, isolate analysis error."""
    worst_pitch, worst_b = 0, 0
    for rate in (44100, 48000):
        t = np.arange(rate * 3) / rate
        for key, b in ((24, .00031), (45, .00014), (60, .0004), (69, .00072), (84, .0022)):
            target = 440 * 2**((key - 69) / 12)
            tone = np.zeros_like(t)
            start = 3 if key == 24 else 1
            for n in range(start, 13):
                freq = target * n * np.sqrt((1 + n*n*b) / (1 + b))
                tone += np.sin(2*np.pi*freq*t) * np.exp(-t*n/8) / np.sqrt(n)
            f1, estimate, count = estimate_partials(np.column_stack((tone, tone)), rate, target)
            if count != 13 - start or not estimate:
                raise ValueError(f"failed to identify partials for {key} at {rate} Hz")
            worst_pitch = max(worst_pitch, abs(1200 * np.log2(f1 / target)))
            worst_b = max(worst_b, abs(100 * (estimate / b - 1)))
    if worst_pitch > .01 or worst_b > .1:
        raise ValueError("estimator outside calibration tolerance")
    print(f"10 clean test signals, max error {worst_pitch:.6f} cents, B {worst_b:.6f}%")


def listening_clip(rate, audio):
    """Match body RMS and align attacks. No samples from here enter the instrument."""
    from scipy.signal import butter, resample_poly, sosfiltfilt

    x = sosfiltfilt(butter(3, 20, btype="highpass", fs=rate, output="sos"), audio, axis=0)
    envelope = np.max(np.abs(x), axis=1)
    onset = np.argmax(envelope >= .12 * envelope.max())
    clip = np.pad(x, ((rate // 50, 0), (0, 0)))[onset:onset + round(2.5 * rate)]
    if rate == 44100:
        clip = resample_poly(clip, 160, 147, axis=0)
    if clip.shape != (120000, 2):
        raise ValueError("insufficient audio to align this trial")
    clip[:240] *= np.linspace(0, 1, 240)[:, None]
    clip[-3840:] *= np.linspace(1, 0, 3840)[:, None]
    rms = np.sqrt(np.mean(clip[1920:10560] ** 2))
    if not np.isfinite(rms) or rms < 1e-8:
        raise ValueError("invalid source level")
    return clip * (10**(-30/20) / rms)


def listening_dir(session):
    return CACHE / ("listen-" + suffix(session, False))


def prepare_listening(run, session, test_set=False, reserve=False):
    """Make 12 randomized A/B pairs. Do not show the key to the listener."""
    run = suffix(run, False, test_set, reserve)
    folder = listening_dir(session)
    if folder.exists():
        raise FileExistsError("choose an unused listening session name")
    rng = secrets.SystemRandom()
    lookup = {k: midi for midi, k, _, _ in collection(test_set=test_set, reserve=reserve)}
    selection = RESERVE_LISTEN if reserve else TEST_LISTEN if test_set else AC_LISTEN
    notes = list(zip(selection, ("pp", "mf", "ff") * 4, strict=True))
    rng.shuffle(notes)
    positions = ["A", "B"] * 6
    rng.shuffle(positions)
    keys = {}
    sources = [read_results(label) for label in (suffix("iowa", False, test_set, reserve), run)]
    expected = [{(item["key"], item["dynamic"]): item["sha256"] for item in rows}
                for rows in sources]
    for i, (key, dynamic) in enumerate(notes, start=1):
        label = f"trial-{i:02d}"
        rate, rec, checksum = iowa(key, dynamic, fetch=False)
        wav = CACHE / run / f"{lookup[key]}-{VELOCITIES[dynamic]}.wav"
        if (expected[0][key, dynamic] != checksum
                or expected[1][key, dynamic] != hashlib.sha256(wav.read_bytes()).hexdigest()):
            raise ValueError("audio changed since measurement")
        fs, samples = wavfile.read(wav)
        pair = [listening_clip(rate, rec), listening_clip(fs, samples.astype(float) / 2**31)]
        position = positions[i-1]
        if position == "B":
            pair.reverse()
        audio = np.vstack((pair[0], np.zeros((36000, 2)), pair[1]))
        audio *= min(1, .25 / np.max(np.abs(audio)))
        if i == 1:
            folder.mkdir()
        wavfile.write(folder / (label + ".wav"), 48000, np.rint(audio * 32767).astype(np.int16))
        keys[label] = {"key": key, "dynamic": dynamic, "recording": position}
    with (folder / "responses.csv").open("x", newline="", encoding="utf-8-sig") as output:
        writer = csv.writer(output)
        writer.writerow(["trial", "recording", "a_naturalness", "b_naturalness", "comments"])
        for trial in keys:
            writer.writerow([trial, "", "", "", ""])
    with (folder / "answer-key.json").open("x", encoding="utf-8") as output:
        json.dump({"run": run, "trials": keys}, output, indent=2)
    with (folder / "audition.html").open("xb") as page:
        page.write(Path(__file__).with_name("audition.html").read_bytes())
    print(f"12 A/B trials prepared in {folder}")


def score_listening(session):
    folder = listening_dir(session)
    key = json.loads((folder / "answer-key.json").read_text(encoding="utf-8"))
    remaining = key["trials"]
    if len(remaining) != 12:
        raise ValueError("expected 12 trials")
    correct, real, synth = 0, [], []
    with (folder / "responses.csv").open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            trial = row["trial"]
            choice = (row["recording"] or "").strip().upper()
            ratings = [row[k] for k in ("a_naturalness", "b_naturalness")]
            if (trial not in remaining or choice not in ("A", "B")
                    or any(rating not in ("1", "2", "3", "4", "5") for rating in ratings)):
                raise ValueError(f"missing, duplicate or invalid response: {trial}")
            position = remaining.pop(trial)["recording"]
            correct += choice == position
            real.append(int(ratings[0 if position == "A" else 1]))
            synth.append(int(ratings[1 if position == "A" else 0]))
    if remaining:
        raise ValueError("missing responses")
    print(json.dumps({"correct": correct, "trials": len(real),
                      "median_naturalness_recording": float(np.median(real)),
                      "median_naturalness_model": float(np.median(synth))}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_subsets(parser)
    parser.add_argument("--exe", type=Path, default=ROOT / "build" / "Release" / "atelier.exe")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fetch", action="store_true", help="download or verify MIS prefixes")
    action.add_argument("--self-test", action="store_true", help="test the peak estimator")
    action.add_argument("--run", metavar="NAME", help="render held notes into a new directory")
    action.add_argument("--report", nargs="+", metavar="NAME", help="read existing measurements")
    action.add_argument("--listen", nargs=2, metavar=("RUN", "SESSION"),
                        help="make blinded A/B files from cached recordings and renders")
    action.add_argument("--score", metavar="SESSION", help="score a completed listening session")
    args = parser.parse_args()
    if args.validation and (args.listen or args.score):
        parser.error("use the default A/C trials, --test-set for D/G, or --reserve for E/B")
    if args.listen:
        prepare_listening(*args.listen, test_set=args.test_set, reserve=args.reserve)
        return
    if args.score:
        score_listening(args.score)
        return
    if args.self_test:
        check_estimator()
        return
    selection = dict(validation=args.validation, test_set=args.test_set, reserve=args.reserve)
    refname = suffix("iowa", **selection)
    if args.fetch:
        reference = list(rows("iowa", fetch=True, **selection))
        if (DATA / f"acoustic-{refname}.csv").exists():
            for before, after in zip(read_results(refname), reference, strict=True):
                if before["sha256"] != after["sha256"]:
                    raise ValueError(f"reference changed: {after['key']} {after['dynamic']}")
        else:
            serialize(refname, reference)
        print(f"{len(reference)} recordings verified")
        return
    reference = read_results(refname)
    if args.run:
        name = suffix(args.run, **selection)
        if not args.exe.is_file():
            raise FileNotFoundError(f"build atelier first or pass --exe, missing {args.exe}")
        if (DATA / f"acoustic-{name}.csv").exists() or (CACHE / name).exists():
            raise FileExistsError("Choose an unused run name")
        serialize(name, list(rows(args.run, executable=args.exe, **selection)))
    for label in args.report or [args.run]:
        name = suffix(label, **selection)
        print(f"{name} vs {refname}")
        report(reference, read_results(name))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, csv.Error, subprocess.CalledProcessError) as error:
        raise SystemExit(f"acoustics: {error}") from error
