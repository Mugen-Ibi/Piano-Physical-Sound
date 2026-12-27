"""R38j. Recheck the timed-out analyze call only, without changing the original test."""

import argparse
import json
import os
import subprocess
import time
from hashlib import sha256
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from .instrument import proof

PLAN = ledger.ROOT / "docs/rd07/timeout-plan.md"
ORDER = ("control", "D1", "F1", "F3", "D3")
SCORE = "examples/moonlight-iii.piano"
EXE = "build/Release/atelier.exe"
LIMIT = 150


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def identity(check, engines):
    require(__debug__, "Assertions required")
    result = {}
    for label in ORDER:
        folder = check / label
        source = variant.identity(engines / label)
        del source["changes"]
        old = proof.tests(folder, source)
        del old["seconds"]
        test = folder / "tests/repertoire.py"
        require("timeout=150, check=True" in test.read_text(encoding="utf8"), "Changed limit")
        if "repertoire" in old["issues"]:
            log = (folder / "tests.xml").read_text(encoding="utf8")
            require(
                any(
                    "subprocess.TimeoutExpired:" in line
                    and "'analyze'" in line
                    and SCORE in line.replace("\\", "/")
                    and "timed out after 150 seconds" in line
                    for line in log.splitlines()
                ),
                "Inspect different failure",
            )
        result[label] = {
            "exe": ledger.build_identity(folder / EXE),
            "original": old,
            "score": ledger.digest(folder / SCORE),
            "test": ledger.digest(test),
            "source": source,
        }
    for k in ("test", "score"):
        require(len({r[k] for r in result.values()}) == 1, "Inputs differ")
    return {
        "order": list(ORDER),
        "details": result,
        "protocol": ledger.digest(PLAN),
        "script": ledger.digest(__file__),
        "limit": LIMIT,
        "version": "R38j",
    }


def content(value):
    raw = value if isinstance(value, bytes) else (value or "").encode("utf8")
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}


def call(folder):
    started = ledger.timestamp()
    begin = time.perf_counter()
    try:
        data = subprocess.run(
            [folder / EXE, "analyze", folder / SCORE],
            cwd=folder,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=LIMIT,
            check=True,
        )
        status = "finished"
    except subprocess.TimeoutExpired as error:
        data = error
        status = "timeout"
    except subprocess.CalledProcessError as error:
        data = error
        status = "failed"
    elapsed = time.perf_counter() - begin
    record = {
        "status": status,
        "seconds": elapsed,
        "started": started,
        "code": getattr(data, "returncode", None),
        "stdout": content(data.stdout),
        "stderr": content(data.stderr),
    }
    if status == "finished":
        values = json.loads(data.stdout)
        score, signal = values["score"], values["audio"]
        record.update(
            notes=score["notes"],
            frames=signal["frames"],
            rms=signal["rms_dbfs"],
            peak=signal["peak_dbfs"],
            limited=signal["above_knee_frames"],
            checks=bool(
                score["notes"] > 0
                and score["sections"]
                and -60 < signal["rms_dbfs"] < -6
                and signal["peak_dbfs"] < 0
                and signal["above_knee_frames"] == 0
            ),
        )
    return record


def run(check, engines, out):
    require(
        all(
            os.environ.get(k) == "1"
            for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "PYTHONDONTWRITEBYTECODE")
        ),
        "Set all three variables to 1",
    )
    plan = identity(check, engines)
    out.mkdir(parents=True)
    ledger.write_new(
        out / "start.json", {"plan": plan, "host": ledger.environment(), "time": ledger.timestamp()}
    )
    for name in ORDER:
        folder = check / name
        require(ledger.digest(folder / EXE) == plan["details"][name]["exe"]["sha256"], "Changed executable")
        item = call(folder)
        ledger.write_new(out / (name + ".json"), item)
        print(name, item["status"], round(item["seconds"], 3), flush=True)
    require(identity(check, engines) == plan, "Inputs changed during test")
    files = {n: ledger.digest(out / (n + ".json")) for n in ("start", *ORDER)}
    ledger.write_new(out / "done.json", {"files": files, "time": ledger.timestamp()})


def read(check, engines, out):
    end = proof.read(out / "done.json")
    require(
        end["files"] == {n: ledger.digest(out / (n + ".json")) for n in ("start", *ORDER)}, "Changed record"
    )
    start = proof.read(out / "start.json")
    require(start["plan"] == identity(check, engines), "Different source")
    results = {n: proof.read(out / (n + ".json")) for n in ORDER}
    for r in results.values():
        require(r["seconds"] > 0 and r["status"] in ("finished", "failed", "timeout"), "Unrecognized status")
        if r["status"] == "timeout":
            require(r["code"] is None and r["seconds"] >= LIMIT, "Invalid timeout")
        elif r["status"] == "finished":
            require(r["code"] == 0 and r["stdout"]["bytes"] > 0 and "checks" in r, "Missing analysis")
        else:
            require(r["code"] not in (None, 0), "Expected CLI failure")
    return {"start": start, "done": end, "results": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("check", "run", "verify"))
    p.add_argument("check", type=Path)
    p.add_argument("engines", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--exclusive", action="store_true")
    a = p.parse_args()
    paths = a.check.resolve(), a.engines.resolve(), a.output.resolve()
    if a.mode == "check":
        print(
            "Original issues", {n: r["original"]["issues"] for n, r in identity(*paths[:2])["details"].items()}
        )
    else:
        if a.mode == "run":
            require(a.exclusive, "Stop other experiments first")
            run(*paths)
        data = read(*paths)
        archive = a.output / "summary.json"
        if a.mode == "run":
            ledger.write_new(archive, data)
        else:
            require(proof.read(archive) == data, "Summary differs")
        print(ledger.digest(archive))
