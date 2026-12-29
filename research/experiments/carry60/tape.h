// R60 research builds only. A private, bounded capture on the caller's thread.
// The C++ engine never owns the buffers or reads them to alter the performance.
namespace piano::physics::carry {
struct Capture {
    int frame{}, first{}, stop{}, fromLoss{}, fromGap{}, until{};
    int keys[5]{};
    bool lower{}, weaker{};
    float factor{1};
    float *courses{}, *mix{};

    bool overlap(int n) const { return courses && frame + n > first && frame < stop; }
    int slot(int midi, int n) const {
        if (overlap(n))
            for (int j = 0; j < 5; ++j)
                if (keys[j] == midi) return j;
        return -1;
    }
    bool openTest(int midi, int n) const {
        return lower && midi == keys[0] && frame + n > fromGap && frame < until;
    }
    bool active(int t) const { return t >= first && t < stop; }
    bool target(int midi, int t) const { return lower && midi == keys[0] && t >= fromGap && t < until; }
    float *voice(int index, int t) const {
        return courses + 20 * (index * (stop - first) + t - first);
    }
    void scene(int i, float l, float r, float bass, float treble, float upper,
               float beforeL, float beforeR, float lift) const {
        const int t = frame + i;
        if (!active(t)) return;
        float *p = mix + 8 * (t - first);
        p[0] = l; p[1] = r; p[2] = bass; p[3] = treble; p[4] = upper;
        p[5] = beforeL * .70f; p[6] = beforeR * .70f; p[7] = lift;
    }
};
inline thread_local Capture tape;
} // namespace piano::physics::carry
