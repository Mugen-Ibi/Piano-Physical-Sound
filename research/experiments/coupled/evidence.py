"""Collect R38e/f/g after verification. Do not mutate or filter primary reports."""

import argparse
import json
from pathlib import Path

from research.framework import provenance as ledger
from research.reproduce import canonical

from .handover import isolate, report
from .precision import analysis, blocks, capture, repeat, replay, variants


def expect(condition, why):
    if not condition:
        raise ValueError(why)


def verified_widths(record, native, key):
    """Store both width identities and one exact copy of identical derived statistics."""
    expect(record[key] == native, "Measurement manifest differs from original")
    widths = record["widths"]
    expect(set(widths) == set(capture.WIDTHS) == {"sse2", "avx2"}, "Missing width")
    expect(canonical(widths["sse2"]) == canonical(widths["avx2"]), "Distinct results must be stored separately")
    outputs = native["result"]["outputs"]

    def data(w):
        return {Path(f).suffix: v for f, v in outputs["probe_" + w]["files"].items()}

    expect(data("sse2") == data("avx2") and data("avx2"), "Width-dependent trace")
    y = {k: v for k, v in record.items() if k not in (key, "widths")}
    return {**y, "traces": native, "common": widths["sse2"]}


def assemble(root, transfers, earlier, inputs):
    expect(__debug__, "Enable assertions")
    paths = {
        "single": root / "audit.json",
        "repeat": root / "repeat.json",
        "blocks": root / "blocks.json",
        **{k: transfers / (k + ".json") for k in isolate.KINDS},
    }

    def digests():
        return {k: ledger.digest(v) for k, v in paths.items()}

    before = digests()
    records = {k: json.loads(p.read_bytes()) for k, p in paths.items()}
    e, f, b = records["single"], records["repeat"], records["blocks"]
    expect(
        e["id"] == b["study"] == "R38e"
        and f["id"] == "R38f"
        and e["gates"] == analysis.base.GATES
        and f["limits"] == replay.LIMITS
        and e["switch_limit"] == analysis.HANDOFF
        and b["audit"] == before["single"]
        and e["reference"] == ledger.digest(earlier / "audit.json")
        and e["inputs"] == analysis.trial.verified(inputs)["finish"],
        "Different baseline, gates or reference loads",
    )
    expect(
        e["script"] == f["algorithm"] == ledger.digest(analysis.__file__)
        and f["plan"] == ledger.digest(repeat.PLAN)
        and f["script"] == ledger.digest(replay.__file__)
        and b["script"] == ledger.digest(blocks.__file__)
        and b["metric"] == ledger.digest(blocks.blocks.__file__)
        and e["metrics"] == f["metrics"] == ledger.digest(analysis.reference.__file__)
        and e["algorithm"] == ledger.digest(analysis.base.__file__),
        "Changed code",
    )
    expect(
        set(e["methods"]) == set(f["methods"]) == set(b["results"]) == set(variants.MODELS),
        "Missing or additional method",
    )

    for name in variants.MODELS:
        print("checking", name, flush=True)
        native = capture.verify(root / "engines", root / "probes", name)
        e["methods"][name] = verified_widths(e["methods"][name], native, "native")
        f["methods"][name] = verified_widths(f["methods"][name], repeat.verify(root, name), "native")
    for kind in isolate.KINDS:
        g = records[kind]
        expect(
            g["id"] == "R38g"
            and g["kind"] == kind
            and set(g["results"]) == set(isolate.NAMES)
            and g["plan"] == ledger.digest(isolate.PLAN)
            and g["script"] == ledger.digest(report.__file__)
            and g["rounding"] == ledger.digest(report.rounding.__file__),
            "Changed handover control",
        )
        for name in isolate.NAMES:
            native = isolate.verify(root, transfers, kind, name)
            g["results"][name] = verified_widths(g["results"][name], native, "evidence")
    expect(digests() == before, "Input changed during archive")
    return {
        "id": "R38efg",
        "source": variants.SOURCE,
        "script": ledger.digest(__file__),
        "originals": before,
        "widths": capture.WIDTHS,
        "reports": records,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("root", "transfers", "earlier", "inputs", "out"):
        p.add_argument(option, type=Path)
    a = p.parse_args()
    result = assemble(a.root, a.transfers, a.earlier, a.inputs)
    ledger.write_new(a.out, result)
    print(result["id"], canonical(result))
