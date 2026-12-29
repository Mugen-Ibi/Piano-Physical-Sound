"""Compare one complete recital to beta.1 on the *same* CLI.

Usage and measurement windows are in README.md. Reuses the original independent
MusicXML checks, K weighting, PCM decoder and Adagio windows verbatim.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
from itertools import pairwise
import json
from pathlib import Path
from statistics import mean, median
import subprocess

from research.experiments.recital07.play import perform
from research.tools import moonlight as score
from research.tools import moonlight_review as review
from tests import moonlight_audit as audit


def ident(n):
    return n.beat, n.key, n.dur, n.role, n.hand


def compare(before, after, directory):
    """One row per performed measure, including the two different endings."""
    old, base_clock = before
    new, clock = after
    changed = Counter()
    assert len(old) == len(new) == 264 and len(clock.tempi) == 1068
    # In the input, the last attacks in mm.164 and 166 are entered with
    # the rolls, at q=4. Attribute them to the next bar by their actual beat.
    starts = [i * 4 + (12 if m > 188 else 0) for i, m in enumerate(score.ORDER)]

    def buckets(rows):
        by_bar = [[] for _ in rows]
        for _, bar in rows:
            for n in bar:
                by_bar[bisect_right(starts, n.beat) - 1].append(n)
        return by_bar

    with (directory / "measures.csv").open("x", encoding="utf8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("play", "roll", "m", "repeat", "base_s", "start_s", "end_s", "notes",
                         "identity_errors", "changed_velocity", "changed_offset", "changed_gate", "changed_qpm"))
        beat = 0
        for i, (m, prev, curr) in enumerate(zip(score.ORDER, buckets(old), buckets(new), strict=True)):
            end = beat + (16 if m == 188 else 4)
            assert Counter(map(ident, prev)) == Counter(map(ident, curr)), (i, m)
            delta = Counter()
            for a, b in zip(sorted(prev, key=ident), sorted(curr, key=ident), strict=True):
                assert a.m == b.m and beat <= b.beat < end
                delta["velocity"] += a.vel != b.vel
                delta["offset"] += a.delay != b.delay
                delta["gate"] += round(a.gate, 6) != round(b.gate, 6)
            delta["qpm"] = sum(clock.tempi[q] != base_clock.tempi[q] for q in range(beat, end))
            changed.update(delta)
            writer.writerow((i + 1, 1 + beat // 4, m, int(65 <= i < 128),
                             round(base_clock.at(beat) / 1000, 6), round(clock.at(beat) / 1000, 6),
                             round(clock.at(end) / 1000, 6), len(curr), 0, delta["velocity"],
                             delta["offset"], delta["gate"], delta["qpm"]))
            beat = end
    return changed


def inspect(exe, command, path):
    return subprocess.check_output([exe.resolve(), command, path.name], cwd=path.parent)


def stream(exe, path):
    return [json.loads(row) for row in inspect(exe, "events", path).splitlines()]


def hands(notes, clock, events):
    """Match actual note-ons/offs by key and order, then count held keys.
    The musical labels in .piano alone do not say which hand plays a note.
    """
    keys, attacks, previous = {}, defaultdict(list), {}
    held_ms, gaps_ms = [], []
    spans, held = Counter(), Counter()
    for t, kind, key, v in events:
        if kind == 1:
            assert key not in keys
            keys[key] = t
            attacks[key].append([t, v])
            if key in previous:
                gaps_ms.append(1000 * (t - previous[key]))
        elif kind == 0:
            held_ms.append(1000 * (t - keys.pop(key)))
            attacks[key][-1].append(t)
            previous[key] = t
    assert not keys and len(held_ms) == len(notes) == 6532
    ordered = defaultdict(list)
    for n in notes:
        ordered[n.key].append(n)
    timed = []
    for k, group in ordered.items():
        def onset(n):
            return (clock.at(n.beat) + n.delay) / 1000

        for n, (t, v, end) in zip(sorted(group, key=onset), attacks[k], strict=True):
            assert abs(onset(n) - t) < 1e-6 and n.vel == v
            release = (clock.at(n.beat + n.dur * round(n.gate, 6)) + n.delay) / 1000
            assert abs(release - end) < 1e-6
            timed.append((t, end, n))
    last, active, recent = {}, [], {}
    cross, jumps = 0, []
    for t, end, n in sorted(timed, key=lambda x: x[0]):
        assert last.get(n.role, -1) <= n.beat, n
        last[n.role] = n.beat
        active = [(dt, a) for dt, a in active if dt > t] + [(end, n)]
        fingers = {hand: [a.key for _, a in active if a.hand == hand] for hand in ("L", "R")}
        if fingers["L"] and fingers["R"] and max(fingers["L"]) >= min(fingers["R"]):
            cross += 1
        h = n.hand
        span = max(fingers[h]) - min(fingers[h])
        spans[h] = max(spans[h], span)
        held[h] = max(held[h], len(fingers[h]))
        if h in recent:
            old_t, prev = recent[h]
            if prev.beat != n.beat and abs(n.key - prev.key) >= 17:
                jumps.append(1000 * (t - old_t))
        recent[h] = t, n
    assert not cross and max(held.values()) <= 5 and spans["L"] <= 12 and spans["R"] <= 14
    assert min(held_ms) > 40 and min(gaps_ms) > 20
    return dict(peak_keys=held, max_semitones=spans, shortest_held_ms=min(held_ms),
                shortest_release_gap_ms=min(gaps_ms), crosses=cross, inverted_beats_in_voice=0,
                shortest_interval_ms_at_least_17_semitones=min(jumps))


def gestures(rows, clock, events):
    def bar(m, repeat=False):
        return rows[score.ORDER.index(m) + 64 * repeat][1]

    def level(m, end, role):
        return mean(n.vel for j in range(m, end + 1) for n in bar(j) if n.role == role)

    def opening(again):
        # Include the entire returning gesture, starting at the first ending.
        start = 256 if again else 0
        wave = [n for j in range(2, 9) for n in bar(j, again)]
        answers = [n for n in wave if n.role == "cantus"]
        return dict(seconds=(clock.at(start + 32) - clock.at(start)) / 1000,
                    mean_bass_m2_8=mean(n.vel for n in wave if n.role == "bass" and n.q < 3),
                    sf_and_reply_velocity=[n.vel for n in answers],
                    mean_sf_minus_reply=mean(a.vel - b.vel for a, b in zip(answers[::2], answers[1::2], strict=True)))

    melody = {}
    for start, stop, voice in ((21, 24, "cantus"), (76, 79, "tenor"), (84, 87, "tenor"),
                               (117, 120, "cantus"), (168, 171, "tenor"), (172, 177, "cantus")):
        melody[f"{start}-{stop}"] = {voice: level(start, stop, voice), "figures": level(start, stop, "figures")}
    pedal = [(t, v) for t, k, a, v in events if k == 2 and a == 64]
    crosses = [b for (_, x), (b, y) in pairwise(pedal) if (x >= 64) != (y >= 64)]
    trill = [n for n in bar(188) if n.mark == "trill"]
    iois = [b - a for a, b in pairwise(sorted(clock.at(n.beat) + n.delay for n in trill))]
    return dict(opening=opening(False), repeat=opening(True), melody_mean_velocity=melody,
                cc64_crossings=len(crosses), cc64_min_crossing_interval_ms=1000 * min(b - a for a, b in pairwise(crosses)),
                m80_tenor_velocity=[n.vel for n in bar(80) if n.role == "tenor"],
                m188_trill_interval_ms=[min(iois), median(iois), max(iois)])


def report(exe, path, midi, wav, result):
    rows, clock = result
    assert path.read_text(encoding="utf8") == score.serialize(rows, clock)
    take = review.Take(path)
    e, mid = stream(exe, path), stream(exe, midi)
    assert all(a[1:] == b[1:] for a, b in zip(e, mid, strict=True))
    ms = max(abs(a[0] - b[0]) * 1000 for a, b in zip(e, mid, strict=True))
    assert ms < .5
    checks = json.loads(inspect(exe, "check", path))
    assert checks["notes"] == 6532 and checks["warningCount"] == 0 and checks["meter"] == "4/4"
    notes = [n for _, bar in rows for n in bar]
    metrics = dict(seconds=clock.ms[-1] / 1000, score_sha256=review.digest(path),
                   midi_sha256=review.digest(midi), midi_events=len(e), max_midi_error_ms=ms,
                   hands=hands(notes, clock, e), gestures=gestures(rows, clock, e),
                   cli={key: checks[key] for key in ("meter", "key", "tempoChanges", "tempoQpm", "notes",
                        "velocity", "peakKeys", "sustainRatio", "pedals", "warningCount")})
    metrics["wav"] = review.movement(wav, take)
    metrics["k_weighted_db"] = arc = review.arc(take, wav)
    metrics["contrast_db"] = arc["184-185"] - arc["101-102"]
    metrics["adagio_attack_dbfs"] = [review.adagio(wav, take.bar(m) - .006)["attack_dbfs"] for m in (189, 190)]
    metrics["adagio_change_db"] = metrics["adagio_attack_dbfs"][1] - metrics["adagio_attack_dbfs"][0]
    return metrics


def run(args):
    before = score.build(args.kern)
    after = perform(args.kern)
    out = args.output
    out.mkdir(exist_ok=False, parents=True)
    original = Path("examples/moonlight-iii.piano")
    candidate = args.candidate or original
    cli = args.beta / "atelier.exe"
    legacy = args.beta / "Recordings"
    data = dict(cli_sha256=review.digest(cli), score_source_sha256=review.digest(args.kern),
                changed=compare(before, after, out))
    data["beta1"] = report(cli, args.beta / original, legacy / "moonlight-iii.mid",
                           legacy / "moonlight-iii.wav", before)
    data["recital"] = report(cli, candidate, args.midi, args.wav, after)
    reference = audit.read_mxl(args.mxl)
    checked = audit.audit(reference, audit.read_piano(candidate))
    assert not checked["issue_count"]
    marks = audit.examine(candidate.resolve(), args.mxl.resolve(), cli.resolve(), reference)
    checked["performance"] = {k: v for k, v in marks.items() if k not in ("mark_onsets", "sf_pedal_pairs")}
    data["independent_audit"] = checked
    if args.comparison:
        # Same two takes, no level matching. Keep the shared historical
        # measure ranges so listeners can locate the same eleven scenes.
        if args.comparison.exists():
            raise FileExistsError(args.comparison)
        timings = review.assemble(args.comparison, [
            (review.Take(args.beta / original), legacy / "moonlight-iii.wav"),
            (review.Take(candidate), args.wav),
        ])
        with (out / "cues.json").open("x", encoding="utf8", newline="\n") as f:
            json.dump(dict(order=["beta1", "recital"], seconds=timings,
                           sha256=review.digest(args.comparison)), f, indent=2)
            f.write("\n")
    with (out / "results.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(review.rounded(data), f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("kern", "mxl", "beta", "wav", "midi", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--comparison", type=Path, help="write an 11-pair stereo excerpt reel")
    parser.add_argument("--candidate", type=Path, help="path to the generated first reading")
    run(parser.parse_args())
