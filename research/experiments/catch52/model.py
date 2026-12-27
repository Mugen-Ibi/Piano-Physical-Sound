"""R52a. Interrupted loading of the back-rail felt on a same-key restrike."""

from pathlib import Path

from research.experiments.return50 import model as a
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
HEADER = """    int travel{};"""
ARRIVE = """        travel = int(std::lround(.036f / dt));"""
AVAIL = """    float fraction(int midi) const {
        if (midi < start)
            return 0.f;
        const int i = midi - start;
        if (!(returning & (Mask(1) << i)) || countdown[i] >= loading)
            return 0.f;
        const float u = 1.f - float(countdown[i]) / float(loading);
        return ease(u);
    }"""
OLD = """        if (midi >= start)
            returning &= ~(Mask(1) << (midi - start));"""
CATCH = """        if (midi >= start) {
            const auto keep = ~(Mask(1) << (midi - start));
            returning &= keep;
            caught &= keep;
        }"""
DELAYED = """    struct Partial {
        float factor{}, previous{};
        int left{};
    };
    std::array<Partial, 109 - start> partial{};
    Mask caught{};
    void restrike(int midi, float pulse) {
        if (midi < start)
            return;
        const int i = midi - start;
        const float factor = fraction(midi);
        if (factor > 0.f) {
            partial[i] = {factor, pulse, countdown[i]};
            caught |= Mask(1) << i;
        }
        returning &= ~(Mask(1) << i);
    }"""
STORE = """    void collect(Mask *events, int frames) {"""
TRANSFER = """        // A new release cannot mature while the previous loading is pending.
        for (auto bits = caught; bits; bits &= bits - 1) {
            const int i = std::countr_zero(bits);
            auto &left = partial[i].left;
            if (left < frames)
                events[left] |= Mask(1) << i;
            else
                left -= frames;
        }"""
RESOLVE = """        const int i = key - start;
        float fractionDone = 1.f;
        if (caught & (Mask(1) << i)) {
            pulse = partial[i].previous;
            fractionDone = partial[i].factor;
            caught &= ~(Mask(1) << i);
        }"""
KICK = "        bed.cancel(k);"
NOW = """        if (const float fraction = bed.fraction(k); fraction > 0.f)
            landKey(k, fraction);
        bed.cancel(k);"""


def edits(ms, delay, *, linear=False):
    recipe = AVAIL.replace("ease(u)", "u") if linear else AVAIL
    state = f"{HEADER}\n    int loading{{}};\n{recipe}"
    if delay:
        state += "\n" + DELAYED
    drive = a.PULSE[:-1] + " * fractionDone;"
    yield Edit(a.BED, HEADER, state)
    yield Edit(a.BED, ARRIVE, ARRIVE + f"\n        loading = int(std::lround(.00{ms}f / dt));")
    yield Edit(a.ACT, KICK, "        bed.restrike(k, releaseStrength[k - 21]);" if delay else NOW)
    if delay:
        yield Edit(a.BED, OLD, CATCH)
        yield Edit(a.BED, STORE, STORE + "\n" + TRANSFER)
        yield Edit(a.BED, "        returning = 0;", "        returning = caught = 0;")
        yield Edit(a.BED, "        " + a.PULSE, RESOLVE + "\n        " + drive)
    else:
        yield Edit(
            a.BED,
            "float settle(int key, float pulse)",
            "float settle(int key, float pulse, float fractionDone)",
        )
        yield Edit(a.BED, a.PULSE, drive)
        yield Edit(a.ACT, "void landKey(int k)", "void landKey(int k, float fractionDone = 1.f)")
        yield Edit(
            a.ACT,
            "bed.settle(k, releaseStrength[k - 21]);",
            "bed.settle(k, releaseStrength[k - 21], fractionDone);",
        )


SUITE = Suite(
    "R52a",
    a.BASE,
    (
        ("control", ()),
        ("finish1", tuple(edits(1, True))),
        ("finish3", tuple(edits(3, True))),
        ("finish6", tuple(edits(6, True))),
        ("catch3", tuple(edits(3, False))),
        ("catch6", tuple(edits(6, False))),
        ("linear3", tuple(edits(3, False, linear=True))),
    ),
    (Path(__file__), HERE / "plan.md", Path(a.__file__)),
)
