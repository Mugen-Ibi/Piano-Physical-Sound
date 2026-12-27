"""R44a. Control four launch inputs in a single isolated diagnostic instrument."""

import argparse
import ctypes as ct
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant
from research.framework.render import Batch

from ..response import probe

PLAN = ledger.ROOT / "docs/rd07/velocity-factors-plan.md"
FACTORS = ("V", "H", "C", "T")
LABELS = tuple(f"m{i:02d}" for i in range(16))
STATS = ("calls", "source", "mask", "target", "soft", "brightness", "velocity_m_s", "pressure", "K", "tint")
HOOK = """namespace piano::physics {
#ifdef ATELIER_WIDE
#if defined(_WIN32)
#define EXP44 __declspec(dllexport)
#else
#define EXP44 __attribute__((visibility("default")))
#endif
static thread_local int mask44{}, target44{};
static thread_local float info44[10]{};
extern "C" EXP44 void setup44(int mask, int command) {
    mask44 = mask;
    target44 = command;
    for (auto &value : info44)
        value = 0;
}
extern "C" EXP44 float read44(int index) { return index >= 0 && index < 10 ? info44[index] : -1.f; }
#undef EXP44
#endif"""


def edits():
    return [
        variant.Edit(probe.FILE, "namespace piano::physics {", HOOK),
        variant.Edit(
            probe.FILE,
            """        const float pressure = launchPressure(velocity);
        vh = launchSpeed(speeds, velocity, soft, pressure);""",
            """#ifdef ATELIER_WIDE
        auto path44 = [&](int mask) { return mask & mask44 ? float(target44) : velocity; };
        info44[0] += 1;
        info44[1] = velocity;
        info44[2] = float(mask44);
        info44[3] = float(target44);
        info44[4] = soft;
        info44[5] = brightness;
#else
        auto path44 = [&](int) { return velocity; };
#endif
        const float pressure = launchPressure(path44(4));
        vh = launchSpeed(speeds, path44(1), soft, pressure);
        const float hardnessSpeed = launchSpeed(speeds, path44(2), soft, pressure);""",
        ),
        variant.Edit(
            probe.FILE,
            "voicing(midi, velocity, brightness, soft, vh,",
            "voicing(midi, path44(8), brightness, soft, vh,",
        ),
        variant.Edit(
            probe.FILE,
            "        stiffnessN = felt.stiffness(velocity, vh, contactBrightness, pressure, soft, midi);",
            """        stiffnessN = felt.stiffness(path44(4), hardnessSpeed, contactBrightness, pressure, soft, midi);
#ifdef ATELIER_WIDE
        info44[6] = vh;
        info44[7] = pressure;
        info44[8] = stiffnessN;
        info44[9] = next;
#endif""",
        ),
    ]


def identity(path):
    record = variant.identity(path)
    if record["source"]["commit"] != probe.REF or record.pop("changes") != [asdict(e) for e in edits()]:
        raise ValueError("Different diagnostic library")
    return variant.verify(path), record


class Probe:
    def __init__(self, path):
        self.bank = Batch(path, backend="avx2")
        self.library = ct.CDLL(str(path.resolve(strict=True)))
        self.setup = self.library.setup44
        self.setup.argtypes, self.setup.restype = [ct.c_int, ct.c_int], None
        self.read = self.library.read44
        self.read.argtypes, self.read.restype = [ct.c_int], ct.c_float


class Arm:
    """One run per instance. Thread-local engine and C controls are reset before the first call."""

    def __init__(self, hook, source, target, mask):
        if any(not 1 <= k <= 127 or type(k) is not int for k in (source, target)) or mask not in range(16):
            raise ValueError("Invalid command")
        self.hook = hook
        self.expected = (1, source, mask, target, 0, 1)

    def instance(self):
        self.engine = self.hook.bank.instance()
        self.hook.setup(*self.expected[2:4])
        return self

    def reset(self):
        self.engine.reset()

    def process_into(self, out, events):
        self.engine.process_into(out, events)
        y = tuple(self.hook.read(i) for i in range(len(STATS)))
        if y[:6] != self.expected:
            raise ValueError(f"Unexpected diagnostic state {y[:6]}")
        self.observed = dict(zip(STATS[6:], y[6:], strict=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    variant.build(a.path, probe.REF, edits(), jobs=a.jobs)
    print(identity(a.path)[0])
