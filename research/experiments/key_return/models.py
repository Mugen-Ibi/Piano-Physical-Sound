from pathlib import Path
import sys
from hashlib import sha256

sys.path[:0] = [".", "research/tools"]
from research.framework import variant as v

here = Path(__file__).resolve().parent
from research.experiments.release import common

work = common.destination(sys.argv)
revision = "28792b5"


def edits(tag):
    if tag == "B":
        return []

    def edit(old, new):
        return v.Edit("physics/returns.h", old, new)

    result = [
        edit(
            "pulse * .84f * trebleReturn(key) * unit((pulse - pulseFloor) / .001f)",
            "(pulseFloor + .001f) * .84f * trebleReturn(key) * "
            + ("arrival[key - start]" if tag == "W" else "1.f"),
        )
    ]
    if tag == "F":
        return result
    assert tag == "W"
    return result + [
        edit(
            "    int travel{};",
            """    int travel{};
    std::uint64_t clock{};
    std::array<std::uint64_t, 109-start> down{};
    std::array<float, 109-start> depth{}, arrival{};
    void press(int midi) {
        if (midi < start) return;
        const int i = midi-start;
        float x = 0;
        if (returning & (Mask(1)<<i)) {
            const float u = float(clock-down[i])/travel;
            x = unit(depth[i]-u*u);
        }
        cancel(midi);
        depth[i] = x;
        down[i] = clock;
    }""",
        ),
        edit(
            "        countdown[index] = travel;",
            """        const float u = float(clock-down[index])/travel;
        const float x = unit(1.f-(1.f-depth[index])*std::exp(-u));
        depth[index] = x;
        down[index] = clock;
        arrival[index] = std::sqrt(x);
        countdown[index] = int(std::lround(travel*arrival[index]));""",
        ),
        edit(
            "void collect(Mask *events, int frames) {",
            "void collect(Mask *events, int frames) {\n        clock += frames;",
        ),
        edit("        returning = 0;", "        clock = 0;\n        returning = 0;"),
        v.Edit("physics/action.h", "bed.cancel(k);", "bed.press(k);"),
    ]


if __name__ == "__main__":
    freeze = {p.name: sha256(p.read_bytes()).hexdigest() for p in [here / "plan.md", here / "models.py"]}
    for f in (common.__file__, here / "study.py", here / "summary.py"):
        freeze[Path(f).name] = sha256(Path(f).read_bytes()).hexdigest()
    for tag in "BWF":
        print(tag, flush=True)
        if not (work / tag).exists():
            v.build(work / tag, revision, edits(tag), jobs=2)
        info = v.identity(work / tag)
        assert info["source"]["commit"].startswith(revision) and info["changes"] == [
            vars(e) for e in edits(tag)
        ]
        freeze[tag] = dict(source=info["source"], patch=info["patch_sha256"])
    common.record(work / "freeze.json", freeze)
