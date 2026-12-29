"""R30. Rebuild isolated copies of the active string bank and compare synthetic inputs."""
import argparse
from array import array
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import subprocess
import tempfile

import fastaction
import performance as perf
import receiver_perf

BASE = "d2d21c054dc70cdc4f5ff7d01733733639eeea50"
RATES = (44100, 48000, 96000)
KEYS = (8, 32, 64, 88)
BLOCKS = (32, 64, 192)
PARTITIONS = (0, 1, 7, 8, 31, 64)
PROBE = r"""
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <Windows.h>
#include "strings.cpp"

using namespace piano::physics;

int main(int argc, char **argv) {
    if (argc != 6)
        return 2;
#ifdef ATELIER_WIDE
    if (!IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
        return 77;
#endif
    int rate = std::atoi(argv[1]), cap = std::atoi(argv[2]), flush = std::atoi(argv[3]);
    if (rate < 44100 || rate > 96000 || cap < 0 || cap > 64)
        return 2;
    auto bank = std::make_unique<Bank>(rate);
    FILE *states{}, *samples{};
    if (fopen_s(&states, argv[4], "wb") || fopen_s(&samples, argv[5], "wb"))
        return 3;
    unsigned saved = _mm_getcsr();
    _mm_setcsr(flush ? saved | 0x8040u : saved & ~0x8040u);
    using Row = std::array<float, 96>;
    std::vector<Row> audio(rate);
    int frame = 0, block = 0, snapshots = 0;
    auto write = [&](const auto &v) {
        if (std::fwrite(&v, sizeof(v), 1, states) != 1)
            std::abort();
    };
    auto snapshot = [&] {
        ++snapshots;
        write(frame);
        for (int k = 0; k < 88; ++k) {
            const auto &key = bank->keys[k];
            const auto &stop = bank->dampers[k];
            write(stop.held); write(stop.latched); write(stop.alwaysOpen);
            write(key.life); write(key.contact); write(key.quiet); write(key.motion);
            write(key.liftFromKey); write(key.pedalLoss); write(key.slideLoss); write(key.extraLoss);
            write(key.pendingAxial); write(key.xh); write(key.vh); write(key.compression); write(key.retreat);
            write(key.ax); write(key.av); write(key.bx); write(key.bv); write(key.across); write(key.bridgeDrive);
            write(key.tracking); write(key.targetTransmission);
            write(key.axial.q); write(key.axial.speed); write(key.axial.z1); write(key.axial.z2);
            write(key.axial.x); write(key.axial.v);
            for (int g = 0; g < key.count; ++g) {
                const auto &z = key.g[g];
                write(z.x); write(z.v); write(z.hx); write(z.hv);
                write(z.tint); write(z.residual); write(z.pulseX); write(z.pulseV);
                write(z.pickup); write(z.hPickup); write(z.side);
            }
        }
        write(bank->delay);
    };
    auto play = [&](int n, float height) {
        while (n > 0) {
            const int m = std::min(n, cap ? cap : 1 + 37 * block++ % 64);
            float lift[64]{}, l[64]{}, r[64]{}, bass[64]{}, treble[64]{};
            for (int j = 0; j < m; ++j)
                lift[j] = height == -1 ? ((frame + j) % 127) * (1.f / 126.f) : height;
            bank->block(l, r, m, lift, bass, treble);
            const auto &field = bank->bridge;
            for (int j = 0; j < m; ++j) {
                Row &out = audio.at(frame++);
                out = {l[j], r[j], bass[j], treble[j], field.common[j], field.contrast[j],
                       field.contact[j], field.upper[j]};
                for (int k = 0; k < 88; ++k)
                    out[k + 8] = field.local[k][j];
                for (float x : out)
                    if (!std::isfinite(x))
                        std::abort();
            }
            n -= m;
        }
        snapshot();
    };
    for (int k = 0; k < 88; ++k)
        bank->strike(k, 1.f + 17 * k % 127, k % 3 * .5f, .5f + k % 5 * .25f);
    play(rate / 32, 0);
    for (int k = 0; k < 88; ++k) {
        auto &stop = bank->dampers[k];
        stop.held = k % 3 == 0;
        stop.latched = k % 3 == 1;
    }
    play(rate / 24, 1);
    play(131, 1.0001f);
    play(rate / 25, -1);
    play(rate / 18, 1);
    for (int k = 0; k < 88; ++k) {
        if (k % 7 == 0)
            bank->stopCourse(k);
        bank->strike(k, 31.5f + k, .62f, 1.12f);
    }
    play(19, 1);
    for (int k = 0; k < 88; ++k)
        bank->dampers[k].held = bank->dampers[k].latched = false;
    play(rate / 19, .55f);
    play(rate / 12, 0);
    // Boundary fixtures only. End notes inside the first lane group and
    // on either side of a vector boundary, including a silent release.
    bank->reset();
    for (int k = 0; k < 88; ++k)
        bank->strike(k, 100, .62f, 1.25f);
    play(rate / 30, 1);
    for (int k = 0; k < 88; ++k)
        bank->keys[k].life = k % 64 + 1;
    play(67, 1);
    for (int k = 0; k < 88; ++k) {
        bank->strike(k, 45, .1f, .8f);
        auto &key = bank->keys[k];
        key.contact = 0;
        key.quiet = .12f - (k % 16 + .5f) * key.dt;
    }
    play(69, 1);
    for (const auto &key : bank->keys)
        if (key.life)
            return 4;
    bank->reset();
    bank->strike(67, 42, 0, 1);
    play(23, 0);
    _mm_setcsr(saved);
    if (std::fwrite(audio.data(), sizeof(Row), frame, samples) != size_t(frame))
        return 5;
    if (std::fclose(states) || std::fclose(samples))
        return 6;
    std::printf("%d %d %zu %zu\n", frame, snapshots, sizeof(Key), sizeof(Bank));
}
"""

HEADROOM = r"""
#include "piano.h"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

namespace {
std::vector<float> before;
size_t cursor{};
}
void beforeLimit(float value) {
    before.at(cursor++) = value;
}
int main(int argc, char **argv) {
    if (argc != 6)
        return 2;
    int rate = std::atoi(argv[1]), keys = std::atoi(argv[2]), power = std::atoi(argv[3]);
    int gain = std::atoi(argv[4]);
    const int frames = rate / 2;
    piano::Piano p(rate);
    piano::Params params;
    params.gain = float(gain);
    p.setParams(params);
    p.reset();
    before.resize(frames * 2);
    std::vector<float> after(frames * 2);
    p.control(64, 127);
    for (int i = 0; i < keys; ++i)
        p.noteOn(21 + 37 * i % 88, power);
    p.render(after.data(), frames);
    if (cursor != after.size())
        return 3;
    for (size_t i = 0; i < after.size(); ++i)
        if (!std::isfinite(before[i]) || !std::isfinite(after[i]) || std::abs(after[i]) > .991f)
            return 4;
    FILE *out{};
    if (fopen_s(&out, argv[5], "wb"))
        return 5;
    for (const auto *v : {&before, &after})
        if (std::fwrite(v->data(), sizeof(float), v->size(), out) != v->size())
            return 6;
    return std::fclose(out) ? 7 : 0;
}
"""

TARGETS = """
add_executable(bank_wide EXCLUDE_FROM_ALL tests/widebank.cpp)
target_compile_options(bank_wide PRIVATE /arch:AVX2 /fp:precise)
target_compile_definitions(bank_wide PRIVATE ATELIER_WIDE)
add_executable(bank_narrow EXCLUDE_FROM_ALL tests/widebank.cpp)
add_executable(bank_headroom EXCLUDE_FROM_ALL tests/bank_headroom.cpp src/limit_model.cpp)
target_link_libraries(bank_headroom PRIVATE model)
add_executable(bank_perf EXCLUDE_FROM_ALL tests/bank_perf.cpp)
target_link_libraries(bank_perf PRIVATE model)
"""


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected baseline at {old}")
    return source.replace(old, new)


def prepare(tree):
    if tree.resolve() in (Path(__file__).resolve().parents[2], Path.cwd().resolve()):
        raise ValueError("Use an isolated archive distinct from the driver")
    receiver_perf.prepare(tree)
    model = (tree / "src/piano.cpp").read_text(encoding="utf8")
    model = replace(model, "namespace piano {", "void beforeLimit(float);\nnamespace piano {")
    model = replace(model, "float limit(float a) {", "float limit(float a) {\n    beforeLimit(a);")
    probe = (tree / "tests/performance.cpp").read_text(encoding="utf8")
    probe = replace(probe, 'wet = mode == "wet"', 'released = mode == "released", wet = released || mode == "wet"')
    probe = replace(probe, "                p->render(dst, n);", """                if (released) {
                    if (pos == rate / 8)
                        for (int i = 0; i < voices; ++i)
                            p->noteOff(note(i));
                    if (pos < rate / 8)
                        n = std::min(n, rate / 8 - pos);
                }
                p->render(dst, n);""")
    for name, text in (("tests/widebank.cpp", PROBE), ("tests/bank_headroom.cpp", HEADROOM),
                       ("src/limit_model.cpp", model), ("tests/bank_perf.cpp", probe)):
        (tree / name).write_text(text, encoding="utf8", newline="\n")
    cmake = tree / "CMakeLists.txt"
    src = cmake.read_text(encoding="utf8")
    if "add_executable(bank_wide " not in src:
        cmake.write_text(src + TARGETS, encoding="utf8", newline="\n")


def verify_state(binaries, folder):
    """Byte comparison, including across render partitions, separately by SIMD width and FTZ/DAZ."""
    states = folder / "keys.bin"
    samples = folder / "bridge.bin"
    rows = []
    for kind in ("bank_wide", "bank_narrow"):
        for rate in fastaction.RATES:
            for flush in (1, 0):
                ref = None
                sizes = {}
                for block in PARTITIONS:
                    for name, exe in binaries(kind).items():
                        args = [str(exe), str(rate), str(block), str(flush), str(states), str(samples)]
                        n, count, key_size, bank_size = map(int, subprocess.check_output(args).split())
                        if sizes.setdefault(name, (key_size, bank_size)) != (key_size, bank_size):
                            raise ValueError("Inconsistent memory report")
                        data = states.read_bytes(), samples.read_bytes()
                        if len(data[1]) != n * 96 * 4 or not data[0] or count != 12:
                            raise ValueError("Incomplete active-bank trace")
                        if ref is None:
                            ref = data
                        elif data != ref:
                            field = 0 if data[0] != ref[0] else 1
                            index = next((i for i, (x, y) in enumerate(zip(data[field], ref[field])) if x != y),
                                         min(len(data[field]), len(ref[field])))
                            raise ValueError(f"{kind} {rate} {block} {flush} {name}, field {field}, byte {index}")
                rows.append(dict(kind=kind, rate=rate, ftz_daz=bool(flush), partitions=PARTITIONS, frames=n,
                                 snapshots=count, sizeof_key_bank_bytes=sizes,
                                 state_bytes=len(data[0]), output_bytes=len(data[1]),
                                 state_sha256=perf.digest(states), output_sha256=perf.digest(samples)))
                print(kind, rate, flush, n, flush=True)
    return rows


def db(ratio):
    return round(20 * math.log10(ratio), 6)


def limit_stats(data):
    values = array("f")
    values.frombytes(data)
    n = len(values) // 2
    if not n or len(values) != 2 * n or not all(map(math.isfinite, values)):
        raise ValueError("Invalid before/after sample data")
    before, after = values[:n], values[n:]
    peak = max(map(abs, before))
    out_peak = max(map(abs, after))
    if not peak or not out_peak or out_peak > .991:
        raise ValueError("Invalid limiter peak")
    knee = array("f", [.68])[0]
    return dict(samples=n, knee_or_above=sum(abs(x) >= knee for x in before),
                changed_samples=sum(x != y for x, y in zip(before, after)),
                peak_in_dbfs=db(peak), peak_out_dbfs=db(out_peak), peak_change_db=db(out_peak / peak),
                rms_change_db=db(math.sqrt(math.fsum(x * x for x in after) /
                                           math.fsum(x * x for x in before))))


def headroom(pair, raw):
    results = []
    for rate in RATES:
        for keys in KEYS:
            for velocity, gain in ((82, 1), (127, 1), (127, 2)):
                ref = None
                for exe in pair.values():
                    subprocess.run([str(exe), str(rate), str(keys), str(velocity), str(gain), str(raw)], check=True)
                    data = raw.read_bytes()
                    if len(data) != 16 * (rate // 2):
                        raise ValueError("Incomplete limiter trace")
                    if ref is None:
                        ref = data
                    elif ref != data:
                        raise ValueError(f"Limiter signal changed at {rate} Hz, {keys} keys")
                results.append(dict(rate=rate, keys=keys, velocity=velocity, gain=gain,
                                    sha256=perf.digest(raw), **limit_stats(data)))
        print("headroom", rate, flush=True)
    return results


def channel_hashes(data, block, frames, rate):
    """The string-only probe writes four consecutive spans per block, not interleaved stereo."""
    if len(data) != 16 * frames or frames % block or frames <= rate:
        raise ValueError("Truncated bank signal")
    raw = memoryview(data)
    width = block * 4
    channels = [hashlib.sha256() for _ in range(4)]
    for pos in range(0, len(data), width * 4):
        for k, digest in enumerate(channels):
            off = pos + width * k
            digest.update(raw[off:off + width])
    blocks = (rate // 4 + block - 1) // block
    if any(raw[-blocks * width * 4:].cast("f")):
        raise ValueError("Signal persisted beyond the bank lifetime and all-pass tail")
    return [h.hexdigest() for h in channels]


def long_checks(binaries, raw):
    results = []
    for rate in RATES:
        for mode in ("avx", "sse", "released"):
            direct = mode != "released"
            size = math.lcm(31, 64)
            frames = math.ceil(26 * rate / size) * size if direct else 59520
            partitions = (31, 64) if direct else (31, 64, 192)
            ref = None
            for block in partitions:
                for exe in binaries("perf" if direct else "bank_perf").values():
                    case = (mode, rate, block, 8 if direct else 88, frames // block)
                    profile, digest = perf.profile(exe, case, raw)
                    if profile["new_calls"]:
                        raise ValueError("Allocation in callback")
                    hashes = channel_hashes(raw.read_bytes(), block, frames, rate) if direct else [digest]
                    if ref is None:
                        ref = hashes
                    elif ref != hashes:
                        raise ValueError(f"build or partition mismatch: {case}")
            results.append(dict(mode=mode, rate=rate, frames=frames, keys=8 if direct else 88,
                                partitions=partitions, sha256=ref))
            print(mode, rate, frames, flush=True)
    return results


def scenarios(kind):
    if kind == "steady":
        for rate in RATES:
            for keys in KEYS:
                for block in BLOCKS:
                    yield "wet", rate, block, keys, 73728 // block
            for keys in KEYS:
                yield "released", rate, 64, keys, 1152
            yield "moving", rate, 64, 8, 1536
            yield "chord", rate, 64, 88, 1152
            for keys in (8, 88):
                yield "avx", rate, 64, keys, 1152
    elif kind == "small":
        for rate in (48000, 96000):
            for keys in (8, 88):
                for block in (1, 7, 8, 31):
                    yield "wet", rate, block, keys, 49152 // block
    elif kind == "followup":
        # Exploratory repeat after seeing the 96 kHz p99 and worst elapsed time.
        yield "wet", 96000, 32, 8, 2304
        yield "moving", 96000, 64, 8, 1536
        yield "wet", 96000, 32, 88, 2304
        yield "wet", 96000, 1, 88, 49152
    elif kind == "repeat":
        for mode, rate, block, keys in (("wet", 48000, 64, 8), ("moving", 48000, 64, 8),
                                        ("wet", 48000, 64, 88), ("wet", 96000, 32, 88),
                                        ("wet", 96000, 64, 88), ("wet", 96000, 192, 88),
                                        ("released", 96000, 64, 88)):
            yield mode, rate, block, keys, 98304 // block
    elif kind == "sse":
        for rate in RATES:
            for keys in (8, 88):
                yield "sse", rate, 64, keys, 1152
    elif kind == "init":
        for rate in RATES:
            yield "init", rate, 1, 0, 32
    elif kind == "pilot":
        for mode, rate, frames, keys in (("avx", 48000, 64, 88), ("wet", 96000, 64, 88),
                                          ("wet", 48000, 64, 8), ("moving", 48000, 64, 8),
                                          ("wet", 96000, 32, 32), ("wet", 48000, 7, 8)):
            yield mode, rate, frames, keys, 49152 // frames
    elif kind == "mini":
        for mode, rate, keys in (("avx", 48000, 88), ("wet", 96000, 88), ("moving", 48000, 8)):
            yield mode, rate, 64, keys, 768
    else:
        raise ValueError(kind)


def actions():
    for rate in RATES:
        for keys in KEYS:
            for block in (BLOCKS if rate == 96000 else (64,)):
                yield rate, block, keys


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["prepare", "state", "headroom", "long", "steady", "small", "repeat", "sse",
                                     "init", "action", "pilot", "mini", "followup"])
    ap.add_argument("base", type=Path)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("output", type=Path, nargs="?")
    ap.add_argument("--repeats", type=int, default=12)
    ap.add_argument("--trials", type=int, default=13)
    ap.add_argument("--seed", type=int, default=3001)
    args = ap.parse_args()
    roots = {"base": args.base.resolve(), "candidate": args.candidate.resolve()}
    if roots["base"] == roots["candidate"]:
        ap.error("Use distinct trees")
    if args.mode == "prepare":
        for tree in roots.values():
            prepare(tree)
        return
    if not args.output or args.repeats < 2 or args.repeats % 2 or not 2 <= args.trials <= 128:
        ap.error("Use an output, an even positive repeat count, and 2 to 128 trials")

    def binaries(name):
        return {k: tree / "obj/Release" / (name + ".exe") for k, tree in roots.items()}

    def hashes(name):
        return {k: perf.digest(exe) for k, exe in binaries(name).items()}

    def utc():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    rows = []
    data = dict(mode=args.mode, baseline=BASE, start_utc=utc(),
                model_sha256={k: perf.digest(tree / "src/strings.cpp") for k, tree in roots.items()})
    rng = random.Random(args.seed)
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as tmp:
        folder = Path(tmp)
        raw = folder / "signal.bin"
        if args.mode == "state":
            data.update(rows=verify_state(binaries, folder), exe_sha256={k: hashes(k) for k in
                        ("bank_wide", "bank_narrow")})
        elif args.mode == "long":
            data.update(rows=long_checks(binaries, raw), exe_sha256={k: hashes(k) for k in ("perf", "bank_perf")})
        elif args.mode == "headroom":
            data.update(rows=headroom(binaries("bank_headroom"), raw), exe_sha256=hashes("bank_headroom"))
        else:
            data.update(seed=args.seed, repeats=args.repeats, rows=rows)
            if args.mode == "action":
                data.update(trials=args.trials, exe_sha256=hashes("fastaction"))
                for case in actions():
                    rows.append(fastaction.compare(binaries("fastaction"), raw, case, args.repeats, args.trials, rng))
            else:
                data.update(exe_sha256={})
                for case in scenarios(args.mode):
                    name = "bank_perf" if case[0] == "released" else "perf"
                    data["exe_sha256"][name] = hashes(name)
                    row = perf.summarize(case, binaries(name), args.repeats, rng, raw)
                    rows.append(row)
                    print(case, row["mean_cycles_delta_pct"], row["p99_cycles_delta_pct"], flush=True)
    data.update(end_utc=utc())
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
