"""R58a-b. Resolve both transverse directions on each wire of the bichord."""

from pathlib import Path
from textwrap import indent

from research.experiments.wound57 import model as prior
from research.framework.suite import Suite
from research.framework.variant import Edit

DIR = Path(__file__).resolve().parent
FILE = prior.FILE
MODE = "physics/modes.h"
NORMAL = "const float d = r.offsetCents(j, n, fn, b, strings);"
PROJECTION = "compliance += simd::get(z.hs, i) * simd::get(z.impulse, i) * simd::get(z.hProjection, i);"
MIX = """            V v = z.hv;
            if constexpr (impact)
                v = add(v, impulse);
            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));
            V slide = lifted ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
            z.hv = open ? hv : mul(slide, hv);
            z.hx = open ? h : mul(slide, h);"""

# Keep the centre rotation hc,hs for the approximate short-window colour tracker.
DUAL = """            V slide = lifted ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
            V h, hv, point;
            if constexpr (S == 2) {
                V v0 = z.hv, v1 = z.uv;
                if constexpr (impact) {
                    v0 = add(v0, uniform ? impulse : mul(splat(contactWeight[0]), impulse));
                    v1 = add(v1, uniform ? impulse : mul(splat(contactWeight[1]), impulse));
                }
                V x0 = add(mul(z.tc[0], z.hx), mul(z.ts[0], v0));
                V x1 = add(mul(z.tc[1], z.ux), mul(z.ts[1], v1));
                v0 = sub(mul(z.tc[0], v0), mul(z.ts[0], z.hx));
                v1 = sub(mul(z.tc[1], v1), mul(z.ts[1], z.ux));
                h = mul(splat(.5f), add(x0,x1));
                hv = mul(splat(.5f), add(v0,v1));
                if constexpr (impact)
                    point = uniform ? h : contactMean(x0,x1);
                z.hv = open ? v0 : mul(slide,v0);
                z.hx = open ? x0 : mul(slide,x0);
                z.uv = open ? v1 : mul(slide,v1);
                z.ux = open ? x1 : mul(slide,x1);
            } else {
                V v = z.hv;
                if constexpr (impact)
                    v = add(v, impulse);
                h = add(mul(z.hc, z.hx), mul(z.hs, v));
                hv = sub(mul(z.hc, v), mul(z.hs, z.hx));
                point = h;
                z.hv = open ? hv : mul(slide,hv);
                z.hx = open ? h : mul(slide,h);
            }"""

PREDICT = """V h;
            if constexpr (S == 2) {
                V a = add(mul(z.tc[0],z.hx),mul(z.ts[0],z.hv));
                V b = add(mul(z.tc[1],z.ux),mul(z.ts[1],z.uv));
                h = uniform ? mul(splat(.5f),add(a,b)) : contactMean(a,b);
            } else {
                h = add(mul(z.hc,z.hx),mul(z.hs,z.hv));
            }"""
HELPER = """    V contactMean(V a, V b) const {
        return mul(splat(.5f),add(mul(splat(contactWeight[0]),a),
                                   mul(splat(contactWeight[1]),b)));
    }
    void reset() {"""


def broaden(condition):
    edit = prior.wire(2.0)
    return Edit(FILE, edit.before, edit.after.replace("n>1 && r.winding", condition + " && r.winding"))


def opened():
    edit = prior.split(1.0)
    return Edit(FILE, edit.before, edit.after.replace("strings > 1", "strings == 2"))


def params(option, wide):
    d = prior.wire(2.0).after if wide else NORMAL
    tune = (
        "auto tuning = [&](int j) {\n"
        + indent(d, "                ")
        + """
                return d;
            };"""
    )
    df = {"coincident": "0.f", "center": "(j==0 ? -half : half)", "follow": "hz[j]-fn"}[option]
    phase = ""
    if option != "coincident":
        phase = """const float hz[2] = {fn * std::exp2(tuning(0)/1200.f),
                                     fn * std::exp2(tuning(1)/1200.f)};"""
    if option == "center":
        phase += "\n                const float half = .5f*(hz[1]-hz[0]);"
    return (
        tune
        + f"""
            const float hp = simd::get(z.hProjection,i);
            const float ip = simd::get(z.impulse,i);
            if (strings==2) {{
                {phase}
                for (int j=0;j<2;++j) {{
                    const float tw = hw + (2*pi*dt)*({df});
                    simd::set(z.tc[j],i,hr*std::cos(tw));
                    simd::set(z.ts[j],i,hr*std::sin(tw));
                    normalCompliance[j] += .5f * simd::get(z.ts[j],i) * ip * hp;
                }}
                compliance += .5f*(simd::get(z.ts[0],i)+simd::get(z.ts[1],i))*ip*hp;
            }} else {{
                compliance += simd::get(z.hs,i)*ip*hp;
            }}"""
    )


def dual(option="center", wide=False):
    yield Edit(MODE, "V x[3], v[3], hx, hv;", "V x[3], v[3], hx, hv;\n    V ux, uv, tc[2], ts[2];")
    yield Edit(
        MODE,
        "V tangential = mul(clearMask(splat(-0.f), z.hProjection), squaredAmplitude(z.hx, z.hv));",
        """V e = squaredAmplitude(z.hx,z.hv);
    if (strings == 2)
        e = mul(splat(.5f),add(e,squaredAmplitude(z.ux,z.uv)));
    V tangential = mul(clearMask(splat(-0.f),z.hProjection),e);""",
    )
    yield Edit(FILE, NORMAL, "const float d = tuning(j);")
    yield Edit(FILE, PROJECTION, params(option, wide))
    yield Edit(FILE, "    void reset() {", HELPER)
    for stem in ("z", "g[i]"):
        yield Edit(
            FILE, f"{stem}.hx = {stem}.hv = zero();", f"{stem}.ux = {stem}.uv = {stem}.hx = {stem}.hv = zero();"
        )
    yield Edit(
        FILE,
        "mul(g[i].hx, g[i].hProjection)",
        "mul(strings == 2 ? contactMean(g[i].hx,g[i].ux) : g[i].hx, g[i].hProjection)",
    )
    yield Edit(
        FILE,
        "V h = root(add(square(z.hx), square(z.hv)));",
        """V totalH = squaredAmplitude(z.hx,z.hv);
            if constexpr (S == 2)
                totalH = mul(splat(.25f*projectionNorm),add(totalH,squaredAmplitude(z.ux,z.uv)));
            V h = root(totalH);""",
    )
    yield Edit(FILE, "V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));", PREDICT)
    yield Edit(
        FILE,
        "V basis = add(mul(splat(projectionNorm), z.shape), z.hProjection);",
        """V tangent = S == 2 ? mul(splat(.5f*projectionNorm), z.hProjection) : z.hProjection;
                        V basis = add(mul(splat(projectionNorm), z.shape), tangent);""",
    )
    yield Edit(FILE, MIX, DUAL)
    yield Edit(
        FILE,
        "mul(projected, z.shape), mul(h, z.hProjection)",
        "mul(projected, z.shape), mul(point, z.hProjection)",
    )


SUITE = Suite(
    "R58a",
    prior.SOURCE,
    (
        ("control", ()),
        ("null", tuple(dual("coincident"))),
        ("twin", tuple(dual())),
        ("follow", tuple(dual("follow"))),
        ("open", (opened(),)),
        ("twinOpen", (opened(), *dual())),
        ("wide", (prior.wire(2.0),)),
        ("wideTwin", tuple(dual(wide=True))),
        ("low", (broaden("n>=2 && n<=4"),)),
        ("high", (broaden("n>=5"),)),
    ),
    (Path(__file__), DIR / "plan.md", Path(prior.__file__), DIR.parent / "unison49/model.py"),
)
