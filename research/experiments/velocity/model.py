from pathlib import Path
import sys

sys.path[:0] = [".", "research/tools"]
from research.framework import variant as v
from research.experiments.release import common

work = common.destination(sys.argv)
here = Path(__file__).resolve().parent
revision = "28792b5ffb145f3fac45e0058b59114240f156fc"
modes = "BSKCTDAGL"


def edits():
    def key(a, b):
        return v.Edit("physics/strings.cpp", a, b)

    def field(a, b):
        return v.Edit("acoustics/field.h", a, b)

    def piano(a, b):
        return v.Edit("piano.cpp", a, b)

    return [
        key(
            "namespace piano::physics {",
            """namespace piano { extern thread_local int dyn37; extern thread_local double stats37[4]; }
namespace piano::physics {""",
        ),
        field(
            "namespace piano::acoustics {",
            """namespace piano { extern thread_local int dyn37; }
namespace piano::acoustics {""",
        ),
        piano(
            "namespace piano {",
            """namespace piano {
thread_local int dyn37=0;
thread_local double stats37[4]{};
extern "C" __declspec(dllexport) void dyn37_start(int mode) {
    dyn37=mode;
    for(double &s: stats37)s=0;
}
extern "C" __declspec(dllexport) double dyn37_read(int i) { return stats37[i]; }""",
        ),
        key("float pendingAxial{};", "float ratio37{}, pendingAxial{};"),
        key(
            "vh = launchSpeed(speeds, velocity, soft, pressure);",
            """vh = launchSpeed(speeds, velocity, soft, pressure);
        if (dyn37==1) vh=speeds[64]*(velocity/64.f);
        ratio37=vh/speeds[64];
        stats37[0]=vh;""",
        ),
        key("const auto [contactBrightness, next] = voicing", "auto [contactBrightness, next] = voicing"),
        key(
            "        // A hammer still in flight",
            """        auto mid37=voicing(midi,64.f,brightness,soft,speeds[64],felt.power,felt.periodRatio);
        if(dyn37==4) next=mid37.tint;
        // A hammer still in flight""",
        ),
        key(
            "        // A receding bass string",
            """        if(dyn37==2 || dyn37==3)
            stiffnessN=felt.stiffness(64.f,speeds[64],mid37.brightness,launchPressure(64.f),soft,midi);
        stats37[1]=stiffnessN;
        // A receding bass string""",
        ),
        key(
            "const float force = solveContact(input);",
            """float force;
        if(dyn37==3){
            Contact unit37=input;
            unit37.freeCompression/=ratio37;
            unit37.compression/=ratio37;
            force=ratio37*solveContact(unit37);
        } else force=solveContact(input);
        stats37[2]+=force;
        stats37[3]+=double(force)*force;""",
        ),
        piano(
            "const auto path = action.next(mechanical[i], events[i], i);",
            """auto path = action.next(mechanical[i], events[i], i);
            if(dyn37==7) path={};""",
        ),
        piano("const acoustics::StringField drive{", "acoustics::StringField drive{"),
        piano(
            "auto z = field.project(drive,", "if(dyn37==6) drive={};\n            auto z = field.project(drive,"
        ),
        piano("action.addNearField(z.left, z.right);", "if(dyn37!=7) action.addNearField(z.left, z.right);"),
        field(
            "room.process(left, right, returnLevel);", "room.process(left, right, dyn37==5 ? 0.f : returnLevel);"
        ),
        field(
            "constexpr float headroom = .70f;",
            """constexpr float headroom = .70f;
        if (dyn37==8) {
            *out++ = sample.left * gain * headroom;
            *out++ = sample.right * gain * headroom;
            return;
        }""",
        ),
    ]


def verify(tag):
    a = v.identity(work / tag)
    assert a["source"]["commit"] == revision and a["changes"] == [
        vars(e) for e in (edits() if tag == "probe" else [])
    ]
    return v.verify(work / tag)


if __name__ == "__main__":
    for tag in ("baseline", "probe"):
        if not (work / tag).exists():
            v.build(work / tag, revision, edits() if tag == "probe" else [], jobs=2)
        verify(tag)
