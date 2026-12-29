"""Check the onsets and compare two complete H renders of the same score.

See second.md for the measurement windows. Inputs are existing local files.
The historical beta.1 comparison and its tooling remain unchanged.
"""
import argparse
import json
from pathlib import Path
from statistics import mean
import subprocess
import wave

import numpy as np

from research.experiments.recital07 import play, second, verify
from research.tools import moonlight as score
from research.tools import moonlight_review as review
from tests import moonlight_audit as audit


def compare_events(first, trial, first_events, trial_events):
    a, old_clock = first
    b, new_clock = trial
    assert old_clock.tempi == new_clock.tempi
    assert len(a) == len(b) == 264
    for i, ((old_header, _), (new_header, _)) in enumerate(zip(a, b, strict=True)):
        # The damper is the only editable header command.
        old = [line for line in old_header if not line.startswith("sweep pedal ")]
        new = [line for line in new_header if not line.startswith("sweep pedal ")]
        assert old == new, score.ORDER[i]
        if score.ORDER[i] <= 19 or score.ORDER[i] >= 176:
            assert a[i] == b[i], i
    old = [(t, k) for t, kind, k, v in first_events if kind == 1]
    new = [(t, k) for t, kind, k, v in trial_events if kind == 1]
    assert len(old) == 6532 and old == new
    old_soft = [e for e in first_events if e[1:3] == [2, 67]]
    assert old_soft == [e for e in trial_events if e[1:3] == [2, 67]]
    return {"same_pitched_onsets": len(old), "same_cc67_events": len(old_soft),
            "same_quarter_tempi": len(old_clock.tempi)}


def pcm_delta(first, trial, clock):
    """Record tiny residuals including rounding to the 24-bit PCM grid."""
    differences = {}
    for start, stop in ((1, 20), (188, 189), (189, 191), (197, 202)):
        a = clock.at(review.beat(start)) / 1000
        b = clock.at(review.beat(stop)) / 1000
        if stop == 202:
            with wave.open(str(trial), "rb") as f:
                b = f.getnframes() / review.RATE
        delta = np.abs(review.read(first, a, b) - review.read(trial, a, b)) * (2 ** 23)
        differences[f"{start}-{stop-1}"] = dict(peak_24bit_units=int(delta.max()),
                                               unequal_samples=int(np.count_nonzero(delta)))
    return differences


def local(result, wav):
    rows, clock = result

    def at(m, q, role, again=False):
        i = score.ORDER.index(m) + 64 * again
        return next(n for n in rows[i][1] if n.role == role and n.q == q)

    def onset(n):
        return (clock.at(n.beat) + n.delay) / 1000

    def level(t, start, stop):
        return float(review.level(review.read(wav, t + start, t + stop)))

    def energy(n):
        return level(onset(n), .005, .08)

    def chords(m, again):
        # Same treble pitch, rearticulated four times after its first attack.
        upper = [at(m, q / 2, "cantus", again) for q in range(1, 6)]
        assert len(set(n.key for n in upper)) == 1
        strikes = [onset(n) for n in upper[1:]]
        changes = [level(t, .01, .05) - level(t, -.05, -.01) for t in strikes]
        holds = [(clock.at(n.beat + n.dur * round(n.gate, 6)) - clock.at(n.beat)) for n in upper]
        return dict(top_velocity=[n.vel for n in upper], mean_top_hold_ms=mean(holds),
                    mean_attack_minus_prior_db=mean(changes))

    v21 = at(21, 0, "cantus")
    accent = at(80, 0, "tenor")
    # 75 ms centred halfway between the left-hand G and D. Right hand active.
    middle = clock.at(accent.beat + .5) / 1000
    bass = at(103, 0, "bass")
    start = at(103, .25, "ascent")
    measures = [dict(m=m, repeat=repeat, **chords(m, repeat))
                for repeat in (False, True)
                for m in ((49, 50, 51, 52) if repeat else (49, 50, 51, 52, 144, 145, 146, 147))]
    return {
        "m21_singer_bass_velocity": [v21.vel, at(21, 0, "bass").vel],
        "m21_opening_dbfs": energy(v21),
        "chords": measures,
        "m80_G_dbfs": energy(accent),
        "m80_half_beat_minus_G_db": level(middle, -.0375, .0375) - energy(accent),
        "m80_D_minus_G_db": energy(at(80, 1, "tenor")) - energy(accent),
        "m103_Csharp_Gsharp_Gsharp_velocity": [bass.vel, start.vel, at(103, .5, "pulse").vel],
        "m103_first_Gsharp_minus_Csharp_db": energy(start) - energy(bass),
    }


def attack_control(path, wav, exe, output):
    """An optional diagnostic, never a playing edition.

    Omit two isolated entrances more than three minutes apart. Compare the
    waveform change with what would still be sounding underneath them.
    """
    score_take = review.Take(path)
    targets = {"m21_B4": (21, 0, 71), "m103_Gsharp2": (103, .25, 44)}
    omitted = {}
    lines = score_take.lines.copy()
    for name, (m, q, key) in targets.items():
        note, = [n for n in score_take.notes if n.pos == review.beat(m) + q and n.pitch == key]
        omitted[name] = score_take.time(note)
        lines[note.line - 1] = ""
    control = output.with_suffix(".piano")
    audio = output.with_suffix(".wav")
    with control.open("x", encoding="utf8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    subprocess.run([exe.resolve(), "render", control.name, audio.name], cwd=output.parent, check=True)
    data = {}
    for name, t in omitted.items():
        x, y = (review.read(p, t + .005, t + .080) for p in (wav, audio))
        before = (review.read(p, t - .05, t - .01) for p in (wav, audio))
        a, b = before
        data[name] = dict(residual_dbfs=float(review.level(x-y)), remaining_dbfs=float(review.level(y)),
                          residual_to_remaining_db=float(review.level(x-y) - review.level(y)),
                          pre_attack_max_pcm_delta=int(abs(a-b).max() * 2**23))
    return data


def main(args):
    first = play.perform(args.kern)
    trial = second.perform(args.kern)
    args.folder.mkdir(exist_ok=False, parents=True)
    candidate = args.candidate or Path("examples/moonlight-iii.piano")
    changes = verify.compare(first, trial, args.folder)
    assert not changes["offset"] and not changes["qpm"]
    events_a, events_b = (verify.stream(args.exe, p) for p in (args.first, candidate))
    report = {
        "engine_sha256": review.digest(args.exe),
        "kern_sha256": review.digest(args.kern),
        "changed": changes,
        "aligned": compare_events(first, trial, events_a, events_b),
        "unmodified_sections": pcm_delta(args.first_wav, args.wav, first[1]),
    }
    for label, path, midi, wav, result in (
        ("first", args.first, args.first_midi, args.first_wav, first),
        ("second", candidate, args.midi, args.wav, trial),
    ):
        report[label] = verify.report(args.exe, path, midi, wav, result)
        report[label]["local"] = local(result, wav)
        if args.control:
            report[label]["attack_control"] = attack_control(path, wav, args.exe, args.folder / label)
    reference = audit.read_mxl(args.mxl)
    checked = audit.audit(reference, audit.read_piano(candidate))
    assert not checked["issue_count"]
    marks = audit.examine(candidate.resolve(), args.mxl.resolve(), args.exe.resolve(), reference)
    checked["performance"] = {k: v for k, v in marks.items() if k not in ("mark_onsets", "sf_pedal_pairs")}
    report["independent_audit"] = checked
    with (args.folder / "second.json").open("x", encoding="utf8", newline="\n") as f:
        # Keep the measured maximum in sample units and signed differences.
        json.dump(review.rounded(report), f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("kern", "mxl", "exe", "first", "first_wav", "first_midi", "wav", "midi", "folder"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--control", action="store_true", help="render diagnostic omissions at 21 and 103")
    parser.add_argument("--candidate", type=Path, help="path to the generated second reading")
    main(parser.parse_args())
