"""Replay selected hammer observations at 48 decimal digits."""
import csv
from decimal import Decimal as D, localcontext
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

from ..restrike.replay import examine

HERE = Path(__file__).resolve().parent


def summarize(rows):
    def maximum(field, subset):
        return max((abs(v[field]) for v in subset), default=None)

    ordinary = [v for v in rows if v["root"] != 950]
    return dict(
        active=sum(v["active"] for v in rows),
        saturated=[i for i, v in enumerate(rows) if v["root"] == 950],
        saturationMismatch=sum((v["root"] == 950) != (v["solver"] == 950) for v in rows),
        maxSolverError=maximum("error", rows),
        maxBoundedResidual=maximum("boundedResidual", rows),
        maxPosition=maximum("position", rows),
        maxActual=maximum("actualResidual", rows),
        maxActualUnsaturated=maximum("actualResidual", ordinary),
        maxActualBounded=maximum("actualBounded", rows),
        overForceUnsaturated=[i for i, v in enumerate(rows)
                              if v["root"] != 950 and abs(v["actualResidual"]) > D("2e-5")],
        overPosition=[i for i, v in enumerate(rows) if abs(v["position"]) > D("1e-12")],
    )


def inspect(read, label, width):
    wide = int(width == "avx")
    lines = read("checks.txt").splitlines()
    loads = [line.split() for line in lines if line.startswith(f"force {wide} ")]
    upper = [line for line in lines if line.startswith(f"upper {wide} ")]
    returns = [json.loads(line) for line in lines if line.startswith("{") and json.loads(line)["avx"] == wide]
    failures = [line[7:] for line in lines if line.startswith(f"fail {wide} ")]
    assert len(upper) == 21 and len(returns) == 6 and len(loads) == 130
    assert {(v["rate"], v["soft"]) for v in returns} == {
        (r, s) for r in (44100, 48000, 96000) for s in (0, 1)}
    results = []
    with localcontext() as ctx:
        ctx.prec = 48
        for j, (sample, load) in enumerate(zip(csv.DictReader(io.StringIO(read(width + ".csv"))),
                                               loads, strict=True)):
            r = SimpleNamespace(**{k: D.from_float(float(v)) for k, v in sample.items()})
            pair = (51, j) if j < 2 else (37, j - 2)
            assert pair == (r.midi, r.i) == tuple(map(int, load[2:4]))
            assert r.bridge == D.from_float(float(load[4]))
            assert r.active == 1
            data = examine(r, label)
            residual = data["actualResidual"]
            data["actualBounded"] = min(D(0), residual) if r.applied == 950 else residual
            results.append({**vars(r), **data})
    hard = results[1]
    cap = results[2:]
    summary = dict(exit=int(read("hammer.exit")), failures=failures, upper=len(upper), returns=len(returns),
                   hard={k: hard[k] for k in ("bridge", "solver", "applied", "root", "error",
                                              "actualResidual", "midSame", "midOldC", "C", "oldC")},
                   fourth=summarize(results[:2]), cap=summarize(cap),
                   peak=max(v["bridge"] for v in cap),
                   capPass=all(0 <= float(v["bridge"]) <= 950.001 for v in cap)
                   and max(float(v["bridge"]) for v in cap) >= 949.999,
                   hardPass=abs(float(hard["bridge"]) - 203.148) <= 1.)
    return json.loads(json.dumps(summary, default=float)), results


def verify(out, save=False):
    if not __debug__:
        raise RuntimeError("Run without -O to validate all observations")
    summary = {}
    details = io.StringIO()
    writer = None
    for label in ("control", "D1", "D3", "F1", "F3"):
        for width in ("sse", "avx"):
            def read(name):
                key = f"{label}/{name}"
                if isinstance(out, ZipFile):
                    return out.read(key).decode("ascii")
                return (out / key).read_text("ascii")

            item, rows = inspect(read, label, width)
            summary[f"{label}/{width}"] = item
            for row in rows:
                record = dict(model=label, width=width, **row)
                if writer is None:
                    writer = csv.DictWriter(details, fieldnames=list(record))
                    writer.writeheader()
                writer.writerow(record)
            print(label, width, item["failures"], item["hard"]["bridge"], item["capPass"],
                  len(item["cap"]["saturated"]), flush=True)
    if save:
        with (out / "summary.json").open("x", encoding="ascii") as report:
            report.write(json.dumps(summary, indent=2, allow_nan=False))
        with (out / "detail.csv").open("xb") as detail:
            detail.write(details.getvalue().encode("ascii"))
    else:
        saved = out.read("summary.json") if isinstance(out, ZipFile) else (out / "summary.json").read_bytes()
        assert json.loads(saved) == summary
    return summary


if __name__ == "__main__":
    if len(sys.argv) > 1:
        verify(Path(sys.argv[1]))
    else:
        with ZipFile(HERE / "measurements.zip") as archive:
            verify(archive)
