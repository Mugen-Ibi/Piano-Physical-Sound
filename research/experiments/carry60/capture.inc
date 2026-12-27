            const int t = trace.frame + i;
            if (slot >= 0 && trace.active(t)) {
                if (slot == 0 && trace.weaker && t >= trace.fromLoss && t < trace.until) {
                    V retention = splat(trace.factor);
                    for (int m = 0; m < count; ++m) {
                        auto &z0 = g[m];
                        for (int j = 0; j < S; ++j) {
                            z0.x[j] = mul(retention, z0.x[j]);
                            z0.v[j] = mul(retention, z0.v[j]);
                        }
                        z0.hx = mul(retention, z0.hx);
                        z0.hv = mul(retention, z0.hv);
                    }
                    bx *= trace.factor;
                    bv *= trace.factor;
                }
                float *p = trace.voice(slot, t);
                p[0] = a * (1 - pan) + across;
                p[1] = a * (1 + pan) - across;
                p[2] = bridgeDrive * bassShare;
                p[3] = bridgeDrive * (1 - bassShare);
                p[4] = load60 * transferUpper;
                p[5] = load60;
                p[6] = vh;
                p[7] = felt.mass;
                p[8] = pedalLoss;
                p[9] = slideLoss;
                p[10] = simd::get(g[0].x[0], 0);
                p[11] = simd::get(g[0].v[0], 0);
                p[12] = S > 1 ? simd::get(g[0].x[1], 0) : 0.f;
                p[13] = S > 1 ? simd::get(g[0].v[1], 0) : 0.f;
                p[14] = simd::get(g[0].hx, 0);
                p[15] = simd::get(g[0].hv, 0);
                p[16] = supported ? 1.f : 0.f;
                p[17] = motion;
                p[18] = compression;
                p[19] = extraLoss;
            }
