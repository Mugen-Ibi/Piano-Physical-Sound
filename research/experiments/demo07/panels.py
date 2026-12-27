"""Prepare reversed judgments from verified masters. Do not share preparation with listeners."""

import argparse
import random
import secrets
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from research.experiments.listening import booth, proof, stimuli
from research.framework import provenance as p

from . import clips, present
from .clips import ARTISTS, CUTS, MOON, Take, for_ears

SETS = {
    "m": (MOON,),
    "u": ("echo", "platform", "prism", "steps"),
    "v": ("spindle", "tide", "touch", "tram"),
    "e": tuple(s for s in CUTS if s != "echo"),
}
# Engine-only contrasts. First pass only. Index into the same bar ranges.
PROBE = {
    MOON: [0, 2, 6, 11, 12, 13, 14, 16],
    "prism": [1, 2],
    "platform": [0, 3],
    "spindle": [1, 3],
    "steps": [1, 3],
    "tide": [2, 4],
    "touch": [0, 1],
    "tram": [2, 3],
}


def screens(rng):
    for info, prompt, possible, signals in stimuli.screens(rng):
        parts = [resample_poly(s.mean(axis=1), 1, 2) for s in signals]
        peak = max(np.max(abs(x)) for x in parts)
        yield (
            info | {"choices": possible, "order": "AB"},
            prompt,
            [np.rint(x * 25000 / peak).astype("<i2") for x in parts],
        )


def primary(versions, takes, song, group, idx, last, sequence, mapping, engine):
    labels = "ABCD"[: len(versions)]
    code = "".join(labels[mapping.index(k)] for k in sequence)
    excerpts = list(for_ears(takes, CUTS[song][idx]))
    item = {
        "kind": "primary",
        "id": song,
        "group": group,
        "bars": CUTS[song][idx],
        "last": last,
        "identity": dict(zip(labels, mapping, strict=True)),
        "order": code,
        "choices": labels + "S",
    }
    scope = f"組{group}。"
    if last:
        scope += (
            "この組の最後です。今回の抜粋自体の印象も理由に記し、この組で聴いた全抜粋を通して選んでください。"
        )
    else:
        scope += "今回の抜粋で選んでください。"
    criterion = (
        "どちらがピアノとして自然な音色と響きですか。"
        if engine
        else "音色、声の聞き分け、流れや息づかいから、最も音楽として説得力のある演奏はどれですか。"
    )
    return (
        item,
        scope + criterion + f"{'、'.join(labels)}、判断できる差がなければS。",
        [excerpts[versions.index(k)] for k in sequence],
    )


def prepare(out, study, group, first, seed):
    rng = random.Random(seed)
    songs = list(SETS[group])
    rng.shuffle(songs)
    engine = group == "e"
    versions = ["old", "base"] if engine else ["base", *ARTISTS] if group == "m" else ["base", "take"]
    rows = [[], []]
    info = {}
    for number, song in enumerate(songs, 1):
        takes = [Take(song, x) for x in versions]
        info[song] = {t.version: t.record for t in takes}
        perm = rng.sample(versions, len(versions))
        indices = PROBE[song] if engine else list(range(len(CUTS[song])))
        # Labels identify the same interpreter only within a group. Presentation
        # order is shuffled by section and reversed in the paired context.
        for i, idx in enumerate(indices):
            order = rng.sample(versions, len(versions))
            for j, (seq, codes) in enumerate(((order, perm), (order[::-1], perm[::-1]))):
                rows[j].append(
                    primary(versions, takes, song, number, idx, i + 1 == len(indices), seq, codes, engine)
                )
    for session in rows:
        # Unannounced identical passages within the sequence. They carry no preference.
        options = [i for i, (q, _, _) in enumerate(session) if not q["last"]]
        for index in sorted(rng.sample(options, 2), reverse=True):
            q, prompt, parts = session[index]
            sample = rng.choice(parts)
            summary = {k: q[k] for k in ("id", "group", "bars", "order", "choices", "last")}
            session.insert(
                index + 1, (summary | {"kind": "control", "key": "S"}, prompt, [sample] * len(parts))
            )
    out.mkdir(parents=True)
    trials, gates = {}, {}
    for n, session in enumerate(rows, first):
        key = f"p{n}"
        trials[key], gates[key] = present.pack(out, key, [*screens(rng), *session])
    p.write_new(out / "qualify.json", gates)
    scripts = [
        __file__,
        present.__file__,
        proof.__file__,
        stimuli.__file__,
        booth.__file__,
        clips.__file__,
        clips.mr.__file__,
        p.ROOT / "tools/moonlight_audit.py",
        Path(__file__).with_name("HEAR.md"),
        Path(__file__).with_name("plan.md"),
    ]
    marks = {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in scripts}
    p.write_new(
        out / "sealed.json",
        {
            "id": study,
            "time": p.timestamp(),
            "seed": seed,
            "group": group,
            "scripts": marks,
            "inputs": info,
            "checks": p.digest(out / "qualify.json"),
            "sessions": trials,
        },
    )
    print(p.digest(out / "sealed.json"), first, len(rows[0]) + 6)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("group", choices=SETS)
    a.add_argument("first", type=int)
    a.add_argument("--seed", type=int)
    opt = a.parse_args()
    prepare(
        opt.out,
        "DEMO07-" + opt.out.name,
        opt.group,
        opt.first,
        opt.seed if opt.seed is not None else secrets.randbits(128),
    )
