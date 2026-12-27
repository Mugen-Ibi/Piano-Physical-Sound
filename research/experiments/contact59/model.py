"""Offline R59. Apply only to the pinned engine via the framework."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
SOURCE = "343395634626770e59993156249754617a36f763"

OLD = """    float hammer() {
        ContactSum projection;
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V q = zero();
            for (int j = 0; j < S; ++j) {
                V predicted = add(mul(z.c[j], z.x[j]), mul(z.s[j], z.v[j]));
                q = add(q, uniform ? predicted : mul(splat(contactWeight[j]), predicted));
            }
            V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
            projection.accumulate(i, mul(q, z.shape), mul(h, z.hProjection));
        }
        float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;
        const Contact input{freeCompression, compression, compliance, dt, stiffnessN, felt.power, felt.hysteresis};
        const float force = solveContact(input);
        vh -= dt * force / felt.mass;
        xh += vh * dt;"""

NEW = """    float hammer(float damper, bool lifted, bool open) {
        ContactSum projection, response;
        const V freeDecay = splat(1 - (damper - pedalLoss));
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V tx = zero(), tb = zero(), x[S], b[S];
            for (int j = 0; j < S; ++j) {
                x[j] = add(mul(z.c[j], z.x[j]), mul(z.s[j], z.v[j]));
                b[j] = uniform ? z.fx[j] : mul(splat(contactWeight[j]), z.fx[j]);
                tx = add(tx,x[j]);
                tb = add(tb,b[j]);
            }
            V damp = lifted ? freeDecay : sub(freeDecay, mul(splat(pedalLoss), z.felt));
            V slide = lifted ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
            V q = zero(), u = zero();
            for (int j = 0; j < S; ++j) {
                V w = uniform ? splat(1) : splat(contactWeight[j]);
                V a = sub(x[j],mul(tx,z.commonLoss)), r = sub(b[j],mul(tb,z.commonLoss));
                q = add(q,mul(w,open ? a : mul(damp,a)));
                u = add(u,mul(w,open ? r : mul(damp,r)));
            }
            V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
            projection.accumulate(i,mul(q,z.shape),mul(open ? h : mul(slide,h),z.hProjection));
            response.accumulate(i,mul(u,z.shape),mul(open ? z.hfx : mul(slide,z.hfx),z.hProjection));
        }
        const float secondary = bPickup == 0 ? 0 : (1 - ((damper - pedalLoss) + slideLoss))*bShape;
        float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv)*secondary;
        compliance = .5f*dt*dt/felt.mass + sum(response) + bfx*secondary;
        const Contact input{freeCompression, compression, compliance, dt, stiffnessN, felt.power, felt.hysteresis};
        const float force = float(solve59<DG>(input));
        const float old = vh;
        vh -= dt * force / felt.mass;
        xh += .5f*(vh+old)*dt;"""


def edits(dg):
    def e(a, b):
        return Edit("physics/strings.cpp", a, b)

    return (
        Edit("numerics/contact.h", "#include <cmath>", "#include <cmath>\n#include <limits>"),
        Edit(
            "numerics/contact.h",
            "struct ContactTrace {",
            (HERE / "felt59.h").read_text(encoding="utf8") + "\nstruct ContactTrace {",
        ),
        Edit("physics/modes.h", "V c[3], s[3], hc, hs;", "V c[3], s[3], hc, hs, fx[3], fv[3], hfx, hfv;"),
        e("float fullCompliance{}, projectionNorm{};", "float bfx{}, bfv{}, projectionNorm{};"),
        e("motion{}, normalCompliance[3]{}, contactWeight", "motion{}, contactWeight"),
        e("        compliance = dt * dt / felt.mass;\n", ""),
        e(
            "                compliance += bs * simd::get(z.impulse, i) * bShape;",
            """                const auto br = hold59(angle, -std::log(double(secondary)), simd::get(z.impulse,i));
                bfx = float(br.x);
                bfv = float(br.v);""",
        ),
        e(
            "            compliance += simd::get(z.hs, i) * simd::get(z.impulse, i) * simd::get(z.hProjection, i);",
            """            const auto hresp = hold59(hw, dt*loss.lateral, simd::get(z.impulse,i));
            simd::set(z.hfx, i, float(hresp.x));
            simd::set(z.hfv, i, float(hresp.v));""",
        ),
        e(
            """                float contribution = simd::get(z.s[j], i) * simd::get(z.impulse, i) * simd::get(z.shape, i);
                normalCompliance[j] += contribution;
                compliance += contribution;""",
            """                const auto resp = hold59(w, dt*loss.wire, simd::get(z.impulse,i));
                simd::set(z.fx[j], i, float(resp.x));
                simd::set(z.fv[j], i, float(resp.v));""",
        ),
        e("        fullCompliance = compliance;\n", ""),
        e("        compliance = fullCompliance;\n", ""),
        e("            compliance += (weight * weight - 1) * normalCompliance[j];\n", ""),
        e(OLD, NEW.replace("DG", str(dg).lower())),
        e("hammer<S, uniform>()", "hammer<S, uniform>(damper,lifted,open)"),
        e(
            """            V impulse = zero();
            if constexpr (impact)
                impulse = mul(force, z.impulse);
""",
            "",
        ),
        e(
            """                    V v = add(z.pulseV, impulse);
                    V x = add(mul(z.hc, z.pulseX), mul(z.hs, v));
                    z.pulseV = sub(mul(z.hc, v), mul(z.hs, z.pulseX));""",
            """                    V v = z.pulseV;
                    V x = add(add(mul(z.hc, z.pulseX), mul(z.hs, v)), mul(force,z.hfx));
                    z.pulseV = add(sub(mul(z.hc, v), mul(z.hs, z.pulseX)), mul(force,z.hfv));""",
        ),
        e(
            """                if constexpr (impact)
                    v = add(v, uniform ? impulse : mul(impulse, splat(contactWeight[j])));
                nx[j] = add(mul(z.c[j], x), mul(z.s[j], v));
                nv[j] = sub(mul(z.c[j], v), mul(z.s[j], x));""",
            """                nx[j] = add(mul(z.c[j], x), mul(z.s[j], v));
                nv[j] = sub(mul(z.c[j], v), mul(z.s[j], x));
                if constexpr (impact) {
                    V f = uniform ? force : mul(force,splat(contactWeight[j]));
                    nx[j] = add(nx[j],mul(f,z.fx[j]));
                    nv[j] = add(nv[j],mul(f,z.fv[j]));
                }""",
        ),
        e(
            """            if constexpr (impact)
                v = add(v, impulse);
            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));""",
            """            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));
            if constexpr (impact) {
                h = add(h,mul(force,z.hfx));
                hv = add(hv,mul(force,z.hfv));
            }""",
        ),
        e(
            """                // The wire sum already has the contact projection's order.
                // Reuse it only when every strike weight is exactly one.
                V projected = tx;
                if constexpr (!uniform) {
                    projected = mul(nx[0], splat(contactWeight[0]));
                    for (int j = 1; j < S; ++j)
                        projected = add(projected, mul(nx[j], splat(contactWeight[j])));
                }
                y.accumulate(i, mul(projected, z.shape), mul(h, z.hProjection));""",
            """                V projected = zero();
                for (int j = 0; j < S; ++j)
                    projected = add(projected, mul(z.x[j], splat(contactWeight[j])));
                y.accumulate(i, mul(projected, z.shape), mul(z.hx, z.hProjection));""",
        ),
        e(
            """            float velocity = bv;
            if constexpr (impact)
                velocity += simd::get(force, 0) * simd::get(g[0].impulse, 0);
            float h = bc * bx + bs * velocity;
            float slide = 1 - ((damper - pedalLoss) + slideLoss);
            bv = (bc * velocity - bs * bx) * slide;""",
            """            float h = bc * bx + bs * bv;
            float v = bc * bv - bs * bx;
            if constexpr (impact) { h += push*bfx; v += push*bfv; }
            float slide = 1 - ((damper - pedalLoss) + slideLoss);
            bv = v * slide;""",
        ),
    )


SUITE = Suite(
    "R59",
    SOURCE,
    (("control", ()), ("mid", edits(False)), ("dg", edits(True))),
    (Path(__file__), HERE / "felt59.h", HERE / "plan.md"),
)
