"""R42. A launch-speed override and observation hook for single-note experiments."""

import argparse
import ctypes as ct
from dataclasses import asdict, replace
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant
from research.framework.native import NOTE_ON
from research.framework.render import Batch

REF = "343395634626770e59993156249754617a36f763"
PLAN = ledger.ROOT / "docs/rd07/iso-response-plan.md"
FILE = "physics/strings.cpp"
STATS = ("calls", "source", "command", "speed_index", "velocity_m_s", "pressure", "K", "tint", "soft")
HOOK = """namespace piano::physics {
#ifdef ATELIER_WIDE
#if defined(_WIN32)
#define EXP42 __declspec(dllexport)
#else
#define EXP42 __attribute__((visibility("default")))
#endif
static thread_local int command42{}, speed42{};
static thread_local float info42[9]{};
extern "C" EXP42 void prepare42(int command, int speed) {
    command42 = command;
    speed42 = speed;
    for (auto &v : info42)
        v = 0;
}
extern "C" EXP42 float read42(int i) { return i >= 0 && i < 9 ? info42[i] : -1.f; }
#undef EXP42
#endif"""


def edits():
    return [
        variant.Edit(FILE, "namespace piano::physics {", HOOK),
        variant.Edit(
            FILE,
            """        const float pressure = launchPressure(velocity);
        vh = launchSpeed(speeds, velocity, soft, pressure);""",
            """#ifdef ATELIER_WIDE
        info42[0] += 1;
        info42[1] = velocity;
        const float lookup = speed42 ? float(speed42) : velocity;
        if (command42)
            velocity = float(command42);
        info42[2] = velocity;
        info42[3] = lookup;
#else
        const float lookup = velocity;
#endif
        const float pressure = launchPressure(velocity);
        vh = launchSpeed(speeds, lookup, soft, pressure);""",
        ),
        variant.Edit(
            FILE,
            "        // A receding bass string",
            """#ifdef ATELIER_WIDE
        info42[4] = vh;
        info42[5] = pressure;
        info42[6] = stiffnessN;
        info42[7] = next;
        info42[8] = soft;
#endif
        // A receding bass string""",
        ),
    ]


def identity(root):
    paths, ids = {}, {}
    for name in ("control", "probe"):
        path = root / name
        info = variant.identity(path)
        expected = [] if name == "control" else [asdict(e) for e in edits()]
        actual = info.pop("changes")
        if actual != expected or info["source"]["commit"] != REF:
            raise ValueError("Unexpected experiment source")
        ids[name] = info
        paths[name] = variant.verify(path)
    return paths, ids


class SetCommand:
    """Change an actual input event on the unmodified ABI. Keep its schedule."""

    def __init__(self, bank, incoming, target):
        self.bank, self.incoming, self.target = bank, incoming, target

    def instance(self):
        self.engine = self.bank.instance()
        return self

    def reset(self):
        self.engine.reset()

    def process_into(self, out, events):
        edits = []
        for event in events:
            if event.kind == NOTE_ON and event.value > 0:
                if event.value != self.incoming:
                    raise ValueError("Unexpected command")
                event = replace(event, value=self.target)
            edits.append(event)
        self.engine.process_into(out, edits)


class Probe:
    def __init__(self, path):
        self.bank = Batch(path, backend="avx2")
        library = ct.CDLL(str(Path(path).resolve(strict=True)))
        self.prepare = library.prepare42
        self.read = library.read42
        self.prepare.argtypes, self.prepare.restype = [ct.c_int, ct.c_int], None
        self.read.argtypes, self.read.restype = [ct.c_int], ct.c_float


class Instrument:
    def __init__(self, probe, incoming, command, speed):
        if any(not 1 <= int(i) <= 127 or int(i) != i for i in (incoming, command, speed)):
            raise ValueError("Invalid diagnostic index")
        self.probe = probe
        self.incoming, self.command, self.speed = incoming, command, speed

    def instance(self):
        self.engine = self.probe.bank.instance()
        self.probe.prepare(self.command, self.speed)
        return self

    def reset(self):
        self.engine.reset()

    def process_into(self, out, events):
        self.engine.process_into(out, events)
        values = {k: self.probe.read(j) for j, k in enumerate(STATS)}
        if (values["calls"], values["source"], values["command"], values["speed_index"], values["soft"]) != (
            1,
            self.incoming,
            self.command,
            self.speed,
            0,
        ):
            raise ValueError(f"Unexpected probe result {values}")
        self.observed = values


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("target", type=Path)
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    for label, changes in (("control", []), ("probe", edits())):
        variant.build(a.target / label, REF, changes, jobs=a.jobs)
    print(identity(a.target)[0])
