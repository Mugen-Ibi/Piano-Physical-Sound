"""Audit a continuous 2 x 2 render of the 1915 score. No concatenated performances."""

import argparse
import json
from pathlib import Path

from research.experiments.recital07 import play, second, second_verify, verify
from research.tools import moonlight as score
from research.tools import moonlight_review as review
from tests import moonlight_audit as audit


def compare(series):
    a, b, c, d = (series[k] for k in "ABCD")
    return {"engine_old_score_db": b - a, "engine_new_score_db": d - c,
            "reading_original_engine_db": c - a, "reading_new_engine_db": d - b,
            "interaction_db": (d - c) - (b - a)}


def run(kern, mxl, beta, exe, stems, folder, control=False):
    old, new = score.build(kern), second.perform(kern, concert=True)
    first, alternative = play.perform(kern), second.perform(kern)
    # Verify the entire repeat and both surrounding transitions. Never splice the audio.
    for i, row in enumerate(new[0]):
        other = first if 65 <= i < 128 else alternative
        assert row == other[0][i], i
    folder.mkdir(parents=True)
    # Audit the actual concert render input, even when the bundled reading changes.
    path = stems / "concert.piano"
    original = beta / "examples/moonlight-iii.piano"
    old_cli = beta / "atelier.exe"
    proof = {"kern": review.digest(kern), "mxl": review.digest(mxl),
             "original_engine": review.digest(old_cli), "new_engine": review.digest(exe),
             "changed": verify.compare(old, new, folder)}
    with (stems / "first.piano").open(encoding="utf8") as f:
        assert f.read() == score.serialize(*first)
    proof["onsets"] = second_verify.compare_events(
        first, new, verify.stream(exe, stems / "first.piano"), verify.stream(exe, path))
    matches = audit.read_mxl(mxl)
    checked = audit.audit(matches, audit.read_piano(path))
    assert checked["issue_count"] == 0
    marks = audit.examine(path.resolve(), mxl.resolve(), exe.resolve(), matches)
    checked["performance"] = {k: v for k, v in marks.items() if k not in ("mark_onsets", "sf_pedal_pairs")}
    proof["independent_audit"] = checked

    data, recordings = {}, {}
    for label in "ABCD":
        cli = old_cli if label in "AC" else exe
        source, result = (original, old) if label in "AB" else (path, new)
        wav = stems / (label + ".wav")
        midi = stems / (label + ".mid")
        entry = verify.report(cli, source, midi, wav, result)
        if label in "CD":
            entry["phrasing"] = second_verify.local(result, wav)
            if control:
                entry["omission"] = second_verify.attack_control(source, wav, cli, folder / label)
        recordings[label] = review.Take(source), wav
        data[label] = entry
    for a, b in ("AB", "CD"):
        assert data[a]["midi_sha256"] == data[b]["midi_sha256"]
        assert data[a]["wav"]["frames"] == data[b]["wav"]["frames"]
    proof["conditions"] = data
    proof["difference_by_section"] = {
        name: compare({k: row["k_weighted_db"][name] for k, row in data.items()})
        for name in data["A"]["k_weighted_db"]
    }
    for labels, filename in (("AD", "comparison"), ("ABCD", "factorial")):
        reel = folder / (filename + ".wav")
        starts = review.assemble(reel, [recordings[k] for k in labels])
        proof[filename] = {"order": labels, "seconds": starts, "sha256": review.digest(reel)}
    with (folder / "concert.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(review.rounded(proof), f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("kern", "mxl", "beta", "exe", "stems", "folder"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--control", action="store_true", help="also omit the same two attacks on both pianos")
    run(**vars(ap.parse_args()))
