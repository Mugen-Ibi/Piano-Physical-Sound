"""Attach locally generated A/B pairs to one answer key and score saved responses."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from statistics import median


TRIALS = tuple(f"trial-{i:02d}" for i in range(1, 13))


def identity(folder):
    # Only public audio, never the hidden answers, contributes to this ID.
    # Fixed filenames prevent a JSON key from directing us to other paths.
    fingerprint = hashlib.sha256()
    for name in TRIALS:
        path = folder / (name + ".wav")
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size < 2_000_000:
            raise ValueError(f"invalid listening file: {name}")
        fingerprint.update(hashlib.sha256(path.read_bytes()).digest())
    return fingerprint.hexdigest()


def validate(trials):
    if (not isinstance(trials, dict) or trials.keys() != set(TRIALS)
            or any(not isinstance(row, dict) or row.get("recording") not in ("A", "B")
                   for row in trials.values())):
        raise ValueError("expected 12 trials with A/B positions")


def prepare(folder, trials, *, run=None):
    validate(trials)
    session = identity(folder)
    key = {"session": session, "trials": trials}
    if run is not None:
        key["run"] = run
    template = Path(__file__).with_name("audition.html").read_text(encoding="utf-8")
    if template.count("__SESSION_ID__") != 1:
        raise ValueError("invalid listening page template")
    with (folder / "responses.csv").open("x", newline="", encoding="utf-8-sig") as output:
        writer = csv.writer(output)
        writer.writerow(["trial", "recording", "a_naturalness", "b_naturalness", "comments", "session"])
        for trial in TRIALS:
            writer.writerow([trial, "", "", "", "", session])
    with (folder / "answer-key.json").open("x", encoding="utf-8") as output:
        json.dump(key, output, indent=2)
        output.write("\n")
    page = folder / ("index.html" if run is None else "audition.html")
    with page.open("x", encoding="utf-8") as output:
        output.write(template.replace("__SESSION_ID__", session))


def score(folder, answers, *, allow_legacy=False):
    key = json.loads((folder / "answer-key.json").read_text(encoding="utf-8"))
    remaining = key["trials"]
    validate(remaining)
    session = key.get("session")
    if not (allow_legacy and "session" not in key) and session != identity(folder):
        raise ValueError("audio and answer key are from different listening sets")
    correct, real, synth = 0, [], []
    with answers.open(newline="", encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            if row.get("session") != session:
                raise ValueError("response and answer key are from different listening sets")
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
    return {"correct": correct, "trials": len(real),
            "median_naturalness_recording": median(real), "median_naturalness_model": median(synth)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="listening set with the WAVs and answer-key.json")
    parser.add_argument("answers", type=Path, help="completed CSV from this set")
    args = parser.parse_args()
    try:
        print(json.dumps(score(args.folder, args.answers)))
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        parser.error(str(error))
