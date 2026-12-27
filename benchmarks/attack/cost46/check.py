"""Isolate the baseline, generate AVX2 variants, and compare without timers."""
from pathlib import Path
import io
import os
import subprocess
import tarfile
import textwrap

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / "artifacts/rd07/cost46"
REV = "343395634626770e59993156249754617a36f763"


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(old)
    return source.replace(old, new)


def direct(source):
    return change(source, "q = add(q, uniform ? predicted : mul(splat(contactWeight[j]), predicted));",
                  """if constexpr (uniform)
                    q = j == 0 ? predicted : add(q, predicted);
                else
                    q = add(q, mul(splat(contactWeight[j]), predicted));""")


def plain(source):
    source = change(source, "bool uniform = false>", "bool uniform = false, bool plain = false>")
    source = change(source, "if (tracking) {\n                    V v", "if (!plain && tracking) {\n                    V v")
    source = change(source, "enum class Blow { off, weighted, uniform }", "enum class Blow { off, weighted, uniform, plain }")
    source = change(source, "if (!uniform)\n                    render", """if (uniform && !tracking) {
                    if (extraLoss == 0)
                        render<S, Loss::none, Blow::plain>(l, r, frames, lift, bass, longBridge, field);
                    else
                        render<S, Loss::blowOnly, Blow::plain>(l, r, frames, lift, bass, longBridge, field);
                } else if (!uniform)
                    render""")
    return change(source, "step<S, true, phase, blow == Blow::uniform>",
                  "step<S, true, phase, blow == Blow::uniform || blow == Blow::plain, blow == Blow::plain>")


def cursor(source):
    source = change(source, """ContactSum projection;
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];""", """ContactSum projection;
        const Group *next = g.data();
        for (int i = 0; i < count; ++i) {
            const auto &z = *next++;""")
    return change(source, """for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V tx""", """Group *next = g.data();
        for (int i = 0; i < count; ++i) {
            Group &z = *next++;
            V tx""")


def split(source):
    start = source.index("                    V v = add(z.pulseV, impulse);")
    end = source.index("\n                }\n            }", start)
    body = textwrap.indent(textwrap.dedent(source[start:end]), "            ")
    helper = """    // Uniform contact only. Tracking depends on the old pulse and this group's
    // frozen coefficients, never on another group's newly updated state.
    __declspec(noinline) void updateTint(float push) {
        V force = splat(push);
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V impulse = mul(force, z.impulse);
""" + body + """
        }
    }
"""
    source = change(source, "    // Extra amplitude loss", helper + "    // Extra amplitude loss")
    source = change(source, "        V out = zero(), lateral = out, drive = out;", """        if constexpr (impact && uniform) {
            if (tracking)
                updateTint(push);
        }
        V out = zero(), lateral = out, drive = out;""")
    return change(source, "if (tracking) {\n                    V v", "if (!uniform && tracking) {\n                    V v")


def trace(source, index):
    source = '#include "trace.h"\n' + source
    statement = "compression = xh - sum(y) - bShape * bx;"
    return change(source, statement, statement + f"""
            trace46[{index}].append({{midi, contact, count, !uniform, tracking, push, compression, xh, vh}});""")


def meter(source):
    source = '#include "count.h"\n' + source
    source = change(source, "const float force = solveContact(input);", """ContactTrace trace;
        const float force = solveContact(input, trace);
        if (window >= 0) {
            auto& b = bins[epoch][window][S-1];
            b.iterations += trace.iterations;
            b.positive += force > 0;
        }""")
    source = change(source, """if (retreat == 0)
                retreat = reach<S>();""", """if (retreat == 0) {
                if (window >= 0) ++bins[epoch][window][S-1].recheck;
                retreat = reach<S>();
            }""")
    return change(source, "const float push = impact ?", """if (window >= 0) {
            auto& b = bins[epoch][window][S-1];
            ++b.samples;
            b.modes += count;
            if constexpr (impact) {
                ++b.impacts;
                b.predicted += count;
                b.tracked += tracking;
                b.weighted += !uniform;
                b.general += !lifted;
                b.open += open;
                b.blow += lifted && !open;
                if constexpr (lifted && !open) {
                    b.blowPredicted += count;
                    b.blowCapture += axial.groups;
                }
                b.oneGroup += count == 1;
                b.capture += axial.groups;
                b.ongoing += count - axial.groups;
            }
        }
        const float push = impact ?""")


def destination(*, required):
    import argparse
    import re
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=required)
    name = parser.parse_args().run
    if name is None:
        return OUT
    if not re.fullmatch("[a-z][a-z0-9_-]{0,36}", name):
        parser.error("Use a simple new trial name")
    return OUT / "studies" / name


def prepare(target="probe"):
    archive = subprocess.check_output(["git", "archive", REV, "engine"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(OUT, filter="data")
    original = (OUT / "engine/physics/strings.cpp").read_text(encoding="utf8")
    if target == "address":
        variants = dict(Cursor=cursor(original), Lean=cursor(plain(original)))
        inputs = "/DADDRESS_TEST Cursor.cpp Lean.cpp strings.obj"
    elif target == "trace":
        variants = dict(Witness=trace(original, 0), Verify=trace(split(original), 1))
        inputs = "/DTRACE_TEST Witness.cpp Verify.cpp strings.obj"
    elif target == "split":
        variants = dict(Split=split(original))
        inputs = "/DSPLIT_TEST Split.cpp Plain.obj strings.obj"
    else:
        variants = dict(Plain=plain(original), Direct=direct(original),
                        Both=direct(plain(original)), Meter=meter(original))
        inputs = "engine/physics/strings.cpp Both.cpp Meter.cpp Plain.cpp Direct.cpp"
    for name, contents in variants.items():
        (OUT / f"{name}.cpp").write_text(change(contents, "makeAVX(int rate)", f"make{name}(int rate)"),
                                         encoding="utf8")
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([vswhere, "-latest", "-products", "*", "-property",
                                  "installationPath"], text=True).strip()
    setup = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    command = f'''@echo off
set "TEMP=%CD%"
set "TMP=%CD%"
call "{setup}" || exit /b 1
cl /std:c++20 /O2 /cgthreads1 /DNDEBUG /MT /EHsc /fp:precise /arch:AVX2 /DATELIER_WIDE /utf-8 /permissive- /Iengine /I"{HERE}" {inputs} "{HERE / 'probe.cpp'}" /Fe{target}.exe || exit /b 1
'''
    script = f"build-{target}.cmd"
    (OUT / script).write_text(command, encoding="mbcs")
    subprocess.run(["cmd", "/d", "/c", script], cwd=OUT, check=True)
    result = subprocess.check_output([OUT / f"{target}.exe"], cwd=OUT, text=True)
    print(result)
    filename = "result.txt" if target == "probe" else target + ".txt"
    (OUT / filename).write_text(result, encoding="utf8")


if __name__ == "__main__":
    OUT = destination(required=True)
    OUT.mkdir(parents=True, exist_ok=False)
    prepare()
    prepare("address")
    prepare("split")
    prepare("trace")
