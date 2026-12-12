"""Audit the Moonlight III performance against a separate MusicXML transcription.

Obtain the Berners / Mutopia #276 score from Noctave (see source URL below).
Independent of the generator. Optionally check the performed events with --exe.
Python 3.10+. See docs/moonlight.md for credits and the reference file.
The check compares written note lengths (not performed gate and onset offsets).
"""
from __future__ import annotations

import argparse
import bisect
import statistics as st
import subprocess
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from pathlib import Path

URL = "https://noctavepiano.com/partitions/beethoven-sonate-op27-2-3/beethoven-sonate-op27-2-3.mxl"
SHA256 = "1d047683677a3a01fb56fc05d652e014c74e5cd4b137b86103d48b716890e74f"
ROOT = Path(__file__).resolve().parents[1]
STEPS = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
EPS = 1e-5  # quarter notes, to allow decimal 1/3 and 1/6
# Principal --> upper neighbour. Noctave notates the trill on the octave chord.
UPPER = {82: 83, 79: 80, 75: 76, 72: 73, 81: 83}


@dataclass
class Note:
    pos: F
    pitch: int
    length: F
    source: str = ""
    shift: float = 0
    line: int = 0


@dataclass
class Score:
    notes: list[Note]
    graces: dict[F, list[int]]
    trills: dict[F, tuple[int, F, list[int]]]
    bars: dict[int, int]


def unfold(root):
    measures = root.findall("part/measure")
    assert [int(m.get("number")) for m in measures] == list(range(1, 202))
    forward, = (i for i, m in enumerate(measures) if m.find('.//repeat[@direction="forward"]') is not None)
    backward, = (i for i, m in enumerate(measures) if m.find('.//repeat[@direction="backward"]') is not None)
    first, = (i for i, m in enumerate(measures) if m.find('.//ending[@number="1"][@type="start"]') is not None)
    second, = (i for i, m in enumerate(measures) if m.find('.//ending[@number="2"][@type="start"]') is not None)
    assert (forward, first, backward, second) == (1, 64, 64, 65)
    return measures[:backward+1] + measures[forward:first] + measures[second:]


def read_mxl(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"Expected the verified score from {URL} (different SHA-256)")
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("score.musicxml"))
    heads = {}
    graces = defaultdict(list)
    trill_pos = set()
    bars = {}
    start = F(0)
    div = None
    for measure in unfold(root):
        m = int(measure.get("number"))
        bars[1+int(start/4)] = m
        cursor = F(0)
        for n in measure:
            if n.tag == "attributes" and n.find("divisions") is not None:
                div = int(n.findtext("divisions"))
            if n.tag in {"backup", "forward"}:
                cursor += (-1 if n.tag == "backup" else 1) * F(int(n.findtext("duration")), div)
            if n.tag != "note":
                continue
            duration = F(int(n.findtext("duration", "0")), div)
            if n.find("chord") is None:
                onset = cursor
                cursor += duration
            p = n.find("pitch")
            if p is None:
                continue
            midi = 12 * (int(p.findtext("octave")) + 1) + STEPS[p.findtext("step")] + int(p.findtext("alter", "0"))
            if n.find("grace") is not None:
                if not (m in (96, 98) and midi == 66):  # tied/anticipated F#4
                    graces[start + onset].append(midi)
                continue
            t = start + onset
            if m == 188 and n.findtext("voice") == "1":
                # An unbarred cadenza compressed to one beat in the XML.
                # Expand the trill to 4 quarters, 27 small notes to 9,
                # and each of the final three detached notes to 1.
                if onset == 0:
                    duration = 4
                else:
                    i = (onset - 3) * 33
                    assert i.denominator == 1
                    if i < 27:
                        t, duration = start+4+i/3, F(1,3)
                    else:
                        assert i in (27, 29, 31)
                        t, duration = start+13+(i-27)/2, F(1)
            if n.find(".//trill-mark") is not None:
                trill_pos.add(t)
            ties = {e.get("type") for e in n.findall("tie")}
            # mm.164–167 each rolling chord uses two heads overlaid for
            # beaming and finger sustain. Preserve the longer, tied version.
            if (t, midi) in heads:
                assert m in (164, 165, 166, 167)
                prev_duration, prev_ties = heads[t, midi]
                duration, ties = max(duration, prev_duration), ties | prev_ties
            heads[t, midi] = duration, ties
        start += 16 if m == 188 else 4
    assert start == 1068 and len(bars) == 264 and len(trill_pos) == 10
    held, main, trills = {}, [], {}
    top = {t: max(p for tt, p in heads if tt == t) for t in trill_pos}
    for (t, p), (d, ties) in sorted(heads.items()):
        if "stop" in ties:
            attack = held.pop(p)
            assert attack.pos + attack.length == t
            attack.length += d
        elif top.get(t) == p:
            tail = graces.pop(t + d, [])
            assert len(tail) == (0 if p == 81 else 2)
            trills[t] = p, d, tail
        else:
            attack = Note(t, p, d)
            main.append(attack)
        if "start" in ties:
            assert p not in held
            held[p] = attack
    assert not held
    return Score(main, graces, trills, bars)


def pitch(s):
    if s.isdecimal():
        return int(s)
    name, acc, octv = re.fullmatch(r"([A-G])([#b]?)([0-8])", s).groups()
    return 12*(int(octv)+1) + STEPS[name] + {"#": 1, "b": -1, "": 0}[acc]


def read_piano(path):
    notes = []
    for line, s in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        fields = s.split()
        if not fields or fields[0].startswith("#"):
            continue
        if fields[0] == "vary" and int(fields[4]) != 0:
            raise ValueError("This audit requires a score without transposing edits")
        if fields[0] != "n":
            continue
        if ":" in fields[1]:
            bar, beat = fields[1].split(":")
            t = (int(bar)-1)*4 + F(beat)-1
        else:
            t = F(fields[1])
        for p in fields[2].split(","):
            notes.append(Note(t, pitch(p), F(fields[3]), fields[5],
                              float(fields[6]) if len(fields)>6 else 0., line))
    return notes


def audit(expected, played):
    def key(t):
        return round(t * 10000)  # bins for lookup, then compare to EPS
    def addr(t):
        b = int(t//4)+1
        start = max((i for i in expected.bars if i <= b), default=1)
        return f"m{expected.bars[start]} @{b}:{float(t%4+1):.6g}"
    issues, summary = [], Counter()
    def error(t, what, **details):
        issues.append(dict(position=addr(t), issue=what, **details))
    groups, grace, trill = defaultdict(list), defaultdict(list), defaultdict(list)
    for n in sorted(played, key=lambda n: (n.pos, n.shift, n.line)):
        matched = False
        for t, (principal, duration, _) in expected.trills.items():
            if t <= n.pos < t + duration and n.pitch >= principal - 2:
                trill[t].append(n)
                matched = True
                break
        if matched:
            continue
        if n.source == "ornament":
            t = min(expected.graces, key=lambda x: abs(x - n.pos))
            if abs(t-n.pos) < F(1, 2):
                grace[t].append(n)
                continue
        groups[key(n.pos), n.pitch].append(n)
    for n in expected.notes:
        options = groups[key(n.pos), n.pitch]
        if not options:
            error(n.pos, "missing", midi=n.pitch, length=float(n.length))
            continue
        a = options.pop()
        if abs(n.pos - a.pos) > EPS:
            error(n.pos, "onset", line=a.line, expected=float(n.pos), actual=float(a.pos))
        else:
            summary["onset_pitch_matches"] += 1
        if abs(n.length - a.length) > EPS:
            error(n.pos, "length", line=a.line, midi=n.pitch, expected=float(n.length), actual=float(a.length))
        else:
            summary["duration_matches"] += 1
    for extras in groups.values():
        for n in extras:
            error(n.pos, "extra", line=n.line, midi=n.pitch, length=float(n.length))
    for t, pitches in sorted(expected.graces.items()):
        found = [n.pitch for n in grace[t]]
        if found != pitches:
            error(t, "grace sequence", expected=pitches, actual=found)
        elif any((a.pos, a.shift) >= (b.pos, b.shift) for a,b in zip(grace[t], grace[t][1:])):
            error(t, "graces must follow one another")
        else:
            summary["grace_groups"] += 1
            summary["grace_notes"] += len(found)
    for t, (p, d, tail) in sorted(expected.trills.items()):
        seq = trill[t]
        found = [n.pitch for n in seq]
        body = found[:-len(tail)] if tail else found
        if (len(body) < 3 or set(body) != {p, UPPER[p]} or
            any(a == b for a, b in zip(body, body[1:])) or found[len(body):] != tail):
            error(t, "trill sequence", principal=p, upper=UPPER[p], turn=tail, actual=found)
        elif (abs(seq[0].pos - t) > EPS or abs(seq[-1].pos + seq[-1].length - t - d) > EPS
              or any(a.pos >= b.pos or abs(a.pos + a.length - b.pos) > EPS for a, b in zip(seq, seq[1:]))):
            error(t, "trill alignment or duration", start=float(seq[0].pos), expected=float(t),
                  end=float(seq[-1].pos + seq[-1].length), expected_end=float(t+d))
        else:
            summary["trill_groups"] += 1
            summary["trill_attacks_including_turns"] += len(found)
            summary["written_turn_notes"] += len(tail)
    result = dict(
        source=URL, mxl_sha256=SHA256, tolerance_q=EPS,
        written_measures=201, performed_measures=len(expected.bars), bars_including_cadenza=267,
        ordinary_attacks_expected=len(expected.notes),
        grace_notes_expected=sum(map(len, expected.graces.values())),
        trill_groups_expected=len(expected.trills),
        performance_attacks=len(played), **summary, issue_count=len(issues), issues=issues)
    return result


def indications(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("score.musicxml"))
    dynamics, short, catches = {}, set(), []
    b = 1
    for m in unfold(root):
        bar = int(m.get("number"))
        t = F(0)
        phrasing = defaultdict(set)
        chords = defaultdict(list)
        for e in m:
            if e.tag == "attributes" and e.find("divisions") is not None:
                div = int(e.findtext("divisions"))
            if e.tag in {"backup", "forward"}:
                t += (-1 if e.tag == "backup" else 1)*F(int(e.findtext("duration")), div)
            if e.tag == "direction":
                d = e.find(".//dynamics")
                if d is not None:
                    dynamics[(b, bar, t)] = d[0].tag
                if e.find('.//pedal[@type="start"]') is not None:
                    catches.append((b, bar, t))
            if e.tag == "note":
                if e.find("chord") is None:
                    pos = t
                    t += F(int(e.findtext("duration", "0")), div)
                p = e.find("pitch")
                if p is not None:
                    key = pos, e.findtext("voice")
                    phrasing[key].update(n.tag for n in e.findall(".//articulations/*"))
                    midi = 12*(int(p.findtext("octave"))+1)+STEPS[p.findtext("step")]+int(p.findtext("alter","0"))
                    chords[key].append(midi)
        for key, attrs in phrasing.items():
            if "staccato" in attrs:
                for midi in chords[key]:
                    short.add(((b-1)*4+key[0], midi))
        b += 4 if bar == 188 else 1
    return dynamics, short, catches


def tempo_map(path):
    tempos = {0.: 120.}
    speed = 1.
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        f = line.split()
        if f and f[0] == "speed":
            speed = float(f[1])
        if not f or f[0] != "tempo":
            continue
        if ":" in f[1]:
            b, q = f[1].split(":")
            t = (int(b)-1)*4 + float(q)-1
        else:
            t = float(f[1])
        tempos[t] = float(f[2])
    tc = sorted(tempos)
    sec = [0.]
    for a,b in zip(tc, tc[1:]):
        sec.append(sec[-1] + (b-a)*60/(speed*tempos[a]))
    def seconds(t):
        t = float(t)
        i = bisect.bisect_right(tc,t)-1
        return sec[i] + (t-tc[i])*60/(speed*tempos[tc[i]])
    return seconds


def describe(values):
    return dict(n=len(values), minimum=min(values), median=round(st.median(values),4),
                mean=round(st.mean(values),4), maximum=max(values))


def examine(path, mxl, exe, expected):
    notes = read_piano(path)
    dynamics, staccato, catches = indications(mxl)
    sec = tempo_map(path)
    token = subprocess.run([exe, "events", path], cwd=ROOT, capture_output=True, check=True)
    real = defaultdict(list)
    pedal = [(0., 0)]
    for row in token.stdout.splitlines():
        t, k, a, v = json.loads(row)
        if k == 1:
            real[a].append([t,v])
        elif k == 0:
            real[a][-1].append(t)
        elif k == 2 and a == 64:
            pedal.append((t,v))
    # Independently match all nominal + ms offsets to engine-reported attacks.
    by_onset, by_key = defaultdict(list), defaultdict(list)
    for n in notes:
        by_key[n.pitch].append(n)
    mapped = {}
    onset_error = []
    assert set(by_key) == set(real)
    for p, group in by_key.items():
        def intended(n):
            return sec(n.pos) + n.shift/1000
        for n, (t,v,end) in zip(sorted(group, key=intended), real[p], strict=True):
            onset_error.append(abs(t - intended(n)))
            if n.source == "ornament":
                continue
            by_onset[n.pos].append(v)
            ratio = (end-t) / (sec(n.pos+n.length)-sec(n.pos))
            mapped[round(n.pos*10000), p] = ratio
    assert max(onset_error) < 1e-6, max(onset_error)
    comparison = {}
    by_mark = defaultdict(list)
    rows = []
    for (b, m, q), mark in dynamics.items():
        t = 4*(b-1)+q
        vs = by_onset[t]
        if vs:
            by_mark[mark].append(max(vs))
        rows.append(dict(m=m, bar=b, beat=float(q+1), mark=mark, peak=max(vs) if vs else None))
    comparison["peak_velocity_on_marked_attack"] = {k:describe(v) for k,v in sorted(by_mark.items())}
    comparison["all_attack_seconds_max_error"] = max(onset_error)
    comparison["engine_attacks_matched"] = len(onset_error)
    avg = defaultdict(list)
    for n in expected.notes:
        if n.length != F(1,2):
            continue
        ratio = mapped.get((round(n.pos*10000), n.pitch))
        if ratio is None:
            continue
        avg["staccato" if (n.pos,n.pitch) in staccato else "other"].append(round(ratio,5))
    comparison["eighth_key_down_fraction"] = {k:describe(v) for k,v in avg.items()}
    def peak_cc(a,b):
        i = bisect.bisect_right(pedal, (a, 128)) - 1
        j = bisect.bisect_left(pedal, (b, -1))
        return max(v for _,v in pedal[i:j])
    catch_rows = []
    for b,m,q in catches:
        if dynamics.get((b,m,q)) != "sf":
            continue
        t = 4*(b-1)+q
        catch_rows.append(dict(m=m, bar=b, prior_peak=peak_cc(sec(t-1),sec(t)-0.05),
                               sf_peak=peak_cc(sec(t),sec(t+1)),
                               peak_velocity=max(by_onset[t]), response_peak_velocity=max(by_onset[t+F(1,2)])))
    comparison["printed_sf_pedal_pair"] = {key:describe([r[key] for r in catch_rows])
                                           for key in ("prior_peak","sf_peak","peak_velocity","response_peak_velocity")}
    comparison["sf_pedal_pairs"] = catch_rows
    comparison["mark_onsets"] = rows
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("score", nargs="?", type=Path, default=ROOT / "examples/moonlight-iii.piano")
    parser.add_argument("--mxl", type=Path, required=True)
    parser.add_argument("--exe", type=Path, help="Compare the actual Atelier event stream as well")
    args = parser.parse_args()
    reference = read_mxl(args.mxl)
    result = audit(reference, read_piano(args.score))
    if args.exe and not result["issue_count"]:
        result["performance"] = examine(args.score.resolve(), args.mxl, args.exe.resolve(), reference)
    result["score_sha256"] = hashlib.sha256(args.score.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))
    sys.exit(1 if result["issue_count"] else 0)
