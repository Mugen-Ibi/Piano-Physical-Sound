    // packed is authoritative only when precise && freeActive.
    std::array<transport::fp64::Packet, 96 / lanes> packed{};
    bool freeActive{};

    void restore() {
        if (precise && freeActive)
            for (int i = 0; i < count; ++i)
                for (int n = 0; n < lanes; ++n)
                    packed[i].give(n, strings, mechanical[i * lanes + n]);
        freeActive = false;
    }

    // Used by the independent observer only. The caller never treats
    // either double store as authoritative when !precise.
    Pair coordinate(int i, int n, int j) const {
        if (j == 4) return {auxiliary.x, auxiliary.v};
        if (precise && freeActive) {
            const auto &a = j == 3 ? packed[i].side : packed[i].normal[j];
            return {a.x[n], a.v[n]};
        }
        const auto &p = mechanical[i * lanes + n];
        const auto &a = j == 3 ? p.side : p.normal[j];
        return {a.x, a.v};
    }

    template<int S>
    void freeStep(int i, float decay, V &tx, V &tv, V &h, V &hv) {
        using namespace transport::fp64;
        auto &block = packed[i];
        if (!freeActive)
            for (int n = 0; n < lanes; ++n)
                block.take(n, S, mechanical[i * lanes + n]);
        Group &z = g[i];
        // The damper and blow coefficients round in binary32 in D1/D3.
        const V damp = sub(splat(decay), mul(splat(pedalLoss), z.felt));
        const V slide = sub(splat(decay), mul(splat(slideLoss), z.felt));
        State sum[2], side[2];
        int fallback = 0;
        for (int b = 0; b < 2; ++b) {
            const int at = b * half;
            const D gain = up(damp, b), other = up(slide, b), leak = up(z.commonLoss, b);
            State q[S];
            D sumX = zero64(), sumV = zero64(), special = zero64();
            for (int j = 0; j < S; ++j) {
                q[j] = block.normal[j].predict(at, up(z.c[j], b), up(z.s[j], b));
                sumX = plus(sumX, q[j].x);
                sumV = plus(sumV, q[j].v);
                special = combine(special, q[j].zeros());
            }
            sum[b] = {sumX, sumV};
            const D dx = times(leak, sumX), dv = times(leak, sumV);
            for (auto &m : q) {
                m = {times(gain, minus(m.x, dx)), times(gain, minus(m.v, dv))};
                special = combine(special, m.zeros());
            }
            side[b] = block.side.predict(at, up(z.hc, b), up(z.hs, b));
            const State lateral{times(other, side[b].x), times(other, side[b].v)};
            special = combine(special, combine(lateral.zeros(), side[b].zeros()));
            const int bits = mask(special) << at;
            if (bits) {
                fallback |= bits;
                for (int n = at; n < at + half; ++n)
                    if (bits & (1 << n))
                        block.give(n, S, mechanical[i * lanes + n]);
            }
            for (int j = 0; j < S; ++j)
                block.normal[j].commit(at, q[j]);
            block.side.commit(at, lateral);
        }
        tx = down(sum[0].x, sum[1].x);
        tv = down(sum[0].v, sum[1].v);
        h = down(side[0].x, side[1].x);
        hv = down(side[0].v, side[1].v);
        if (fallback) {
            for (int n = 0; n < lanes; ++n) {
                if (!(fallback & (1 << n))) continue;
                auto &p = mechanical[i * lanes + n];
                Pair normal, lateral;
                freeReference<S>(p, simd::get(damp, n), simd::get(slide, n), normal, lateral);
                block.take(n, S, p);
                simd::set(tx, n, float(normal.x));
                simd::set(tv, n, float(normal.v));
                simd::set(h, n, float(lateral.x));
                simd::set(hv, n, float(lateral.v));
            }
        }
        for (int j = 0; j < S; ++j)
            block.normal[j].mirror(z.x[j], z.v[j]);
        block.side.mirror(z.hx, z.hv);
    }
