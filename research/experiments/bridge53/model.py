"""R53c. Reciprocal string-board exchange after every free step, identical acoustic paths."""

from pathlib import Path
from textwrap import indent

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
NETWORK = HERE / "network.h"
PORT = HERE / "port.inc"
BASE = "343395634626770e59993156249754617a36f763"
STRINGS = "physics/strings.cpp"
HOOK = "namespace piano::physics {"
RUN = "        for (auto &key : keys) {"
LOSS = "            simd::set(z.commonLoss, i, (1 - std::exp(-dt * loss.bridge)) / strings);"
LOAD = """            const float taper = 1.f-ease((fn-700.f)/400.f);
            const float retained = 1.f - float(strength)*taper*taper;
            simd::set(z.commonLoss, i, (1 - std::exp(-dt * (retained*loss.bridge))) / strings);
            configurePort(n,fn,cross,scale.modalMass(),simd::get(z.shape,i),loss.bridge);
            if(n==1)
                protectedContact=guarded && taper>0;"""
END = """        }
    }
};
} // namespace
#ifdef ATELIER_WIDE"""
EXCHANGE = """        }
        if constexpr(connected) {
            network.advance();
            network.exchange(ports,used);
            for(int j=0;j<used;++j)
                keys[ports[j].key].translate(ports[j].displacement);
        }
"""
FIELDS = """    study53::Network network;
    study53::Port ports[88]{};
    explicit Bank(int rate) : network(rate,.02,spacing) {"""
SAMPLE = """        for(int frame=0;frame<n;++frame) {
        int used=0;
        for(auto &key:keys) {
            key.slice=frame;"""
CAPTURE = """                    break;
                }
                if constexpr(connected) {
                    if(key.life>0 && key.reactionK>0)
                       ports[used++]=key.reaction();
                }"""


def edits(fraction=0.0, guard=True, connected=False, matched=False, spacing=1.0):
    net = NETWORK.read_text(encoding="utf8").replace("#pragma once", "")
    defines = f"""    static constexpr bool connected = {str(connected).lower()};
    static constexpr bool guarded = {str(guard).lower()};
    static constexpr bool calibrated = {str(matched).lower()};
    static constexpr double strength = {fraction};
    bool protectedContact{{}};"""
    body = indent(PORT.read_text(encoding="utf8"), "    ")

    def patch(a, b):
        return Edit(STRINGS, a, b)

    yield patch(HOOK, net + "\n" + HOOK)
    yield patch("struct Key {", "struct Key {\n" + defines + "\n" + body)
    yield patch(
        "struct Bank final : Strings {",
        f"""struct Bank final : Strings {{
    static constexpr bool connected = Key::connected;
    static constexpr double spacing = {spacing};""",
    )
    yield patch(LOSS, LOAD)
    yield patch("if (--contact > 0 && vh < 0", "if (--contact > 0 && !protectedContact && vh < 0")
    yield patch("    explicit Bank(int rate) {", FIELDS)
    yield patch("    void reset() override {", "    void reset() override {\n        network.reset();")
    yield patch("        int end = 0;", "        // The shared bridge exchanges work at every sample.")
    yield patch("for (int i = 0; i < frames; ++i) {", "for (int i = slice; i < frames; ++i) {")
    yield patch("            end = i + 1;", "")
    yield patch(
        "        mixBlock(l, r, bass, longBridge, field, z, end);",
        "        mixOne(l,r,bass,longBridge,field,slice,z.tone[slice],z.stereo[slice],z.drive[slice]);",
    )
    yield patch(RUN, SAMPLE)
    yield patch(
        "                disperse(l, r, n, bass, longBridge);",
        "                disperse(l+frame,r+frame,1,bass+frame,longBridge+frame);",
    )
    for width in (1, 2, 3):
        anchor = f"key.run<{width}>(l, r, n, lift, bass, longBridge, bridge, rail);"
        yield patch(anchor, anchor.replace("r, n,", "r, frame+1,"))
    yield patch(
        "                    break;\n                }\n            }\n" + END,
        CAPTURE + "\n            }\n" + EXCHANGE + END,
    )


SUITE = Suite(
    "R53c",
    BASE,
    (
        ("control", ()),
        ("null", tuple(edits(guard=False))),
        ("guard", tuple(edits())),
        ("unload", tuple(edits(1.0))),
        ("wire", tuple(edits(1.0, connected=True))),
        ("matched", tuple(edits(1.0, connected=True, matched=True))),
        ("quarter", tuple(edits(0.25, connected=True, matched=True))),
        ("other", tuple(edits(0.25, connected=True, matched=True, spacing=0.97))),
    ),
    (Path(__file__), NETWORK, PORT, HERE / "plan.md", HERE / "coupling.md"),
)
