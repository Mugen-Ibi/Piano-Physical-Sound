// R41k. At instrument creation only. Files are relative to each private run.
// Exchange the used vectors of the MIDI 53 bank; no pointers or raw structs.
        if (k == 53) {
            const char *src = lanes == 4 ? "sse2.in" : "avx2.in";
            const char *dst = lanes == 4 ? "sse2.out" : "avx2.out";
            auto *in = std::fopen(src, "rb");
            auto *out = std::fopen(dst, "wbx");
            if (!out)
                std::abort();
            auto exchange = [&](V &z) {
                if (in && std::fread(&z, sizeof(V), 1, in) != 1)
                    std::abort();
                if (std::fwrite(&z, sizeof(V), 1, out) != 1)
                    std::abort();
            };
            for (int i = 0; i < count; ++i) {
                auto &z = g[i];
                for (auto &v : z.c) exchange(v);
                for (auto &v : z.s) exchange(v);
                exchange(z.hc);
                exchange(z.hs);
                exchange(z.commonLoss);
                exchange(z.shape);
                exchange(z.hProjection);
                exchange(z.impulse);
                exchange(z.felt);
                exchange(z.contactBand);
                exchange(z.basePickup);
                exchange(z.baseHPickup);
                exchange(z.baseSide);
                exchange(z.bridgeRatio);
            }
            if ((in && (std::fgetc(in) != EOF || std::ferror(in) || std::fclose(in))) || std::fclose(out))
                std::abort();
        }
