"""Cut a listening companion without re-rendering, normalizing or embedding full masters."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import soundfile as sf

from research.experiments.listening.booth import load, require
from research.framework import provenance as p

from . import clips
from .clips import CUTS, MOON, Take

HERE = Path(__file__).resolve().parent
NAMES = {
    MOON: "月光　第3楽章",
    "echo": "石段のこだま",
    "platform": "雨上がりのホーム",
    "prism": "光の綾",
    "spindle": "糸車",
    "steps": "雫の階段",
    "tide": "引き潮の灯",
    "touch": "タッチの聴き比べ",
    "tram": "最終便のあとで",
}


def anchors():
    data = {}
    for run in ["m101", "u103", "v105", "e107", "j113"]:
        path = p.ROOT / "research/measurements/demo07" / (run + "-audit.jsonl")
        sources = next(x["inputs"] for x in map(json.loads, path.read_bytes().splitlines()) if "inputs" in x)
        for song, tracks in sources.items():
            for version, track in tracks.items():
                require(data.setdefault((song, version), track) == track, "Cross-run input drift")
    return data


def label(song, a, b):
    if song == "touch":
        return {1: "和音の4打", 2: "中央ハの5打", 3.25: "最後の和音"}[a]
    text = "反復　" if a < 0 else ""
    a, b = abs(a), abs(b) - 1
    return text + (f"第{a}小節" if a == b else f"第{a}–{b}小節")


def cut(folder):
    labels = load(HERE / "marks.json")
    require(list(labels) == list(CUTS) == list(NAMES), "Song names and order")
    folder.mkdir(parents=True)
    media = folder / "audio"
    media.mkdir()
    basis = anchors()
    catalog = {}
    clips.ARTISTS = (*clips.ARTISTS, "motion")
    for song, ranges in CUTS.items():
        versions = ["base", *(list(clips.ARTISTS) if song == MOON else ["take"])]
        if song != "echo":
            versions.insert(0, "old")
        takes = [Take(song, k) for k in versions]
        chosen = "take" if song == "echo" else "base"
        info = {"name": NAMES[song], "selected": chosen, "versions": {}, "scenes": []}
        catalog[song] = info
        for t in takes:
            require(t.record == basis[song, t.version], "Not the listener input")
            info["versions"][t.version] = t.record
        for i, (bars, desc) in enumerate(zip(ranges, labels[song], strict=True), 1):
            item = desc | {"bars": label(song, *bars), "tracks": {}}
            info["scenes"].append(item)
            for take in takes:
                a, b = take.bounds(bars)
                x = take.cut(bars)
                require(
                    x.ndim == 2 and x.shape[1] == 2 and np.isfinite(x).all() and np.max(abs(x)) < 1, "Audio"
                )
                dest = media / f"{song}-{i:02d}-{take.version}.wav"
                sf.write(dest, x, 48000, subtype="PCM_24")
                item["tracks"][take.version] = {
                    "url": "audio/" + dest.name,
                    "start": round(a, 6),
                    "end": round(b, 6),
                    "frames": len(x),
                    "sha256": p.digest(dest),
                }
                require(abs(len(x) / 48000 - (b - a)) <= 2 / 48000, "Clip clock")
        # This is only an optional downward playback trim. No audio file is altered.
        quiet = min(t.k for t in takes)
        for t in takes:
            info["versions"][t.version]["trim_db"] = round(20 * math.log10(quiet / t.k), 5)
        print(song, len(ranges), len(takes))
    with (folder / "catalog.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=1, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("new_folder", type=Path)
    cut(a.parse_args().new_folder)
