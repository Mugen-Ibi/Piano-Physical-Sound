"""R41l. Standalone archive reader. Neither loads an engine nor imports a benchmark."""
from collections import Counter, defaultdict
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import statistics
import struct
import subprocess
import sys

for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[var] = "1"
import numpy as np

ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / "artifacts/rd07/contract41"
OBS = DATA / "i1"
HOST = ROOT / "research/benchmarks/host"
REV = "343395634626770e59993156249754617a36f763"
RATES = [44100, 48000, 88200, 96000]
NAMES = ["", "transition", "scheduled", "decay"]


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def binary(directory, info):
    assert digest(directory / "CMakeCache.txt") == info["cache_sha256"]
    file = directory / info["binary_subdirectory"] / info["file"]
    assert file.stat().st_size == info["bytes"] and digest(file) == info["sha256"]


def provenance(h, i):
    tree = git("rev-parse", REV + ":engine").decode().strip()
    blobs = {}
    for entry in git("ls-tree", "-r", REV + ":engine").decode().splitlines():
        _, kind, object_id, name = entry.split()
        assert kind == "blob"
        blobs[name] = object_id
    results = {}
    for name in ("win", "linux", "i"):
        obs = name == "i"
        base = DATA / (name + "1")
        source = base / ("instrumented" if obs else "engines/base")
        start, end = read(source / "start.json"), read(source / "finish.json")
        assert start["source"]["engine_tree"] == tree and start["source"]["commit"] == REV
        assert end["start_sha256"] == digest(source / "start.json")
        directory = source / "source/engine"
        assert set(blobs) == set(start["inputs"]) == {
            f.relative_to(directory).as_posix() for f in directory.rglob("*") if f.is_file()}
        changed = []
        for path, object_id in blobs.items():
            raw = (directory / path).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == start["inputs"][path]
            if hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() != object_id:
                changed.append(path)
        assert changed == (["api/atelier.cpp", "physics/strings.cpp"] if obs else [])
        binary(source / "build", end["binary"])
        run = base / "run"
        meta = read(run / "start.json")
        if obs:
            info = read(base / "compiled.json")["inputs"]
            assert meta["compiled"] == digest(base / "compiled.json")
            assert meta["prior"] == h["inputs"]["win"]
            assert i["build"] == info and info["library"] == end["binary"]
            host = info["host"]
            binary(base / "host/build", host)
            for path, sha in info["files"].items():
                assert digest(base / "driver" / path) == sha
            done = read(run / "done.json")["result"]
            assert done == i["manifest"] and done["start"] == digest(run / "start.json")
            for suite, files in done["runs"].items():
                for path, sha in files.items():
                    assert digest(run / suite / path) == sha
        else:
            inputs = meta["inputs"]
            assert digest(run / "summary.json") == h["inputs"][name]
            assert digest(run / "start.json") == read(run / "finish.json")["inputs"]
            assert inputs["models"]["source"] == REV
            info = inputs["models"]["models"]["base"]
            assert info["binary"] == end["binary"]["sha256"] and not start["changes"]
            assert (source / "model.patch").read_bytes() == b""
            host = inputs["host"]["program"]
            binary(run / "host/build", host)
            assert inputs["host"]["abi"] == digest(directory / "include/atelier/atelier.h")
            assert inputs["host"]["source"] == h["abi"]
            for path, sha in h["abi"].items():
                assert digest(HOST / path) == sha
        assert info["manifest"] == digest(source / "finish.json")
        assert info["patch"] == start["patch_sha256"] == digest(source / "model.patch")
        compiler = end["binary"]["observed_cmake"]
        assert all(compiler[k] == v for k, v in host["observed_cmake"].items())
        results[name] = dict(compiler=compiler, os=meta["system"]["os"], cpu=meta["system"]["cpu"],
                             host=host["sha256"], engine=end["binary"]["sha256"], changed=changed)
    return dict(tree=tree, files=len(blobs), builds=results)


def histories(suite):
    if suite == 1:
        return itertools.product([1, 2], range(16), range(16), [False, True])
    if suite == 2:
        return itertools.product([1, 2], RATES, [32, 64, 128, 192, 256, 512, 1024], [1, 8, 16, 32, 64, 88])
    return itertools.product([1, 2], RATES)


def expected(suite, case):
    if suite == 1:
        _, a, b, split = case
        for step, n in enumerate([193, 1, 31, 65, 97, 7, 17, 64]):
            x = a if split and step != 2 else b
            yield n, 48000 if step == 7 else 96000, 0x1f80 + 8192*(x % 4) + 64*((x//4) % 2) + 32768*(x//8), None
    elif suite == 2:
        for pos in range(0, 4097, case[2]):
            yield min(4097-pos, case[2]), case[1], 0x1f80, None
    else:
        events = [(3, 64, 127)]
        for velocity in range(1, 128):
            events.append((3, 67, velocity * 13 % 128))
            events.extend((1, key, velocity) for key in range(21, 109))
            yield 257, case[1], 0x1f80, events
            events = []
        events = [(2, key, 0) for key in range(21, 109)]
        for pedal in (127, 64, 0):
            events.append((3, 64, pedal))
            for pos in range(0, case[1], 512):
                yield min(512, case[1]-pos), case[1], 0x1f80, events
                events = []


def paired(suite):
    data = []
    for name in ("win1", "linux1"):
        directory = DATA / name / "run"
        raw = (directory / f"{suite}-base.bin").read_bytes()
        assert raw == (directory / f"{suite}-repeat.bin").read_bytes()
        for label in ("base", "repeat"):
            recorded = read(directory / "finish.json")["files"][f"{suite}-{label}.bin"]
            assert hashlib.sha256(raw).hexdigest() == recorded
        if suite != 1 and name == "win1":
            assert raw == (OBS / "run" / str(suite) / "abi.bin").read_bytes()
        data.append(raw)
    a, b = data
    pos = 0
    for index, case in enumerate(histories(suite)):
        frames = events = calls = 0
        blocks = []
        for step, (length, rate, settings, pending) in enumerate(expected(suite, case)):
            start = pos
            idx, seq, csr, n, immediate, timed = struct.unpack_from("<6I", a, pos)
            assert (idx, seq, csr, n) == (index, step, settings, length)
            pos += 24
            count = immediate + timed
            if pending is not None:
                assert immediate == len(pending) and not timed
                assert a[pos:pos+16*count] == b"".join(struct.pack("<3If", 0, *e) for e in pending)
            pos += 16*count
            size, hz, backend, held, latched, *controls, zero, fs, es = struct.unpack_from("<5I4fI2Q", a, pos)
            pos += 56
            assert a[start:pos] == b[start:pos], (suite, case, step)
            if suite == 1 and step in (6, 7):
                frames = events = 0
            frames += n
            events += count
            assert (size, hz, backend, zero, fs, es) == (56, rate, case[0], 0, frames, events)
            assert held <= 88 and latched <= 88 and all(0 <= x <= 1 for x in controls)
            calls += a[pos:pos+8*n] != b[pos:pos+8*n]
            blocks.append(np.stack([np.frombuffer(buf, "<f4", 2*n, pos).reshape(n, 2) for buf in data]))
            pos += 8*n
        pair = np.concatenate(blocks, axis=1)
        assert np.isfinite(pair).all()
        yield case, pair, len(blocks), calls
    assert pos == len(a) == len(b)


def squares(pair):
    x, y = pair
    return [float(np.sum(v*v)) for v in (x, y, x-y)]


def db(q):
    x, y, delta = q
    return 10*math.log10(2*delta/(x+y)) if delta and x+y else None


def detail(pair):
    x, y = pair
    q = squares(pair)
    peak = np.abs(x-y)
    frame, channel = map(int, np.unravel_index(peak.argmax(), peak.shape))
    return dict(squares=q, db=db(q), rms=math.sqrt(q[2]/x.size), peak=float(peak.max()),
                db_reference_1=10*math.log10(q[2]/q[0]) if q[2] and q[0] else None,
                db_reference_2=10*math.log10(q[2]/q[1]) if q[2] and q[1] else None,
                frames_above_0_1=int((peak.max(axis=1) > .1).sum()),
                peak_frame=frame, channel=channel, values=pair[:, frame, channel].tolist())


def check_case(row, suite, case, pair, calls, changed):
    x, y = pair.view("<u4")
    mask = x != y
    assert row["case"] == list(case) and row["suite"] == suite
    if suite == 1:
        width, a, b, split = case
        kind = "fixed" if a == b else "flags" if a % 4 == b % 4 else "round"
        assert row["group"] == f"{width}/{'split' if split else 'strike'}/{kind}"
    else:
        assert row["group"] == f"{case[0]}/{case[1]}"
    assert row["calls"] == calls and row["outputs"] == changed and row["frames"] == len(x)
    assert not row["state"] and not row["fields"] and row["first_state"] is None
    assert row["words"] == mask.sum() == row["numeric"] == np.count_nonzero(pair[0] != pair[1])
    assert not row["signed_zeros"] and row["changed_frames"] == mask.any(axis=1).sum()
    if mask.any():
        f, c = divmod(int(mask.argmax()), 2)
        assert row["first"] == [f, c, f"{x[f,c]:08x}", f"{y[f,c]:08x}"]
    else:
        assert row["first"] is None
    p = pair.astype(float)
    assert row["peak"] == np.max(np.abs(p[0]-p[1]))
    q = dict(stereo=squares(p), sum=squares(p.sum(axis=2)), difference=squares(p[:,:,0]-p[:,:,1]))
    if suite > 1:
        # Full complex transform on each channel instead of one-sided doubling.
        windows = np.lib.stride_tricks.sliding_window_view(p, 1024, axis=1)[:, ::512]
        assert row["windows"] == windows.shape[1]
        hann = np.sin(np.arange(1024)*np.pi/1023)**2
        q["spectrum"] = squares(abs(np.fft.fft(windows*hann)))
    assert q.keys() == row["squares"].keys()
    for key, totals in q.items():
        assert np.allclose(totals, row["squares"][key], atol=0, rtol=1e-7), (case, totals, row["squares"][key])
    return row["group"], q


def signals(h):
    rows = iter(map(json.loads, (DATA / "h1/rows.jsonl").read_bytes().splitlines()))
    results, decay, widths = {}, {}, {}
    dimensions = {}
    for suite in (1, 2, 3):
        all_cases = []
        grouped = defaultdict(list)
        for idx, (case, pair, calls, changed) in enumerate(paired(suite)):
            group, q = check_case(next(rows), suite, case, pair, calls, changed)
            grouped[group].append(q)
            all_cases.append((q, calls, changed, pair.shape[1]))
            dimensions[suite, idx] = (case, calls, pair.shape[1])
            if suite != 3:
                continue
            item = detail(pair.astype(float))
            item["spectrum_db"] = db(q["spectrum"])
            decay[str(case)] = item
            if case[1] == 48000:
                widths[case[0]] = pair.astype(float)
                item["stages"] = {}
                for label, segment in zip(("strikes", "127", "64", "0"),
                                          np.split(widths[case[0]], [32639, 80639, 128639], axis=1)):
                    part = detail(segment)
                    part["fraction"] = part["squares"][2] / item["squares"][2]
                    item["stages"][label] = part
        reported = h["results"][NAMES[suite]]
        assert grouped.keys() == reported["groups"].keys()
        for name, entries in grouped.items():
            group = reported["groups"][name]
            assert group["histories"] == len(entries)
            for key in entries[0]:
                total = np.sum([q[key] for q in entries], axis=0).tolist()
                assert abs(db(total)-group[key]["ratio_db"]) < 1e-8
        ref = reported["all"]
        counts = [sum(r[k] for r in all_cases) for k in (1, 2, 3)]
        assert counts == [ref[k] for k in ("calls", "outputs", "frames")]
        out = dict(calls=counts[0], outputs=counts[1], frames=counts[2], histories=len(all_cases))
        for key in all_cases[0][0]:
            total = np.sum([r[0][key] for r in all_cases], axis=0).tolist()
            assert abs(db(total)-ref[key]["ratio_db"]) < 1e-8
            out[key] = db(total)
            if key != "spectrum":
                rms = math.sqrt(total[2]/(counts[2]*(2 if key == "stereo" else 1)))
                assert abs(rms-ref[key]["rms_delta"]) < 1e-12
        results[NAMES[suite]] = out
    assert next(rows, None) is None
    results["decay"]["median_db"] = statistics.median(item["db"] for item in decay.values())
    results["decay"]["fraction_48k"] = (sum(item["squares"][2] for name, item in decay.items() if "48000" in name)
                                       / sum(item["squares"][2] for item in decay.values()))
    results["histories_decay"] = decay
    results["within_host_width_delta_48k"] = {
        name: detail(np.stack([widths[1][k], widths[2][k]])) for k, name in enumerate(["win", "linux"])}
    return results, dimensions


def bisection(words):
    free, old, c, dt, k, power, drag, applied = struct.unpack("<8f", struct.pack("<8I", *words))
    lower, upper = struct.unpack("<2f", struct.pack("<2f", 0.18, 1.9))
    assert c > 0 and dt > 0 and k > 0 and power > 1 and drag >= 0 and 0 <= applied <= 950

    def residual(f):
        new = free - f*c
        factor = max(lower, min(upper, 1 + (new-old)/dt*drag))
        return min(950, k*max(0, 500*(new+old))**power*factor)-f

    lo, hi = 0., 950.
    for _ in range(75):
        mid = (lo+hi)*.5
        if residual(mid) > 0:
            lo = mid
        else:
            hi = mid
    solution = .5*(lo+hi) if free+old > 0 else 0.
    return solution, abs(residual(applied)), abs(solution-applied)


def contacts(i, dimensions):
    rows = iter(map(json.loads, (OBS / "report/cases.jsonl").read_bytes().splitlines()))
    by_group = {}
    unique = set()
    discrepancy = 0.
    checked = 0
    for suite in (2, 3):
        counts = Counter()
        reasons = ("inactive", "threshold", "stalled", "bracket", "truncated")
        maxima = {}
        per_case = {}
        coverage = {}
        seen = set()
        for line in (OBS / "run" / str(suite) / "played.txt").read_text().splitlines():
            cols = line.split()
            idx, reason = map(int, cols[:2])
            case, calls, frames = dimensions[suite, idx]
            assert (idx, reason) not in seen
            seen.add((idx, reason))
            if reason == -1:
                stages, slots, n = map(int, cols[2:])
                assert stages == calls and slots == 88*frames and 0 < n <= slots
                coverage[idx] = n
                continue
            row = next(rows)
            assert row["id"] == idx and row["suite"] == suite and row["case"] == list(case)
            assert 0 <= reason < 5 and row["reason"] == reasons[reason] and len(cols) == 52
            n, limit, positive, seven, *iters = map(int, cols[2:14])
            assert sum(iters) == row["count"] == n and iters == row["iterations"]
            assert seven == iters[-1] == row["seven"] and positive == row["positive"] <= n
            assert limit == row["limit"] == 0 and (reason != 4 or seven == n)
            counts.update(count=n, seven=seven, limit=limit, positive=positive)
            counts[reasons[reason]] += n
            coverage[idx] -= n
            for key, start, offset in (("residual", 14, 22), ("error", 18, 37)):
                exceeded = list(map(int, cols[start:start+4]))
                assert exceeded == row[key]["exceeded"] and exceeded[1:] == [0, 0, 0]
                counts[key+"_over_20uN"] += exceeded[0]
                w = row[key]["worst"]
                value, root = map(float, cols[offset:offset+2])
                phase, pos, iteration, stalls, *words, note = map(int, cols[offset+2:offset+15])
                assert phase == w["call"] < calls and pos == w["row"] and note == w["key"]
                assert iteration == w["iterations"] and stalls == (reason == 2)
                assert [f"{word:08x}" for word in words] == w["words"]
                assert value == w["observed"] and root == w["double_root"]
                solution, residual, error = bisection(words)
                discrepancy = max(discrepancy, abs(root-solution), abs(w["decimal_root"]-solution),
                                  abs(residual-w["decimal_residual"]), abs(error-w["decimal_error"]),
                                  abs(value-(error if key == "error" else residual)))
                unique.add(tuple(words))
                checked += 1
                if value > maxima.get(key, {}).get("N", -1):
                    maxima[key] = dict(N=value, case=case, key=note, call=phase, reason=reasons[reason])
                if suite == 3 and case[1] == 48000:
                    part = per_case.setdefault(str(case), {})
                    part.setdefault(reasons[reason], dict(count=n))[key] = value
        assert len(coverage) == len(list(histories(suite))) and not any(coverage.values())
        ref = i["results"][NAMES[suite]]["all"]
        for k in ("count", "positive", "limit", "seven"):
            assert counts[k] == ref[k]
        for reason in reasons:
            assert counts[reason] == i["results"][NAMES[suite]]["reasons"][reason]["count"]
        for k in ("residual", "error"):
            assert maxima[k]["N"] == ref[k]["worst"]["observed"]
            assert counts[k+"_over_20uN"] == ref[k]["exceeded"][0]
        by_group[NAMES[suite]] = dict(counts=counts, maxima=maxima, decay_48k=per_case)
    assert next(rows, None) is None and checked == i["extrema_checked"] and discrepancy < 5e-12
    return dict(groups=by_group, extrema=checked, unique_float_tuples=len(unique), max_discrepancy_N=discrepancy)


def main():
    if not __debug__:
        raise RuntimeError("Checks require Python without -O")
    h_path, i_path = DATA / "h1/summary.json", OBS / "report/summary.json"
    assert digest(h_path) == "09d9793cb34265743f8e8d694b8bd952e6d10157584ae9160cce035b088331e4"
    assert digest(i_path) == "87db54a7cbeebe97b6e92d94a513a8bc869fe6e81bd41b7634e83a12cb539883"
    h, i = read(h_path), read(i_path)
    assert h["source"] == REV == i["source"]
    assert h["rows"] == digest(DATA / "h1/rows.jsonl")
    assert i["rows"] == digest(OBS / "report/cases.jsonl")
    source = provenance(h, i)
    result, dimensions = signals(h)
    report = dict(revision=REV, numpy=np.__version__, python=sys.version.split()[0], provenance=source,
                  r41h=result, r41i=contacts(i, dimensions))
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
