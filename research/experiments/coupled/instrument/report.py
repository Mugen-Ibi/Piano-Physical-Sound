"""R38d. Compare the same physical laws in three independent measurement paths."""
import argparse
from pathlib import Path
import json

from research.framework import provenance as ledger
from research.experiments.velocity import contrasts, field
from research.reproduce import canonical
from . import variants, audio

# field v1 all 103 R32 log development notes. No new recording is opened.
R32 = "b7dcc13cd8c328d04d93dd51c23105356958b479221acbeb2c3c7cddcf55eae3"


def audit(parent, target, prefix, runs=ledger.RUNS):
    before = json.loads((parent/"audit.json").read_bytes())
    start, end, records = audio.load(parent, target)
    names = start["names"]
    if names != list(variants.MODELS):
        raise ValueError("Wrong instruments")
    dynamic = contrasts.summarize(records, names)
    paths = audio.instruments(parent)[0]
    static = field.study(prefix, parent/"engines", paths, runs)
    if static["baseline"] != R32:
        raise ValueError("Different R32 control")
    signals = {k: canonical([r[k]["hash"] for r in records]) for k in names}
    if len(set(signals.values())) != len(signals):
        raise ValueError("Indistinct instruments")
    holds = {}
    for i, name in enumerate(names[1:], 1):
        tests = []
        for width, data in before["summary"][name]["widths"].items():
            if data["all"]["failed"]:
                tests.append("R38c_" + width)
        for k in ("maps", "b1"):
            if dynamic[k]["holds"][i]:
                tests.append(k + "_span")
        for piano, metrics in static["results"][name].items():
            tests.extend(piano + "_" + flag for flag in metrics["hold"])
        holds[name] = tests
    return dict(id="R38d", script=ledger.digest(__file__), method=ledger.digest(contrasts.__file__),
                start=start, output=end, audio=signals, field=static, dynamics=dynamic, holds=holds)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("prefix")
    p.add_argument("out", type=Path)
    p.add_argument("--runs", type=Path, default=ledger.RUNS)
    a = p.parse_args()
    data = audit(a.folder, a.target, a.prefix, a.runs)
    print(data["holds"])
    ledger.write_new(a.out, data)
