"""A10i. Isolated entry paths with untouched active blocks and independent receiver controls."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant
from research.framework.variant import Edit

from .. import models as prior

HERE = Path(__file__).resolve().parent
SOURCE = "343395634626770e59993156249754617a36f763"
PLAN = ledger.ROOT / "docs/architecture/entry-plan.md"
FAMILIES = (("base", "entry", "lab"), ("direct36", "entry36", "lab36"))
BANKS = ("base", "direct36", "off", "zero")
ORDINARY = (*BANKS, "entry", "entry36")
NAMES = (*ORDINARY, "lab", "lab36")
API, PUBLIC, PIANO = "api/atelier.cpp", "include/atelier/piano.h", prior.MODEL


def require(test, reason):
    if not test:
        raise ValueError(reason)


def zero():
    return Edit(
        prior.BANK,
        """        dsp::Vec4 energy = _mm_add_ps(_mm_mul_ps(x, x), _mm_mul_ps(v, v));
        return _mm_movemask_ps(_mm_cmpgt_ps(energy, _mm_set1_ps(1.e-24f))) == 0;""",
        """        // All coordinate bits must be zero, even when the host uses DAZ.
        const __m128i words = _mm_or_si128(_mm_castps_si128(x), _mm_castps_si128(v));
        return _mm_movemask_epi8(_mm_cmpeq_epi32(words, _mm_setzero_si128())) == 0xffff;""",
    )


def hooks():
    # Research DLLs only. No counters or hook calls inside active rendering.
    methods = """    void testPrelude(bool enabled) noexcept;
    bool testPrelude() const noexcept;
"""
    definitions = """void Piano::testPrelude(bool enabled) noexcept { m->allowPrelude = enabled; }
bool Piano::testPrelude() const noexcept { return !m->struck && m->allowPrelude; }
"""
    export = """ATELIER_API int32_t ATELIER_CALL atelier_test_prelude(atelier_engine *e, int32_t mode) {
    if (!e || mode < -1 || mode > 1)
        return -1;
    if (mode >= 0)
        e->model.testPrelude(mode != 0);
    return e->model.testPrelude() ? 1 : 0;
}
ATELIER_API void ATELIER_CALL atelier_test_stop(atelier_engine *e) {
    if (e)
        e->model.stopCourse(60);
}
"""
    return [
        Edit(PUBLIC, "    void reset();", methods + "    void reset();"),
        Edit(PIANO, "Piano::~Piano() = default;", definitions + "Piano::~Piano() = default;"),
        Edit(
            PIANO,
            "        replacement->params = m->params;",
            "        replacement->params = m->params;\n        replacement->allowPrelude = m->allowPrelude;",
        ),
        Edit(API, 'extern "C" {', 'extern "C" {\n' + export.rstrip()),
    ]


def edits(name):
    require(name in NAMES, "Unknown model")
    if name in BANKS:
        return [zero()] if name == "zero" else prior.edits(name)
    fixed, switch = name.endswith("36"), name.startswith("lab")
    old = prior.edits("direct36" if fixed else "base")
    block = (HERE / "prelude.inc").read_text(encoding="utf8")
    extra = "            receivers.phase = (receivers.phase + n) % quantum;\n" if fixed else ""
    block = block.replace("            // ADVANCE_RECEIVER_TIME\n", extra)
    condition = "!m->struck" + (" && m->allowPrelude" if switch else "")
    field = "    acoustics::Field field;"
    flag = "\n    bool struck{};" + ("\n    bool allowPrelude{true};" if switch else "")
    render = "    _mm_setcsr(csr | 0x8040u); // flush denormals locally"
    gate = f"""
    if ({condition}) {{
        m->beforeFirst(out, frames);
        _mm_setcsr(csr);
        return;
    }}"""
    return (
        old
        + [
            Edit(PIANO, field, field + flag),
            Edit(PIANO, "        pedals = {};", "        pedals = {};\n        struck = false;"),
            Edit(
                PIANO,
                "    m->action.strike(k, speed);",
                "    m->struck = true;\n    m->action.strike(k, speed);",
            ),
            Edit(PIANO, "    void block(float *out, int n) {", block + "\n    void block(float *out, int n) {"),
            Edit(PIANO, render, render + gate),
        ]
        + (hooks() if switch else [])
    )


def identity(name):
    return {
        "experiment": "A10i",
        "name": name,
        "code": ledger.digest(__file__),
        "plan": ledger.digest(PLAN),
        "prelude": ledger.digest(HERE / "prelude.inc"),
        "parent": ledger.digest(prior.__file__),
        "direct": prior.DIRECT,
    }


def active(source):
    part = source.split("    void block(float *out, int n) {")
    require(len(part) == 2, "Active block changed")
    return part[1].split("\n};\n", 1)[0]


def verify(folder, name):
    root = folder / name
    build = variant.identity(root)
    require(
        build["source"]["commit"] == SOURCE
        and build["changes"] == [asdict(e) for e in edits(name)]
        and json.loads((root / "design.json").read_bytes()) == identity(name),
        "Different instrument",
    )
    parent = variant.git("show", f"{SOURCE}:engine/{PIANO}").decode()
    src = (root / "source/engine" / PIANO).read_text(encoding="utf8")
    require(
        active(parent) == active(src)
        and ("atelier_test_prelude" in (root / "source/engine" / API).read_text(encoding="utf8"))
        == name.startswith("lab"),
        "Changed active path or test hook outside experiment",
    )
    return variant.verify(root)


def instruments(root):
    binaries = {n: verify(root / "engines", n) for n in NAMES}
    return binaries, {n: ledger.digest(p) for n, p in binaries.items()}


def make(folder, name, jobs):
    entry = identity(name)
    variant.build(folder / name, SOURCE, edits(name), jobs=jobs)
    require(identity(name) == entry, "Inputs changed")
    ledger.write_new(folder / name / "design.json", entry)
    return verify(folder, name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if not a.verify:
        a.root.mkdir(parents=True)
        with ThreadPoolExecutor(a.parallel) as pool:
            for path in pool.map(lambda n: make(a.root / "engines", n, a.jobs), NAMES):
                print(path, flush=True)
    print(instruments(a.root)[1])
