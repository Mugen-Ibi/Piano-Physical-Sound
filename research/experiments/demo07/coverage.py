"""Separate single-take listening pass for coverage and defects. No votes on editions."""

import argparse
import math
import random
import secrets
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from research.experiments.listening import booth, proof, stimuli
from research.experiments.listening.booth import load, require
from research.framework import provenance as p

from . import clips, ledger, panels, present

HERE = Path(__file__).resolve().parent


def parts(take):
    # Resample once, then split without gaps, overlap, per-piece fades or time changes.
    x, sr = sf.read(take.wave)
    require(sr == 48000 and len(x) == take.record["frames"], "Source format")
    y = resample_poly(x.mean(axis=1), 1, 2)
    gain = min(0.08 / take.k, 0.78 / take.peak)
    require(len(y) == (len(x) + 1) // 2 and gain * np.max(abs(y)) < 1, "Resampled audio")
    return gain, np.array_split(
        np.rint(32767 * gain * y).astype("<i2"), math.ceil(len(y) / (11 * present.RATE))
    )


def prepare(root, code, edition, seed):
    rng = random.Random(seed)
    takes = (
        {clips.MOON: edition}
        if edition != "works"
        else {s: ("take" if s == "echo" else "base") for s in clips.CUTS if s != clips.MOON}
    )
    songs = rng.sample(list(takes), len(takes))
    collected = {}
    rows = list(panels.screens(rng))
    for g, song in enumerate(songs, 1):
        version = takes[song]
        take = clips.Take(song, version)
        score = (p.ROOT / "examples" / (song + ".piano")).read_bytes().replace(b"\r\n", b"\n")
        require(take.record["score"] == booth.digest(score), "Score differs")
        gain, segments = parts(take)
        collected[song] = take.record | {"version": version, "gain": gain}
        start = 0
        for i, part in enumerate(segments, 1):
            item = {
                "kind": "sequence",
                "order": "A",
                "choices": "GQX",
                "group": g,
                "id": song,
                "start": start,
                "length": len(part),
                "last": i == len(segments),
            }
            prompt = (
                f"単独の曲{g}を順に分割。区間{i}/{len(segments)}。冒頭と末尾で切れるのは分割のため。"
                "実際の音の動き、響き、気になった箇所を記してください。"
                "G=目立つ支障なし、Q=音楽・音色上の気がかり、X=明確な破損・欠落。"
            )
            if item["last"]:
                prompt += "この区間の所感と組全体の展開、良い点と懸念もまとめてください。"
            rows.append((item, prompt, [part]))
            start += len(part)
    root.mkdir(parents=True)
    manifest, gates = present.pack(root, code, rows)
    p.write_new(root / "qualify.json", {code: gates})
    paths = [
        __file__,
        HERE / "HEAR.md",
        ledger.__file__,
        panels.__file__,
        clips.__file__,
        present.__file__,
        booth.__file__,
        proof.__file__,
        stimuli.__file__,
    ]
    p.write_new(
        root / "sealed.json",
        {
            "seed": seed,
            "time": p.timestamp(),
            "id": root.name,
            "inputs": collected,
            "scripts": {Path(x).resolve().relative_to(p.ROOT).as_posix(): p.digest(x) for x in paths},
            "checks": p.digest(root / "qualify.json"),
            "sessions": {code: manifest},
        },
    )
    print(p.digest(root / "sealed.json"), int(code[1:]), len(manifest))


def save(root):
    result, ids = proof.score(root)
    source = load(root / "sealed.json")
    (code,) = result
    r = result[code]
    obs = r["observations"]
    complete = load(root / "frozen.json")["files"]["direct"][code]
    info = ledger.digest_log(root / "public" / code, obs, source["sessions"][code], complete)
    visited = dict.fromkeys(source["inputs"], 0)
    for s in obs:
        if s["kind"] != "sequence" or s["answer"] == "INVALID":
            continue
        k = s["id"]
        require(visited[k] == s["start"] and s["lengths"] == [s["length"] * 2], "Gap")
        visited[k] += s["length"]
    full = all(visited[k] == (v["frames"] + 1) // 2 for k, v in source["inputs"].items())
    ids["instructions"] = p.digest(HERE / "HEAR.md")
    header = {k: v for k, v in source.items() if k != "sessions"} | {
        "ids": ids,
        "sent": info,
        "complete_direct": complete,
        "screen": r["controls"]["screen"],
        "covered_mono_frames": visited,
        "valid": full and r["valid"],
    }
    out = p.ROOT / "research/measurements/demo07" / (root.name + ".jsonl")
    ledger.write_once(out, b"".join(ledger.compact(q) for q in [header, *obs]))
    print(header["valid"], len(obs), visited)
    for s in obs:
        if s["answer"] == "X" or s.get("last"):
            print(s["id"], s["answer"], s["reason"])


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("--edition", choices=("works", "base", "motion"))
    a.add_argument("--code")
    a.add_argument("--seed", type=int)
    o = a.parse_args()
    if o.edition:
        if not o.code:
            a.error("Missing session")
        clips.ARTISTS = (*clips.ARTISTS, "motion")
        prepare(o.root, o.code, o.edition, o.seed if o.seed is not None else secrets.randbits(128))
    else:
        save(o.root)
