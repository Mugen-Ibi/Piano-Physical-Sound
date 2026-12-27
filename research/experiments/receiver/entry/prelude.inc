    // No hammer has driven a string since initialization. The action,
    // dampers, radiation and room are still live. bridge may predate reset.
    void beforeFirst(float *out, int frames) {
        while (frames > 0) {
            const int n = std::min(frames, quantum);
            Keybed::Mask events[quantum]{};
            action.bed.collect(events, n);
            float lift[quantum]{}, mechanical[quantum];
            pedals.advance(n, dt, lift, mechanical);
            action.returns.collect(strings->dampers, lift, n);
            // ADVANCE_RECEIVER_TIME
            for (int i = 0; i < n; ++i) {
                const auto path = action.next(mechanical[i], events[i], i);
                auto z = field.project(acoustics::StringField{},
                                       {path.pressure, path.railSide, path.caseMid, path.caseSide}, params);
                action.addNearField(z.left, z.right);
                field.write(out + 2 * i, z, params);
            }
            out += n * 2;
            frames -= n;
        }
    }
