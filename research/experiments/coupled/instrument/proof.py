"""Summarize the R38c measurements and unchanged Windows regression suite."""
import argparse
from pathlib import Path
import json

from research.framework import provenance as ledger, regression, variant
from research.reproduce import canonical
from . import audio, blocks, variants


def check(ok):
    if not ok:
        raise ValueError("Incomplete or different native evidence")


def read(p):
    return json.loads(p.read_bytes())


def tests(path, identity):
    result, start = read(path/"result.json"), read(path/"start.json")
    check(result["identity"] == start["variant"] == identity and result["archived"] == start["archived"])
    check(result["files"] == {f: ledger.digest(path/f) for f in ("start.json", "check.log", "tests.xml")})
    check(start["code"] == ledger.digest(regression.__file__))
    check(all(ledger.digest(path/k) == v for k, v in start["inputs"].items()))
    check(regression.parse(path/"tests.xml") == result["tests"] and len(result["tests"]) == 24)
    failed = [k for k, v in result["tests"].items() if v != "run"]
    check(bool(failed) == bool(result["returncode"]))
    return dict(seconds=result["seconds"], cases=24, issues=failed, inputs=result["archived"],
                record=ledger.digest(path/"result.json"), files=result["files"])


def abi(x, binary):
    expected = {(r, w, i) for r in blocks.RATES for w in ("sse2", "avx2") for i in range(3)}
    obs = x["data"]
    check(x["engine"]["sha256"] == binary and x["rejected_192k"])
    check(len(obs) == len(expected) and {(r["rate"], r["backend"], r["param"]) for r in obs} == expected)
    check(all(len(r["split"]) == len(blocks.PARTS) and 0 < r["peak"] <= 1 and r["frames"] == r["rate"]//14
              for r in obs))
    checks = [t for r in obs for t in r["split"]]
    check(len(checks) == x["comparisons"] and sum(c["count"] > 0 for c in checks) == x["failures"])
    return dict(checks=len(checks), unequal=x["failures"], peak=max(t["peak"] for t in checks),
                hash=canonical(obs), max_level=max(r["peak"] for r in obs))


def grid(x, binary):
    check(x["fixture"] == ledger.digest(ledger.ROOT/"research/benchmarks/engine_grid.py") and x["library"] == binary)
    groups = x["sweeps"]
    check(len(groups) == 56 and x["buffers"] == len(groups)*88 and x["frames"] == 68080320)
    keys = ("backend", "hz", "velocity", "pedal", "soft")
    check(len({tuple(g[k] for k in keys) for g in groups}) == 56 and all(0 < r["peak"] <= 1 for r in groups))
    return dict(buffers=x["buffers"], frames=x["frames"], peak=max(r["peak"] for r in groups),
                sweeps=canonical(groups), schedule=canonical([[g[k] for k in keys] for g in groups]))


def proof(root, reference, checks, abi_path, grid_folder):
    paths, _ = audio.instruments(root)
    native = read(root/"audit.json")
    data = read(abi_path)
    check(data["parts"] == list(blocks.PARTS) and data["script"] == ledger.digest(blocks.__file__))
    outputs = {}
    for name, path in paths.items():
        sha = ledger.digest(path)
        identity = variant.identity(root/"engines"/name)
        identity.pop("changes")
        g = read(grid_folder/f"{name}.json")
        item = outputs[name] = dict(engine=sha, variant=identity,
                                    ctest=tests(checks/name, identity), blocks=abi(data["results"][name], sha),
                                    grid=grid(g, sha), grid_record=ledger.digest(grid_folder/f"{name}.json"))
        if name == "control":
            expected = read(reference)
            check(expected["sweeps"] == g["sweeps"] and expected["fixture"] == g["fixture"])
            continue
        study = native["summary"][name]
        sources = study["native"]["data"]
        check(sources["sse2"]["sha256"]["sse2.f64"] == sources["avx2"]["sha256"]["avx2.f64"])
        check(sources["sse2"]["sha256"]["sse2.csv"] == sources["avx2"]["sha256"]["avx2.csv"])
        check(study["widths"]["sse2"] == study["widths"]["avx2"])
        obs = study["widths"]["avx2"]
        item.update(numerical=obs["all"], digest=obs["hash"], acquisition=study["native"],
                    by_rate={k: {j: row[j] for j in ("n", "failed", "violations")} for k, row in obs["rate"].items()})
    check(len({r["grid"]["schedule"] for r in outputs.values()}) == 1)
    check(len({r["ctest"]["inputs"] for r in outputs.values()}) == 1)
    return dict(id="R38c", version=ledger.digest(__file__), control_grid=ledger.digest(reference),
                blocks=ledger.digest(abi_path), parts=blocks.PARTS, regression=ledger.digest(regression.__file__),
                methods={k:v for k, v in native.items() if k != "summary"}, audit=ledger.digest(root/"audit.json"),
                instruments=outputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "reference", "checks", "abi", "grids", "destination"):
        parser.add_argument(key, type=Path)
    a = parser.parse_args()
    result = proof(a.root, a.reference, a.checks, a.abi, a.grids)
    ledger.write_new(a.destination, result)
    for model, item in result["instruments"].items():
        print(model, item["ctest"]["issues"], item["blocks"]["unequal"], item["grid"]["peak"])
