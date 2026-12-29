    // The force-free predictor uses only the current stored oscillator
    // coordinates and frozen strike weights. No future events are observed.
    ATELIER_FORCE_INLINE void predictPoint(ContactSum &projection, int i, int wires, bool uniform) const {
        const auto &z = g[i];
        V q = zero();
        for (int j = 0; j < wires; ++j) {
            V predicted = add(mul(z.c[j], z.x[j]), mul(z.s[j], z.v[j]));
            q = add(q, uniform ? predicted : mul(splat(contactWeight[j]), predicted));
        }
        V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
        projection.accumulate(i, mul(q, z.shape), mul(h, z.hProjection));
    }
