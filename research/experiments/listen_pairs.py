"""Archive a completed pair of reversed MAPS pilots without exporting PCM or private keys."""
import argparse
from pathlib import Path
import sys

import numpy as np
from scipy.io import wavfile

from research.framework import provenance as ledger

sys.path.insert(0, str(ledger.ROOT/"research/tools"))
import eartrial as ear
import maps_pilot as pilot


def stimulus(folder, trial):
    rate, data = wavfile.read(folder/"public"/(trial+".wav"))
    n = int(pilot.FMT["seconds"]*rate)
    gap = int(pilot.FMT["gap"]*rate)
    if (rate != pilot.FMT["rate"] or data.dtype != np.int16 or data.shape != (2*n+gap, 2)
            or np.any(data[n:n+gap])):
        raise ValueError("Invalid WAV or separator")
    return data[:n].tobytes(), data[n+gap:].tobytes()


def archive(first, second, *, model="gpt-6.3-astra"):
    pairs = pilot.compare(first, second)
    previous, sessions = {}, []
    for i, folder in enumerate((first, second)):
        run = dict(model=model)
        for name in ("screen", "task"):
            where = folder/name
            key, answers = ear.load_run(where)
            if (len({r["session"] for r in answers}) != 1 or not all(r["comment"] for r in answers)
                    or key["mode"] != ("pilot" if name == "task" else "screen")):
                raise ValueError("Only completed development pilots")
            label = answers[0]["session"]
            if label != run.setdefault("listener", label):
                raise ValueError("Inconsistent listener")
            data = []
            for answer in answers:
                wanted = answer["trial"]
                t = key["trials"][wanted]
                if name == "task":
                    aud = stimulus(where, wanted)
                    if i == 0:
                        previous[t["unit"]] = aud
                    elif previous.pop(t["unit"])[::-1] != aud:
                        raise ValueError("Different stimuli after order reversal")
                data.append({k: answer[k] for k in ("trial", "choice", "comment")} |
                            {k: t[k] for k in ("unit", "kind", "stratum", "correct", "audio_sha256") if k in t})
            run[name] = dict(scores=ear.score(argparse.Namespace(folder=where)), trials=data,
                             commitment=ear.read_json(where/"commitment.json"))
        sessions.append(run)
    if previous:
        raise ValueError("Incomplete pairing")
    source = ear.read_json(first/"task/private/key.json")["provenance"]
    return dict(type="unregistered development pilot, shared filesystem, one session per batch",
                sessions=sessions, comparison=pairs, stimulus=source, archive=ledger.digest(__file__))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--verify-prior", type=Path)
    args = cli.parse_args()
    report = archive(args.first, args.second)
    if args.verify_prior and report["sessions"] != ear.read_json(args.verify_prior)["sessions"]:
        raise ValueError("Previously archived listening results differ")
    ledger.write_new(args.out, report)
    print(report["comparison"])
