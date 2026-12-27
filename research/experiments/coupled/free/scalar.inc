    struct Pair { double x, v; };

    // The exact reference also adds the signed product response * 0.
    // Recompute lanes with any exact zero in the original operation order.
    template<int S>
    void freeReference(transport::Partial &p, double damp, double slide, Pair &normal, Pair &side) {
        transport::Estimate unused;
        p.prepare<S>(contactWeight, damp, slide, unused);
        double position = 0.;
        normal = side = {0., 0.};
        for (int j = 0; j < S; ++j)
            p.normal[j].move(0., position, normal.x, normal.v);
        p.side.move(0., position, side.x, side.v);
    }

    static Pair rotate(const transport::Axis &m) {
        return {m.c * m.x + m.s * m.v, m.c * m.v - m.s * m.x};
    }

    template<int S>
    void scalarLane(transport::Partial &p, double damp, double slide, Pair &normal, Pair &side) {
        Pair state[S];
        normal = {0., 0.};
        side = rotate(p.side);
        const Pair lateral{slide * side.x, slide * side.v};
        bool check = side.x == 0. || side.v == 0. || lateral.x == 0. || lateral.v == 0.;
        for (int j = 0; j < S; ++j) {
            state[j] = rotate(p.normal[j]);
            normal.x += state[j].x;
            normal.v += state[j].v;
            check |= state[j].x == 0. || state[j].v == 0.;
        }
        const double dx = p.loss * normal.x, dv = p.loss * normal.v;
        for (auto &m : state) {
            m = {damp * (m.x - dx), damp * (m.v - dv)};
            check |= m.x == 0. || m.v == 0.;
        }
        if (check) {
            freeReference<S>(p, damp, slide, normal, side);
            return;
        }
        for (int j = 0; j < S; ++j) {
            p.normal[j].x = state[j].x;
            p.normal[j].v = state[j].v;
        }
        p.side.x = lateral.x;
        p.side.v = lateral.v;
    }

    template<int S>
    void freeStep(int i, float decay, V &tx, V &tv, V &h, V &hv) {
        Group &z = g[i];
        for (int n = 0; n < lanes; ++n) {
            auto &p = mechanical[i * lanes + n];
            Pair sum, side;
            scalarLane<S>(p, decay - pedalLoss * p.foot, decay - slideLoss * p.foot, sum, side);
            for (int j = 0; j < S; ++j) {
                simd::set(z.x[j], n, float(p.normal[j].x));
                simd::set(z.v[j], n, float(p.normal[j].v));
            }
            simd::set(z.hx, n, float(p.side.x));
            simd::set(z.hv, n, float(p.side.v));
            simd::set(tx, n, float(sum.x));
            simd::set(tv, n, float(sum.v));
            simd::set(h, n, float(side.x));
            simd::set(hv, n, float(side.v));
        }
    }
