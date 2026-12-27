    // R38c. Storage is per course. The tables are immutable after init.
    std::array<transport::Bundle, 96 / lanes> transportTable{};
    transport::Oscillator auxiliary{};
    coupled::Felt material{coupled::Design{1., 1., 1., 1., 2., 1.}, transport::material};
    double strikeX{}, strikeV{}, gap38{}, free38{}, compliance38{};
    coupled::mat::Root reaction38{};

    void initTransport() {
        for (int i = 0; i < count; ++i)
            transportTable[i].initialize(g[i], strings);
        if (bShape != 0)
            auxiliary.set(0, bc, bs, simd::get(g[0].impulse, 0));
    }
    void setTransport() {
        material = coupled::Felt({dt, vh, felt.mass, stiffnessN, felt.power, felt.hysteresis}, transport::material);
        strikeX = xh;
        strikeV = vh;
        gap38 = 0;
    }

    template<int S> float collision(float damper) {
        ContactSum displacement, response;
        const V free = splat(1 - (damper - pedalLoss));
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            const auto &tab = transportTable[i];
            const transport::Decay d(free, z.felt, pedalLoss, slideLoss);
            const auto normal = transport::propagate<S, true, true, true>(
                tab.normal, z.x, z.v, d.normal, z.commonLoss, contactWeight, zero());
            const auto side = transport::single<true, true>(tab.side, z.hx, z.hv, d.side, zero());
            displacement.accumulate(i, mul(normal.x, z.shape), mul(side.x, z.hProjection));
            response.accumulate(i, mul(normal.compliance, z.shape), mul(side.compliance, z.hProjection));
        }
        double pre = sum(displacement), cs = sum(response);
        if (bShape != 0) {
            V x = splat(bx), v = splat(bv);
            const V d = splat(1 - ((damper - pedalLoss) + slideLoss));
            const auto side = transport::single<true, true>(auxiliary, x, v, d, zero());
            pre += double(bShape) * simd::get(side.x, 0);
            cs += double(bShape) * simd::get(side.compliance, 0);
        }
        free38 = strikeX + strikeV * dt - pre;
        compliance38 = cs + .5 * double(dt) * dt / felt.mass;
        reaction38 = material.solve(1000 * gap38, 1000 * free38, 1000 * compliance38);
        const float force = float(reaction38.force);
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
