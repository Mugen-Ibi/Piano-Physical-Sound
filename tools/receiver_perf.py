"""R24. Run from an isolated directory containing extracted comparison trees."""
import argparse
import json
from pathlib import Path
import random
import statistics as st
import subprocess
import tempfile

import fastaction
import performance as perf


# Insert in a copy of piano.cpp, at the end of the receiver stage only.
# All fields are float32 except for the frame count (int32).
TRACE = """
        receiverTrace(&n, sizeof(n));
        const auto &traceBridge = strings->bridge;
        for (const auto &row : traceBridge.local)
            receiverTrace(row.data(), n * sizeof(float));
        for (const float *row : {traceBridge.common.data(), traceBridge.contrast.data(),
                                 traceBridge.contact.data(), static_cast<const float *>(sym),
                                 static_cast<const float *>(symBass)})
            receiverTrace(row, n * sizeof(float));
        for (const auto &stop : receiver)
            receiverTrace(&stop.remaining, sizeof(float));
        for (const auto &course : sympathetic)
            for (const auto &p : course) {
                receiverTrace(&p.x, sizeof(p.x));
                receiverTrace(&p.v, sizeof(p.v));
            }
"""


def prepare(tree):
    """Attach a separate executable in an isolated archive, leaving the measured model intact."""
    if (tree / "tools/receiver_perf.py").resolve() == Path(__file__).resolve():
        raise ValueError("Pass an isolated comparison tree")
    model = (tree / "src/piano.cpp").read_text(encoding="utf8")
    marker = "        for (int i = 0; i < n; ++i) {\n            rng ="
    if model.count(marker) != 1:
        raise ValueError("Check the trace insertion point")
    model = model.replace(marker, TRACE + marker)
    model = model.replace("namespace piano {", "void receiverTrace(const void *, size_t);\nnamespace piano {", 1)
    (tree / "src/trace_model.cpp").write_text(model, encoding="utf8", newline="\n")
    cmake = tree / "CMakeLists.txt"
    content = cmake.read_text(encoding="utf8")
    if "add_executable(receiver_perf " not in content:
        # This probe targets an isolated, pre-A04 version of the receiver.
        test = Path(__file__).resolve().parents[1] / "benchmarks/receiver_perf.cpp"
        content += f'\nadd_executable(receiver_perf EXCLUDE_FROM_ALL "{test.as_posix()}" src/trace_model.cpp)\n'
        content += "target_link_libraries(receiver_perf PRIVATE model)\n"
        cmake.write_text(content, encoding="utf8", newline="\n")


def traces(pair, raw):
    result = []
    state = raw.with_suffix(".trace")
    for rate in fastaction.RATES:
        across = set()
        for block in (0, 7, 8, 31, 64, 192):
            reference = None
            for exe in pair.values():
                info = subprocess.check_output([str(exe), str(rate), str(block), str(raw), str(state)])
                frames, size = map(int, info.split())
                audio, data = raw.read_bytes(), state.read_bytes()
                if len(audio) != frames * 8 or len(data) != size or size <= frames * 93 * 4:
                    raise ValueError("Incomplete trace")
                if reference is None:
                    reference = (audio, data)
                elif reference != (audio, data):
                    kind = "audio" if reference[0] != audio else "trace"
                    raise ValueError(f"{kind} mismatch at {rate} Hz, block {block}")
            across.add(perf.digest(raw))
            result.append(dict(rate=rate, block=block, frames=frames, trace_bytes=size,
                               sha256=perf.digest(raw), trace_sha256=perf.digest(state)))
            print(rate, block, frames, size, flush=True)
        if len(across) != 1:
            raise ValueError(f"Output depends on partition at {rate} Hz")
    return result


def cases(mode):
    if mode == "pilot":
        for sound, keys, frames in (("wet", 8, 64), ("moving", 8, 64), ("wet", 32, 64),
                                    ("chord", 0, 64), ("chord", 8, 64), ("chord", 88, 64),
                                    ("wet", 8, 32), ("wet", 8, 11)):
            yield sound, 48000, frames, keys, 49152 // frames
    elif mode == "bank":
        for sound, rate, keys in (("chord", 48000, 0), ("chord", 48000, 8), ("moving", 48000, 8),
                                  ("wet", 48000, 8), ("wet", 48000, 32), ("chord", 48000, 88),
                                  ("wet", 96000, 8), ("chord", 96000, 88)):
            yield sound, rate, 64, keys, 1024
    elif mode == "steady":
        for case in perf.scenarios():
            if case[0] in ("init", "wet", "chord", "moving"):
                yield case
        for rate, frames, keys in ((44100, 64, 8), (48000, 64, 32), (48000, 64, 88),
                                   (48000, 32, 8), (48000, 192, 8), (96000, 64, 8),
                                   (96000, 64, 32), (96000, 32, 8), (96000, 192, 8)):
            yield "wet", rate, frames, keys, 98304 // frames
    elif mode == "short":
        for rate in (48000, 96000):
            for frames in (1, 7, 8, 11, 16, 31):
                yield "wet", rate, frames, 8, 49152 // frames
    elif mode == "repeat":
        for sound, keys in (("wet", 8), ("moving", 8), ("wet", 32), ("chord", 88)):
            yield sound, 48000, 64, keys, 1536


def bank(exe, case, raw):
    p = subprocess.run([str(exe), *map(str, case), str(raw)], capture_output=True, check=True)
    clock, strings, support, receiver, calls = map(int, p.stderr.split())
    used = [int(x.split()[1]) for x in p.stdout.splitlines()[1:]]
    skip = (3 * case[1] + 639) // 640
    total = sum(used[skip:])
    return [round(v / (case[4] - skip), 2) for v in (clock, strings, support, receiver, total)] + [
        round(100 * receiver / total, 2), calls]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "check", "pilot", "bank", "steady", "short", "repeat"])
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--seed", type=int, default=2402)
    args = parser.parse_args()
    roots = {"base": args.base, "candidate": args.candidate}

    def binaries(name):
        return {k: root / "obj/Release" / (name + ".exe") for k, root in roots.items()}

    if args.mode == "prepare":
        for tree in roots.values():
            prepare(tree)
        return
    if not args.output or args.repeats < 2:
        parser.error("Provide an output file and at least two repeats")
    pair = binaries("perf")
    rng = random.Random(args.seed)
    rows = []
    data = dict(mode=args.mode, seed=args.seed, repeats=args.repeats,
                exe_sha256={k: perf.digest(p) for k, p in pair.items()}, rows=rows)
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as folder:
        raw = Path(folder) / "signal.bin"
        if args.mode == "check":
            data = dict(trace=traces(binaries("receiver_perf"), raw),
                        action=fastaction.check(binaries("fastaction"), raw, fastaction.RATES),
                        r12=perf.equivalence(pair, raw))
        for case in cases(args.mode):
            if args.mode == "bank":
                data["columns"] = "paired_clock strings support bank total bank_pct quantum_calls".split()
                order = list(pair)
                hashes = set()
                runs = {k: [] for k in order}
                for j in range(args.repeats):
                    if not j % 2:
                        order = list(pair)
                        rng.shuffle(order)
                    else:
                        order.reverse()
                    for k in order:
                        runs[k].append(bank(pair[k], case, raw))
                        hashes.add(perf.digest(raw))
                if len(hashes) != 1:
                    raise ValueError(f"Signal changed for {case}")
                medians = {k: [round(st.median(v), 2) for v in zip(*r)] for k, r in runs.items()}
                delta = [100 * (b[3] / a[3] - 1) for a, b in zip(runs["base"], runs["candidate"])]
                row = dict(case=case, runs=runs, medians=medians, sha256=hashes.pop(),
                           bank_delta_pct=[round(perf.percentile(delta, q), 2) for q in (.25, .5, .75)])
                print(case, row["bank_delta_pct"], flush=True)
            else:
                row = perf.summarize(case, pair, args.repeats, rng, raw)
                print(case, row["mean_cycles_delta_pct"], row["p99_cycles_delta_pct"], flush=True)
            rows.append(row)
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
