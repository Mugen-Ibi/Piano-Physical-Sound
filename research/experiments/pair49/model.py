"""R49b. Symmetric two-point approximation to a lateral unison distribution."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit


def modes(before, after):
    return Edit("physics/modes.h", before, after)


def strings(before, after):
    return Edit("physics/strings.cpp", before, after)


def pair(spread):
    return (
        modes("V c[3], s[3], hc, hs;", """V c[3], s[3], hc, hs;
    // hx,hv are the upper branch. hc,hs remain the unsplit tint estimator.
    V uc, us, lc, ls, lx, lv;"""),
        modes("static V squaredAmplitude", """static V meanPair(V a, V b) {
    return mul(splat(.5f), add(a, b));
}
static V squaredAmplitude"""),
        modes("squaredAmplitude(z.hx, z.hv)",
              "meanPair(squaredAmplitude(z.hx, z.hv), squaredAmplitude(z.lx, z.lv))"),
        strings("// No per-sample dispatch.", """// Standard deviation of relative offsets, centred before transfer.
[[maybe_unused]] static float relativeWidth(const Regulation &r, int n, float fn, float b, int strings) {
    if (strings == 1)
        return 0;
    double sum = 0, squares = 0;
    for (int j = 0; j < strings; ++j) {
        double cents = r.offsetCents(j, n, fn, b, strings);
        double delta = std::exp2(cents / 1200.) - 1.;
        sum += delta;
        squares += delta * delta;
    }
    return float(std::sqrt(std::max(0., (squares - sum * sum / strings) / strings)));
}
// No per-sample dispatch."""),
        strings("if (fraction > 0) {", f"""const float delta = n > 1 ? 2 * pi * fn * ({spread}) * dt : 0.f;
            simd::set(z.uc, i, hr * std::cos(hw + delta));
            simd::set(z.us, i, hr * std::sin(hw + delta));
            simd::set(z.lc, i, hr * std::cos(hw - delta));
            simd::set(z.ls, i, hr * std::sin(hw - delta));
            if (fraction > 0) {{"""),
        strings("compliance += simd::get(z.hs, i) *", """const float response = .5f * (simd::get(z.us, i) + simd::get(z.ls, i));
            compliance += response *"""),
        strings("z.hx = z.hv = zero();", "z.lx = z.lv = z.hx = z.hv = zero();"),
        strings("g[i].hx = g[i].hv = zero();", "g[i].lx = g[i].lv = g[i].hx = g[i].hv = zero();"),
        strings("mul(g[i].hx, g[i].hProjection)", "mul(meanPair(g[i].hx, g[i].lx), g[i].hProjection)"),
        strings("V h = root(add(square(z.hx), square(z.hv)));", """V h = meanPair(root(squaredAmplitude(z.hx, z.hv)),
                           root(squaredAmplitude(z.lx, z.lv)));"""),
        strings("V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));", """V h = meanPair(add(mul(z.uc, z.hx), mul(z.us, z.hv)),
                           add(mul(z.lc, z.lx), mul(z.ls, z.lv)));"""),
        strings("""V v = z.hv;
            if constexpr (impact)
                v = add(v, impulse);
            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));""", """V v = z.hv, w = z.lv;
            if constexpr (impact) {
                v = add(v, impulse);
                w = add(w, impulse);
            }
            V h = add(mul(z.uc, z.hx), mul(z.us, v));
            V hv = sub(mul(z.uc, v), mul(z.us, z.hx));
            V l = add(mul(z.lc, z.lx), mul(z.ls, w));
            V lv = sub(mul(z.lc, w), mul(z.ls, z.lx));"""),
        strings("z.hx = open ? h : mul(slide, h);", """z.hx = open ? h : mul(slide, h);
            z.lv = open ? lv : mul(slide, lv);
            z.lx = open ? l : mul(slide, l);
            // Read before applying slide, as for the original single state.
            h = meanPair(h, l);
            hv = meanPair(hv, lv);"""),
    )


SUITE = Suite(
    "R49b",
    "343395634626770e59993156249754617a36f763",
    (
        ("control", ()),
        ("coincident", pair("0.f")),
        ("locked", pair("relativeWidth(r, n, fn, b, strings)")),
        ("free", pair("relativeWidth(r, 1, f, b, strings)")),
    ),
    (Path(__file__),),
)
