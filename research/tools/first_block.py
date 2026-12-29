"""R31. Synthetic first-callback measurements for isolated copies of R30."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import statistics as st
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PHASES = ("first", "early", "middle", "transition", "tail")
SIZES = (32, 64, 192)
RATE = 96000
METRICS = ("press", *PHASES, "empty16")

CMAKE = """
add_executable(first_full EXCLUDE_FROM_ALL tests/first_block.cpp)
target_link_libraries(first_full PRIVATE model)
target_compile_definitions(first_full PRIVATE FIRST_FULL)
add_executable(first_split EXCLUDE_FROM_ALL tests/first_block.cpp src/split_model.cpp)
target_link_libraries(first_split PRIVATE model)
target_compile_definitions(first_split PRIVATE FIRST_FULL FIRST_SPLIT)
foreach(probe IN ITEMS first_bank first_narrow first_record first_replay first_slices)
  add_executable(${probe} EXCLUDE_FROM_ALL tests/first_block.cpp)
  if(NOT probe STREQUAL "first_narrow")
    target_compile_options(${probe} PRIVATE /arch:AVX2 /fp:precise)
    target_compile_definitions(${probe} PRIVATE ATELIER_WIDE)
  endif()
endforeach()
target_compile_definitions(first_slices PRIVATE FIRST_SLICES)
target_compile_definitions(first_record PRIVATE FIRST_RECORD)
add_executable(first_sse_record EXCLUDE_FROM_ALL tests/first_block.cpp)
target_compile_definitions(first_sse_record PRIVATE FIRST_RECORD)
target_compile_definitions(first_replay PRIVATE FIRST_REPLAY)
foreach(probe IN ITEMS first_edges first_sse_edges)
  add_executable(${probe} EXCLUDE_FROM_ALL tests/first_block_edges.cpp)
  target_link_libraries(${probe} PRIVATE model)
  target_compile_definitions(${probe} PRIVATE FIRST_RECORD)
endforeach()
target_compile_options(first_edges PRIVATE /arch:AVX2 /fp:precise)
target_compile_definitions(first_edges PRIVATE ATELIER_WIDE)
"""


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected source at {old!r}")
    return text.replace(old, new)


def instrumentation(src):
    start = src.index("        ContactSum projection;", src.index("float hammer("))
    end = src.index("        float midpoint =", start)
    predict = src[start:end].replace("        float freeCompression =", "        freeCompression =")
    src = src[:start] + """        Event &event = tape[cursor++];
        float freeCompression;
#ifdef FIRST_REPLAY
        const volatile Event &record = event;
        const float savedCompression = record.prediction;
        const float savedForce = record.force;
        if (bypass & 1)
            freeCompression = savedCompression;
        else
#endif
        {
""" + predict + """        }
#ifdef FIRST_RECORD
        event = {freeCompression, 0, midi, 0};
#endif
""" + src[end:]
    src = replace(src, "        if (midpoint > 0) {", """#ifdef FIRST_REPLAY
        if (bypass & 2)
            force = savedForce;
        else
#endif
        if (midpoint > 0) {""")
    loop = "            for (int it = 0; it < 7; ++it) {"
    src = replace(src, loop, loop + """
#ifdef FIRST_RECORD
                ++event.iterations;
#endif""")
    return replace(src, "        vh -= dt * force / mass;", """#ifdef FIRST_RECORD
        event.force = force;
#endif
        vh -= dt * force / mass;""")


def sliced(src):
    src = replace(src, "        float midpoint =", """        if (!sampleIn)
            nextSlice->stamp<1>();
        float midpoint =""")
    src = replace(src, "        vh -= dt * force / mass;", """        if (!sampleIn)
            nextSlice->stamp<2>();
        vh -= dt * force / mass;""")
    # A 192-frame callback is split internally. A key can finish contact
    # and enter the free path before the end of the same callback.
    begin = """                if (!--sampleIn) {
                    nextSlice->impact = !!contact;
                    nextSlice->stamp<0>();
                }
"""
    end = """
                if (!sampleIn) {
                    nextSlice->stamp<3>();
                    ++nextSlice;
                    sampleIn = 31;
                }"""
    general = "                a = contact ? step<S, true>"
    last = "                                         : step<S, false>(loss, field.contact[i], field.upper[i]));"
    free = "                a = step<S, false, phase>(loss, field.contact[i], field.upper[i]);"
    src = replace(src, general, begin + general)
    src = replace(src, last, last + end)
    return replace(src, free, begin + free + end)


def prepare(tree, baseline=True):
    if (tree / "tests/first_block.cpp").resolve() == ROOT / "tests/first_block.cpp":
        raise ValueError("Use a separate archive")
    cmake = tree / "CMakeLists.txt"
    code = cmake.read_text(encoding="utf8")
    if "add_executable(first_full " not in code:
        targets = CMAKE
        if not baseline:
            targets = replace(targets, "first_replay first_slices)", "first_replay)")
            targets = replace(targets, "target_compile_definitions(first_slices PRIVATE FIRST_SLICES)", "")
        cmake.write_text(code + targets, encoding="utf8", newline="\n")
    shutil.copyfile(ROOT / "tests/first_block.cpp", tree / "tests/first_block.cpp")
    shutil.copyfile(ROOT / "tests/first_block_edges.cpp", tree / "tests/first_block_edges.cpp")
    model = (tree / "src/strings.cpp").read_text(encoding="utf8")
    piano = (tree / "src/piano.cpp").read_text(encoding="utf8")
    piano = replace(piano, "namespace piano {", """unsigned long long bankCycles{};
static unsigned long long readBankClock() {
    ULONG64 c{};
    if (!QueryThreadCycleTime(GetCurrentThread(), &c))
        std::abort();
    return c;
}
namespace piano {""")
    call = "        strings->block(l, r, n, lift, bass, longBridge);"
    piano = replace(piano, call, "        auto startBank = readBankClock();\n" + call +
                    "\n        bankCycles += readBankClock() - startBank;")
    (tree / "src/split_model.cpp").write_text(piano, encoding="utf8", newline="\n")
    if baseline:
        (tree / "src/slices.cpp").write_text(sliced(model), encoding="utf8", newline="\n")
    (tree / "src/first_strings.cpp").write_text(instrumentation(model), encoding="utf8", newline="\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def probe(exe, case, count, folder, mode=0):
    keys, block, scenario = case
    raw, tape = folder / "signal.bin", folder / "tape.bin"
    lines = subprocess.check_output([str(exe), *map(str, case), str(count), str(mode), str(raw), str(tape)]).splitlines()
    hz, trials = map(int, lines[0].split())
    if len(lines) != 1 + count + (5 if exe.stem.endswith("_record") else 0) or count != trials:
        raise ValueError(f"Incomplete callback timings from {exe}")
    outputs = 2 if exe.stem in ("first_full", "first_split") else 4
    if raw.stat().st_size != 4 * outputs * (6144 + (2112 if scenario else 0)):
        raise ValueError(f"Truncated output from {exe}")
    rows = []
    for line in lines[1:count + 1]:
        values = list(map(int, line.split()))
        if len(values) != (19 if exe.stem == "first_split" else 14):
            raise ValueError("Malformed timings")
        stats = {}
        for label, c, w in zip(METRICS, values[::2], values[1::2]):
            stats[label + "_cycles"] = c
            stats[label + "_us"] = w * 1e6 / hz
        if exe.stem == "first_split":
            for name, elapsed in zip(PHASES, values[14:]):
                stats[name + "_bank"] = elapsed
        for unit in ("cycles", "us"):
            stats["initial_" + unit] = stats["press_" + unit] + stats["first_" + unit]
        rows.append(stats)
    data = rows[0].copy()
    for k in rows[0]:
        data["cold_" + k] = rows[0][k]
        data[k] = st.median(row[k] for row in rows[1:]) if count > 1 else rows[0][k]
    data["late"] = sum(row["initial_us"] > 1e6 * block / RATE for row in rows)
    info = {}
    if exe.stem.endswith("_record"):
        sample = tape.read_bytes()
        records = list(struct.iter_unpack("<ffii", sample))
        info = dict(tape_sha256=sha(tape), events=len(records), counts={})
        if any(not math.isfinite(p + f) or not 0 <= f <= 950 or not 0 <= it <= 7 or not 21 <= key <= 108
               for p, f, key, it in records):
            raise ValueError("Invalid hammer records")
        info["per_key_sha256"] = grouped_sha(sample)
        end = None
        for phase, line in zip(PHASES, lines[1+count:]):
            lo, hi = map(int, line.split())
            if not 0 <= lo <= hi <= len(records) or (end is not None and end != lo):
                raise ValueError("Invalid phase offsets")
            end = hi
            part = records[lo:hi]
            info["counts"][phase] = dict(events=len(part), positive=sum(f > 0 for _, f, _, _ in part),
                                         iterations=sum(it for _, _, _, it in part))
        if end != len(records) or not records:
            raise ValueError("Incomplete tape")
    return data, sha(raw), info


def exe(tree, kind):
    return tree / "obj/Release" / ("first_" + kind + ".exe")


def cases():
    for scenario in range(3):
        for keys in (64, 88):
            for block in SIZES:
                yield keys, block, scenario


def order(labels, repeats, rng):
    current = list(labels)
    for i in range(repeats):
        if i % 2:
            current.reverse()
        else:
            rng.shuffle(current)
        yield tuple(current)


def quartiles(data):
    return [round(x, 3) for x in st.quantiles(data, n=4, method="inclusive")]


def estimates(row):
    """Share the interaction equally; keep the raw four corners and the probe tax visible."""
    full, split, bare = (row[k] for k in ("full", "split", "bank"))
    both, drop_p, drop_s, neither = (row[k]["first_cycles"] for k in ("00", "01", "10", "11"))
    if both <= 0 or full["initial_cycles"] <= 0 or split["initial_cycles"] <= 0 or bare["first_cycles"] <= 0:
        raise ValueError("Clock resolution too low")
    prediction = .5 * (both - drop_p + drop_s - neither)
    solve = .5 * (both - drop_s + drop_p - neither)
    bank = split["first_bank"]
    total = split["press_cycles"] + split["first_cycles"]
    if total <= 0 or not 0 <= bank <= split["first_cycles"]:
        raise ValueError("Inconsistent nested clocks")
    return dict(press_pct=100 * split["press_cycles"] / total, bank_pct=100 * bank / total,
                other_pct=100 * (split["first_cycles"] - bank) / total,
                predict_pct=100 * bank / total * prediction / both,
                solve_pct=100 * bank / total * solve / both,
                remainder_pct=100 * bank / total * neither / both,
                interaction_pct=100 * (both - drop_p - drop_s + neither) / both,
                replay_tax_pct=100 * (both / bare["first_cycles"] - 1),
                split_tax_pct=100 * (split["initial_cycles"] / full["initial_cycles"] - 1),
                bank_predict_pct=100 * prediction / both, bank_solve_pct=100 * solve / both,
                bank_remainder_pct=100 * neither / both)


def decompose(tape, steps):
    entries = list(struct.iter_unpack("<4Q4Iii", tape.read_bytes()))
    if len(entries) != steps + 1024:
        raise ValueError("Missing sparse timings")
    calibration = []
    for row in entries[steps:]:
        if not row[9]:
            raise ValueError("Malformed empty stamp")
        if len(set(row[4:8])) == 1:
            calibration.extend(row[i+1] - row[i] for i in range(3))
    overhead = st.median(calibration)
    durations = []
    for row in entries[:steps]:
        if row[9] or row[8] not in (0, 1):
            raise ValueError("Malformed sampled stamp")
        valid = (0, 1, 2, 3) if row[8] else (0, 3)
        if len(set(row[i+4] for i in valid)) != 1:
            continue
        if any(row[x] > row[y] for x, y in zip(valid, valid[1:])):
            raise ValueError("Clock reversed")
        if row[8]:
            durations.append(tuple(row[i+1] - row[i] - overhead for i in range(3)))
        else:
            durations.append((0, 0, row[3] - row[0] - overhead))
    pred, solve, update = map(sum, zip(*durations))
    total = pred + solve + update
    return dict(steps=steps, migrated=steps-len(durations), impacts=sum(row[8] for row in entries[:steps]),
                stamp_ticks=overhead, predict_ticks=pred, solve_ticks=solve, update_ticks=update,
                predict_pct=100*pred/total, solve_pct=100*solve/total, update_pct=100*update/total)


def slices(tree, case, repeats, folder, rng):
    hashes, rows = set(), []
    for labels in order(["bank", "slices"], repeats, rng):
        values = {}
        for kind in labels:
            sample, digest, _ = probe(exe(tree, kind), case, 32, folder)
            values[kind] = sample["first_cycles"]
            hashes.add(digest)
        metrics = decompose(folder / "tape.bin", case[0]*case[1])
        metrics.update(bank_cycles=values["bank"], sampled_cycles=values["slices"],
                       tax_pct=100*(values["slices"]/values["bank"]-1))
        rows.append(metrics)
    if len(hashes) != 1:
        raise ValueError(f"Stamp changed direct output at {case}")
    result = {k: quartiles([v[k] for v in rows]) for k in rows[0]}
    print(case, *(round(result[k][1], 2) for k in ("predict_pct", "solve_pct", "update_pct", "tax_pct")),
          flush=True)
    return dict(case=case, sha256=hashes.pop(), metrics=result, pairs=rows)



def matrix(tree, case, repeats, count, folder, rng):
    _, bank_hash, trace = probe(exe(tree, "record"), case, 1, folder)
    parts = {"bank": ("bank", 0), "full": ("full", 0), "split": ("split", 0),
             **{f"{b:02b}": ("replay", b) for b in range(4)}}
    full_hashes, rows, metrics = set(), [], []
    for labels in order(parts, repeats, rng):
        values = {}
        for label in labels:
            kind, mode = parts[label]
            sample, raw, _ = probe(exe(tree, kind), case, count, folder, mode)
            if kind in ("full", "split"):
                full_hashes.add(raw)
            elif raw != bank_hash:
                raise ValueError(f"Replay changed direct output at {case}, mask {label}")
            values[label] = sample
        metrics.append(estimates(values))
        rows.append({k: {f: round(v[f], 4) for f in ("initial_cycles", "press_cycles", "first_cycles",
                                                      "empty16_cycles", "first_bank") if f in v}
                     for k, v in values.items()})
    if len(full_hashes) != 1:
        raise ValueError(f"Inner clock changed output at {case}")
    result = {k: quartiles([v[k] for v in metrics]) for k in metrics[0]}
    print(case, *(round(result[k][1], 2) for k in ("press_pct", "predict_pct", "solve_pct", "remainder_pct",
                                                 "other_pct", "split_tax_pct", "replay_tax_pct")), flush=True)
    return dict(case=case, metrics=result, paired_cycles=rows, trace=trace, bank_sha256=bank_hash,
                full_sha256=full_hashes.pop())


def summary(series):
    medians = {k: {label: round(st.median(x[label] for x in runs), 4) for label in runs[0]}
               for k, runs in series.items()}
    for k, runs in series.items():
        medians[k]["late"] = sum(x["late"] for x in runs)
    base, candidate = series["base"], series["candidate"]
    delta = {}
    for label in base[0]:
        if label != "late" and all(x[label] > 0 for x in base):
            delta[label] = quartiles([100 * (b[label] / a[label] - 1) for a, b in zip(base, candidate)])
    return medians, delta


def compare(trees, kind, case, repeats, count, folder, rng):
    hashes = set()
    results = {k: [] for k in trees}
    for pair in order(trees, repeats, rng):
        for name in pair:
            sample, digest, _ = probe(exe(trees[name], kind), case, count, folder)
            hashes.add(digest)
            results[name].append(sample)
    if len(hashes) != 1:
        raise ValueError(f"Signal mismatch at {case} {kind}")
    medians, delta = summary(results)
    print(kind, case, *(round(delta[k + "_cycles"][1], 2) for k in
                        ("press", "first", "initial", "early", "middle", "tail")), flush=True)
    return dict(case=case, kind=kind, sha256=hashes.pop(), medians=medians, delta_pct=delta)


def grouped_sha(sample):
    grouped = [bytearray() for _ in range(88)]
    for i, (_, _, key, _) in enumerate(struct.iter_unpack("<ffii", sample)):
        if not 21 <= key <= 108:
            raise ValueError("Malformed event key")
        grouped[key - 21].extend(sample[16*i:16*i+16])
    return hashlib.sha256(b"".join(grouped)).hexdigest()


def edges(trees, folder, quick):
    rows, checks = [], {}
    rates = (96000,) if quick else (44100, 48000, 96000)
    partitions = (1, 5) if quick else range(6)
    raw, tape = folder / "signal.bin", folder / "tape.bin"
    for rate in rates:
        for kind in ("edges", "sse_edges"):
            for block in partitions:
                results = []
                for tree in trees.values():
                    output = subprocess.check_output([str(exe(tree, kind)), str(rate), str(block), str(raw), str(tape)])
                    count, stop = map(int, output.split())
                    if not 0 < stop < count or tape.stat().st_size != 16*count or raw.stat().st_size != 11008*8*4:
                        raise ValueError("Incomplete edge output")
                    sample = tape.read_bytes()
                    zero = 0
                    for prediction, force, _, it in struct.iter_unpack("<ffii", sample):
                        if not math.isfinite(prediction + force) or not 0 <= force <= 950 or not 0 <= it <= 7:
                            raise ValueError("Invalid edge trace")
                        zero += force == 0
                    signal = raw.read_bytes()
                    silent = signal[2*11008*4:]
                    if any(x != 0 for i in range(6) for x, in
                           struct.iter_unpack("<f", silent[i*11008*4:(i*11008+193)*4])):
                        raise ValueError("Bank output without strike")
                    full = hashlib.sha256(signal[:2*11008*4]).hexdigest()
                    value = dict(events=count, stop=stop, zero_force=zero, sha256=sha(raw),
                                 full_sha256=full, per_key_sha256=grouped_sha(sample))
                    for key, expected in [((rate, kind), value), ((rate, "full"), full)]:
                        if checks.setdefault(key, expected) != expected:
                            raise ValueError(f"Changed edge replay at {rate}, {kind}, {block}, {tree.name}")
                    results.append({**value, "tape_sha256": sha(tape)})
                if results[0] != results[1]:
                    raise ValueError(f"Changed edge event ordering at {rate}, {kind}, {block}")
                rows.append(dict(rate=rate, kind=kind, partition=block, **results[0]))
            print("edge", rate, kind, count, zero, flush=True)
    return rows



def proof(trees, folder):
    rows = []
    hashes = {}
    for case in cases():
        for kind in ("record", "sse_record", "full"):
            values = {}
            for label, tree in trees.items():
                sample, digest, trace = probe(exe(tree, kind), case, 2, folder)
                values[label] = digest, trace
            if values["base"] != values["candidate"]:
                raise ValueError(f"Changed force or signal at {case} {kind}")
            signal, trace = values["base"]
            condition = kind, case[0], case[2]
            fingerprint = signal, trace.get("per_key_sha256")
            if hashes.setdefault(condition, fingerprint) != fingerprint:
                raise ValueError(f"Block dependent signal at {condition}")
            rows.append(dict(case=case, kind=kind, sha256=signal, trace=trace))
        print("verified", case, flush=True)
    return rows


def main():
    from datetime import datetime, timezone

    def utc():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["prepare", "matrix", "proof", "full", "bank", "narrow", "slices", "edges"])
    ap.add_argument("base", type=Path)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("output", type=Path, nargs="?")
    ap.add_argument("--pairs", type=int, default=10)
    ap.add_argument("--trials", type=int, default=7)
    ap.add_argument("--seed", type=int, default=3101)
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    roots = {"base": args.base.resolve(), "candidate": args.candidate.resolve()}
    if roots["base"] == roots["candidate"]:
        ap.error("Use two separate archives")
    if args.mode == "prepare":
        for label, tree in roots.items():
            prepare(tree, baseline=label == "base")
        return
    if not args.output or args.pairs < 2 or args.pairs % 2 or not 2 <= args.trials <= 128:
        ap.error("Need output, an even positive pair count and 2 to 128 trials")
    report = dict(start_utc=utc(), mode=args.mode, source_sha256={k: sha(tree / "src/strings.cpp")
                                                              for k, tree in roots.items()})
    rng = random.Random(args.seed)
    tests = list(cases())
    if args.quick:
        tests = [(88, 64, 0), (88, 64, 1), (88, 64, 2)]
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        folder = Path(tmp)
        if args.mode == "edges":
            report["rows"] = edges(roots, folder, args.quick)
        elif args.mode == "proof":
            report["rows"] = proof(roots, folder)
        else:
            report.update(pairs=args.pairs, trials=args.trials, seed=args.seed)
            if args.mode == "slices":
                if args.trials != 32:
                    ap.error("slices requires --trials 32")
                report["rows"] = [slices(roots["base"], c, args.pairs, folder, rng) for c in tests]
            elif args.mode == "matrix":
                report["rows"] = [matrix(roots["base"], c, args.pairs, args.trials, folder, rng) for c in tests]
            else:
                kind = args.mode
                report["rows"] = [compare(roots, kind, c, args.pairs, args.trials, folder, rng) for c in tests]
    report.update(end_utc=utc())
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
