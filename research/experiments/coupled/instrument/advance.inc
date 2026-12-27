            const auto &tab = transportTable[i];
            const transport::Decay decays(freeDecay, z.felt, pedalLoss, slideLoss);
            const auto normal = transport::propagate<S, true, false, impact>(
                tab.normal, z.x, z.v, decays.normal, z.commonLoss, contactWeight, force);
            const auto side = transport::single<false, impact>(tab.side, z.hx, z.hv, decays.side, force);
            tx = normal.x;
            tv = normal.v;
            const V h = side.x;
            const V hv = side.v;
            if constexpr (impact) {
                V projected = mul(z.x[0], splat(contactWeight[0]));
                for (int j = 1; j < S; ++j)
                    projected = add(projected, mul(z.x[j], splat(contactWeight[j])));
                y.accumulate(i, mul(projected, z.shape), mul(z.hx, z.hProjection));
            }
