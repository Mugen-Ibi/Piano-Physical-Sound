"""Append edits() after the original R59 dg treatment. No new file in engine/."""

from pathlib import Path

from research.experiments.contact59 import model as contact
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
DG = contact.SUITE.edits("dg")
REACH = Edit(
    "physics/strings.cpp",
    """        if (force > 0)
            retreat = 0;
        if (--contact > 0 && vh < 0 && force == 0) {
            if (retreat == 0)
                retreat = reach<S>();
            if (xh < -retreat)
                contact = 0;
        }""",
    """        --contact; // old reach bound is not valid in these coordinates""",
)

SPLIT = """    // One outer half step. r is the original amplitude retention per sample.
    // U = v - ratio*x; v += (r-1)*U - r*common. No rounding when loss vanishes.
    template<int S, bool lifted, bool open> void split59(float damper) {
        const V one = splat(1), freeDecay = splat(1-(damper-pedalLoss));
        for (int i=0; i<count; ++i) {
            auto &z = g[i];
            const V damp = open ? one : lifted ? freeDecay : sub(freeDecay,mul(splat(pedalLoss),z.felt));
            const V slide = open ? one : lifted ? freeDecay : sub(freeDecay,mul(splat(slideLoss),z.felt));
            V common = zero(), u[S];
            for (int j=0; j<S; ++j) {
                u[j] = sub(z.v[j],mul(z.ratio[j],z.x[j]));
                common = add(common,mul(z.share[j],u[j]));
            }
            for (int j=0; j<S; ++j)
                z.v[j] = sub(z.v[j],add(mul(sub(one,damp),u[j]),mul(damp,common)));
            V uh = sub(z.hv,mul(z.hRatio,z.hx));
            z.hv = sub(z.hv,mul(sub(one,slide),uh));
        }
        if (bPickup != 0) {
            float slide = 1-((damper-pedalLoss)+slideLoss);
            bv -= (1-slide)*(bv-bRatio*bx);
        }
    }
"""

OLD_PRED = contact.NEW.split("\n        float freeCompression", 1)[0]

NEW_PRED = """    float hammer() {
        if (!(felt.mass>0 && std::isfinite(felt.mass))) return std::numeric_limits<float>::quiet_NaN();
        ContactSum projection, response;
        for (int i=0; i<count; ++i) {
            const auto &z = g[i];
            V q=zero(), u=zero();
            for (int j=0; j<S; ++j) {
                V weight = uniform ? splat(1) : splat(contactWeight[j]);
                V x = add(mul(z.c[j],z.x[j]),mul(z.s[j],z.v[j]));
                q = add(q,mul(weight,x));
                u = add(u,mul(weight,mul(weight,z.fx[j])));
            }
            V h = add(mul(z.hc,z.hx),mul(z.hs,z.hv));
            projection.accumulate(i,mul(q,z.shape),mul(h,z.hProjection));
            response.accumulate(i,mul(u,z.shape),mul(z.hfx,z.hProjection));
        }
        const float secondary = bPickup == 0 ? 0 : bShape;"""


def edits():
    def e(a, b):
        return Edit("physics/strings.cpp", a, b)

    return (
        REACH,
        Edit(
            "physics/modes.h", "V commonLoss, pickup", "V ratio[3], share[3], hRatio;\n    V commonLoss, pickup"
        ),
        e("#include <cmath>", "#include <cmath>\n#include <stdexcept>"),
        e("float bfx{}, bfv{}", "float bRatio{}, bfx{}, bfv{}"),
        e(
            "                bfx = float(br.x);",
            """                bRatio = float(-std::log(double(secondary))/angle);
                if (!(bRatio >= 0 && std::isfinite(bRatio))) throw std::domain_error("secondary loss");
                bfx = float(br.x);""",
        ),
        e(
            "            const float decay = std::exp(-dt * loss.wire);",
            """            if (!(hw > 0 && loss.wire >= 0 && loss.lateral >= 0 && loss.bridge >= 0))
                throw std::domain_error("modal loss");
            simd::set(z.hRatio,i,dt*loss.lateral/hw);
            // P and I are shared by the wires of a partial. For nonzero
            // coupling M_j/sum(M) = w_j/sum(w), avoiding division by I.
            double total = 0;
            const float decay = std::exp(-dt * loss.wire);""",
        ),
        e(
            "                simd::set(z.c[j], i, decay * std::cos(w));",
            """                if (!(w > 0 && std::isfinite(w))) throw std::domain_error("modal angle");
                simd::set(z.ratio[j],i,dt*loss.wire/w);
                simd::set(z.share[j],i,w);
                total += w;
                simd::set(z.c[j], i, decay * std::cos(w));""",
        ),
        e(
            "            simd::set(z.contactBand, i,",
            """            for (int j=0; j<strings; ++j) {
                double alpha = simd::get(z.commonLoss,i)*strings*simd::get(z.share[j],i)/total;
                simd::set(z.share[j],i,float(alpha));
            }
            simd::set(z.contactBand, i,""",
        ),
        e("    // Eliminate the linear string modes", SPLIT + "    // Eliminate the linear string modes"),
        e(OLD_PRED, NEW_PRED),
        e(
            "        const float push = impact ? hammer<S, uniform>(damper,lifted,open) : 0.f;",
            """        split59<S,lifted,open>(damper);
        const float push = impact ? hammer<S, uniform>() : 0.f;""",
        ),
        e("        V freeDecay = splat(1 - (damper - pedalLoss));\n", ""),
        e(
            """            V leakX = mul(tx, z.commonLoss), leakV = mul(tv, z.commonLoss);
            V damp = lifted ? freeDecay : sub(freeDecay, mul(splat(pedalLoss), z.felt));
            for (int j = 0; j < S; ++j) {
                z.x[j] = open ? sub(nx[j], leakX) : mul(damp, sub(nx[j], leakX));
                z.v[j] = open ? sub(nv[j], leakV) : mul(damp, sub(nv[j], leakV));
            }""",
            """            for (int j=0; j<S; ++j) {
                z.x[j]=nx[j];
                z.v[j]=nv[j];
            }""",
        ),
        e(
            """            V slide = lifted ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
            z.hv = open ? hv : mul(slide, hv);
            z.hx = open ? h : mul(slide, h);""",
            """            z.hv = hv;
            z.hx = h;""",
        ),
        e(
            """            float slide = 1 - ((damper - pedalLoss) + slideLoss);
            bv = v * slide;
            bx = h * slide;""",
            """            bv = v;
            bx = h;""",
        ),
        e(
            "        across = sum(lateral) - bPickup * bv;",
            """        split59<S,lifted,open>(damper);
        across = sum(lateral) - bPickup * bv;""",
        ),
    )


SUITE = Suite(
    "R59d",
    contact.SOURCE,
    (("control", ()), ("dg", DG), ("longDg", DG + (REACH,)), ("split", DG + edits())),
    (*contact.SUITE.files, Path(__file__), HERE / "plan.md"),
)
