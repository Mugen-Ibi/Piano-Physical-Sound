            V h = zero(), hv = zero();
            if constexpr (impact || transport::fullTail) {
                updatePrecise<S>(i, applied, position, tx, tv, h, hv);
            } else {
                // H and M only. The model now uses the original single-
                // precision free rotations with no further hammer input.
                V nx[S], nv[S];
                for (int j = 0; j < S; ++j) {
                    const V x = z.x[j], v = z.v[j];
                    nx[j] = add(mul(z.c[j], x), mul(z.s[j], v));
                    nv[j] = sub(mul(z.c[j], v), mul(z.s[j], x));
                    tx = j == 0 ? nx[j] : add(tx, nx[j]);
                    tv = j == 0 ? nv[j] : add(tv, nv[j]);
                }
                const V leakX = mul(tx, z.commonLoss), leakV = mul(tv, z.commonLoss);
                const V damp = lifted ? freeDecay : sub(freeDecay, mul(splat(pedalLoss), z.felt));
                for (int j = 0; j < S; ++j) {
                    z.x[j] = open ? sub(nx[j], leakX) : mul(damp, sub(nx[j], leakX));
                    z.v[j] = open ? sub(nv[j], leakV) : mul(damp, sub(nv[j], leakV));
                }
                h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
                hv = sub(mul(z.hc, z.hv), mul(z.hs, z.hx));
                const V slide = lifted ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
                z.hv = open ? hv : mul(slide, hv);
                z.hx = open ? h : mul(slide, h);
            }
