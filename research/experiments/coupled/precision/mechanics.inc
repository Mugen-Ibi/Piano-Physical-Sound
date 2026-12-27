    std::array<transport::Partial, 96> mechanical{};
    transport::Axis auxiliary{};
    bool precise{};
    coupled::Felt material{coupled::Design{1., 1., 1., 1., 2., 1.}, transport::material};
    double strikeX{}, strikeV{}, gap38{}, free38{}, compliance38{};
    coupled::mat::Root reaction38{};

    void initTransport() {
        for (int i = 0; i < count; ++i)
            for (int n = 0; n < lanes; ++n)
                mechanical[i*lanes+n].init(g[i], n, strings);
        if (bShape != 0)
            auxiliary.init(bc, bs, simd::get(g[0].impulse, 0), bShape);
    }
    void setTransport() {
        // Reset, stop and end-of-life make the original Group coordinates
        // authoritative. Never overwrite live wide state on a restrike.
        double origin = 0.;
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            for (int n = 0; n < lanes; ++n) {
                auto &part = mechanical[i*lanes+n];
                auto take = [&](transport::Axis &a, V x, V v, double w) {
                    if (!precise) {
                        a.x = simd::get(x, n);
                        a.v = simd::get(v, n);
                    }
                    origin += a.x * (w * a.p);
                };
                for (int j = 0; j < strings; ++j)
                    take(part.normal[j], z.x[j], z.v[j], contactWeight[j]);
                take(part.side, z.hx, z.hv, 1.);
                if (i == 0 && n == 0 && bShape != 0) {
                    if (!precise) {
                        auxiliary.x = bx;
                        auxiliary.v = bv;
                    }
                    origin += auxiliary.x * auxiliary.p;
                }
            }
        }
        precise = true;
        material = coupled::Felt({dt, vh, felt.mass, stiffnessN, felt.power, felt.hysteresis}, transport::material);
        strikeX = origin;
        strikeV = vh;
        xh = float(origin);
        gap38 = 0;
    }

    template<int S, bool impact> double prepare(float damper) {
        if constexpr (!impact && !transport::fullTail) {
            precise = false;
            return 0.;
        }
        transport::Estimate est;
        const float d = 1 - (damper - pedalLoss);
        for (int i = 0; i < count * lanes; ++i) {
            auto &part = mechanical[i];
            part.prepare<S>(contactWeight, d - pedalLoss * part.foot, d - slideLoss * part.foot, est);
            if (i == 0 && bShape != 0) {
                auxiliary.predict(1.);
                auxiliary.response(est, 1 - ((damper - pedalLoss) + slideLoss));
            }
        }
        if constexpr (!impact)
            return 0.;
        free38 = strikeX + strikeV * dt - est.position;
        compliance38 = est.response + .5 * double(dt) * dt / felt.mass;
        reaction38 = material.solve(1000 * gap38, 1000 * free38, 1000 * compliance38);
        const double force = transport::mode == transport::Memory::force
                           ? double(float(reaction38.force)) : reaction38.force;
        const double v = strikeV - double(dt) * force / felt.mass;
        strikeX += .5 * dt * (strikeV + v);
        strikeV = v;
        vh = float(v);
        xh = float(strikeX);
        if (force > 0)
            retreat = 0;
        if (--contact > 0 && vh < 0 && force == 0) {
            if (retreat == 0)
                retreat = reach<S>();
            if (xh < -retreat)
                contact = 0;
        }
        return force;
    }
    template<int S> void updatePrecise(int i, double force, double &position, V &tx, V &tv, V &h, V &hv) {
        auto &z = g[i];
        for (int n = 0; n < lanes; ++n) {
            auto &part = mechanical[i*lanes+n];
            double x = 0., v = 0., sx = 0., sv = 0.;
            auto update = [&](transport::Axis &m, V &a, V &b, double &px, double &pv) {
                m.move(force, position, px, pv);
                simd::set(a, n, float(m.x));
                simd::set(b, n, float(m.v));
            };
            for (int j = 0; j < S; ++j)
                update(part.normal[j], z.x[j], z.v[j], x, v);
            update(part.side, z.hx, z.hv, sx, sv);
            simd::set(tx, n, float(x));
            simd::set(tv, n, float(v));
            simd::set(h, n, float(sx));
            simd::set(hv, n, float(sv));
        }
    }
