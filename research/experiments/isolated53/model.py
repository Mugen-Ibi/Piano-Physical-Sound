"""R53f. Remove only the transfer *between* keys and repeat the detuning at fixed mode count."""

from pathlib import Path

from research.experiments.bridge53 import model as c

HERE = Path(__file__).resolve().parent
PRIVATE = """    std::vector<study53::Network> local;
    std::array<bool,88> tapped{};
    explicit Bank(int rate) : network(rate,.02,spacing), local(88,network) {"""
STEP = """            for(int j=0;j<used;++j)
                tapped[ports[j].key]=true;
            for(int k=0;k<88;++k)
                if(tapped[k]) local[k].advance();
            for(int j=0;j<used;++j)
                local[ports[j].key].exchange(ports+j,1);"""
RESET = """        network.reset();
        tapped.fill(false);
        for(auto &board : local) board.reset();"""


def patch(a, b):
    return c.Edit(c.STRINGS, a, b)


def isolated(name):
    yield from c.SUITE.edits(name)
    yield patch("namespace piano::study53 {", "#include <vector>\nnamespace piano::study53 {")
    yield patch("    explicit Bank(int rate) : network(rate,.02,spacing) {", PRIVATE)
    yield patch("        network.reset();", RESET)
    yield patch("            network.advance();\n            network.exchange(ports,used);", STEP)


SUITE = c.Suite(
    "R53f",
    c.BASE,
    (
        ("control", ()),
        ("wireSelf", tuple(isolated("wire"))),
        ("quarterSelf", tuple(isolated("quarter"))),
        ("lightUnload", tuple(c.edits(0.25))),
        ("shift92", c.SUITE.edits("other") + (patch("if (hz > 2000.)", "if (hz > 2000.*spread)"),)),
    ),
    (*c.SUITE.files, Path(__file__), HERE / "plan.md"),
)
