        // The first Newton evaluation starts at the lower endpoint, F=0.
        // No contact quantity needs an approximation in this specialization.
        if constexpr (trace)
            ++stats.iterations;
        const float firstMM = 1000 * midpoint;
        const float firstRate = (freeCompression - compression) / dt;
        const float firstDamp = std::clamp(1 + hysteresis * firstRate, .18f, 1.9f);
        const float firstSpring = stiffnessN * std::pow(firstMM, power);
        const float firstResidual = firstSpring * firstDamp;
        if (firstResidual < .00002f)
            return 0;
        const float firstSlope = 1 + firstSpring * compliance *
                                      (500 * power * firstDamp / std::max(.00001f, firstMM) +
                                       (firstDamp > .18f && firstDamp < 1.9f ? hysteresis / dt : 0.f));
        const float next = firstResidual / firstSlope;
        if constexpr (trace)
            stats.stalls += next == 0;
        if (next == 0 || hi == 0)
            return 0;
        if (next >= hi && hi == 950.f)
            force = hi;
        else
            force = next > 0 && next < hi ? next : .5f * hi;
        for (int it = 1; it < 7; ++it) {
