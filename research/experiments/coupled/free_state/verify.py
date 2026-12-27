"""Check an existing successful run without compiling, executing it or writing files."""
import csv
import json
import sys
from run import RD, sha, sources


def check(name):
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    parent = RD / "free-state38"
    out = (parent / name).resolve()
    assert out.parent == parent
    assert json.loads((out / "sources.json").read_text()) == sources()
    summary = json.loads((out / "summary.json").read_text())
    for width in ("sse2", "avx2"):
        info = summary[width]
        d = out / width
        assert info["exit"] == 0
        for attr, file in (("exe", "compare.exe"), ("csv", "results.csv"), ("log", "diagnostic.log")):
            assert info[attr] == sha(d / file)
        assert (d / "diagnostic.log").read_text().splitlines() == [
            "MSVC=195237032 MXCSR=0x1f80 rate=48000"]
        with (d / "results.csv").open() as data:
            rows = list(csv.DictReader(data))
        assert len(rows) == 264
        for candidate, base in (("L1", "D1"), ("V1", "D1"), ("V3", "D3")):
            group = [r for r in rows if r["candidate"] == candidate]
            assert [int(r["midi"]) for r in group] == list(range(21, 109))
            totals = info["totals"][candidate]
            assert all(sum(int(r[k]) for r in group) == v for k, v in totals.items())
            for row in group:
                assert row["parent"] == base
                r = {k: int(v) for k, v in row.items() if k not in ("candidate", "parent")}
                assert r["physical_samples"] == 12652 and r["samples"] == 12716
                assert r["split_blocks"] == 528 and r["single_states"] == 12726
                assert r["damped"] == (r["midi"] < 89)
                assert r["wires"] in (1, 2, 3)
                assert 0 < r["zero_negative"] == r["pairs"] <= 384
                assert r["pairs"] % ((r["wires"] + 1) * (8 if width == "avx2" else 4)) == 0
                assert r["physical_mismatches"] == r["synthetic_mismatches"] == r["coverage_errors"] == 0
                active = 2 + 4  # latch and release events, then four live synthetic samples
                # After expiration, repeat strike 1 for 53 frames. High notes
                # can already return to packed state before this window ends.
                active += max(0, 53 - r["end1"])
                for i, (start, end) in enumerate(((1, 7628), (7629, 10887), (10953, 12652)), 1):
                    stop = r[f"end{i}"]
                    assert start <= stop < end and r[f"free{i}"] == stop + 1
                    active += end - stop
                assert r["active_packed"] == (active if candidate.startswith("V") else 0)
            print(width, candidate, "88 keys OK", "physical", sum(int(r["physical_samples"]) for r in group),
                  "signed seeds (-0)", sum(int(r["zero_negative"]) for r in group),
                  "packed reads", totals["active_packed"], "end1 range",
                  min(int(r["end1"]) for r in group), max(int(r["end1"]) for r in group))


if __name__ == "__main__":
    check(sys.argv[1])
