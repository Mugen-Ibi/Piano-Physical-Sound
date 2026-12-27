"""Inject a bounded study-only observation path into a clean 3433956 archive."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
PARENT = "343395634626770e59993156249754617a36f763"
FILES = (HERE / "tape.h", HERE / "capture.inc", HERE / "project.inc")
BANK = "physics/strings.cpp"
CLOCK = "        const bool supported = damperState->raised();"
FORCE = "        const float push = impact ? hammer<S, uniform>() : 0.f;"
CONTACT = "                float gap = std::max(damperHeight(liftFromKey, fallStep, supported), lift[i]);"
AFTER = """            field.write(out + 2 * i, z, params);
        }
    }"""


def edits():
    tape, capture, project = [f.read_text(encoding="utf8") for f in FILES]
    yield Edit("physics/strings.h", "#include <memory>", "#include <memory>\n" + tape)
    yield Edit(BANK, "struct Key {", "struct Key {\n    float load60{};")
    yield Edit(BANK, FORCE, FORCE + "\n        load60 = push;")
    yield Edit(
        BANK, "if (lanes != 8 || !clear", "if (carry::tape.openTest(midi, frames) || lanes != 8 || !clear"
    )
    yield Edit(
        BANK,
        CLOCK,
        CLOCK
        + """
        auto &trace = carry::tape;
        const int slot = trace.slot(midi, frames);""",
    )
    yield Edit(
        BANK,
        CONTACT,
        """                const float support = trace.target(midi, trace.frame + i) ? 0.f : lift[i];
                float gap = std::max(damperHeight(liftFromKey, fallStep, supported), support);""",
    )
    yield Edit(BANK, "            float travel =", capture + "            float travel =")
    yield Edit(
        "piano.cpp",
        AFTER,
        """            carry::tape.scene(i, l[i], r[i], bass[i], longBridge[i], bridge.upper[i], z.left, z.right, lift[i]);
            field.write(out + 2 * i, z, params);
        }
        if (carry::tape.courses) carry::tape.frame += n;
    }""",
    )
    yield Edit("piano.cpp", "} // namespace piano\n", "} // namespace piano\n" + project)


SUITE = Suite(
    "R60a", PARENT, (("control", ()), ("capture", tuple(edits()))), (Path(__file__), *FILES, HERE / "plan.md")
)
