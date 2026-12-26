// C++20 adaptation of A0 src/passive.cpp to the same C ABI as C17 and Rust.
#include "lanes.h"
#include <algorithm>

namespace {
struct Drive {
    float force[64], damping[64];
    void project(const Job &job, const Bridge &bridge, int n) {
        const float position = 2 * job.location - 1;
        for (int end = 0; end < n;) {
            end = std::min(end + 8, n);
            const int i = end - 8;
            const W own = _mm256_loadu_ps(job.local + i);
            const W remote = _mm256_sub_ps(_mm256_loadu_ps(&bridge.common[i]), own);
            const W gradient = _mm256_sub_ps(_mm256_loadu_ps(&bridge.contrast[i]),
                                             _mm256_mul_ps(_mm256_set1_ps(position), own));
            const W height = _mm256_loadu_ps(job.height + i);
            const W h = _mm256_loadu_ps(job.clearance + i);
            const W pressure = _mm256_loadu_ps(job.pressure + i);
            W f = _mm256_mul_ps(height, _mm256_loadu_ps(&bridge.contact[i]));
            f = _mm256_add_ps(f, _mm256_mul_ps(h, remote));
            f = _mm256_add_ps(f, _mm256_mul_ps(h, _mm256_mul_ps(_mm256_set1_ps(.18f * position), gradient)));
            f = _mm256_add_ps(f, _mm256_mul_ps(h, _mm256_mul_ps(_mm256_set1_ps(.385f), own)));
            _mm256_storeu_ps(force + i, f);
            const W loss = _mm256_mul_ps(_mm256_set1_ps(job.loss), pressure);
            _mm256_storeu_ps(damping + i, _mm256_sub_ps(_mm256_set1_ps(1), loss));
        }
    }
};
struct Course {
    W x, v, c, s, drive;
    explicit Course(const Job &j)
        : x(pairOf(&j, 0)), v(pairOf(&j, 1)), c(pairOf(&j, 2)),
          s(pairOf(&j, 3)), drive(pairOf(&j, 4)) {}
    void save(const Job &j) const {
        split(&j, 0, x);
        split(&j, 1, v);
    }
    __forceinline float step(const Drive &d, int i) {
        const W q = _mm256_add_ps(v, _mm256_mul_ps(_mm256_set1_ps(d.force[i]), drive));
        const W damping = _mm256_set1_ps(d.damping[i]);
        v = _mm256_mul_ps(_mm256_sub_ps(_mm256_mul_ps(c, q), _mm256_mul_ps(s, x)), damping);
        x = _mm256_mul_ps(_mm256_add_ps(_mm256_mul_ps(s, q), _mm256_mul_ps(c, x)), damping);
        __m128 y = _mm_add_ps(_mm256_castps256_ps128(v), _mm256_extractf128_ps(v, 1));
        y = _mm_add_ps(y, _mm_movehl_ps(y, y));
        return _mm_cvtss_f32(_mm_add_ss(y, _mm_shuffle_ps(y, y, 1)));
    }
};
} // namespace

void receive(const Job *jobs, int count, const Bridge *bridge, int n, float *sym, float *bass) {
    Drive a, b;
    a.project(jobs[0], *bridge, n);
    if (count == 2)
        b.project(jobs[1], *bridge, n);
    Course first(jobs[0]);
    if (count == 2) {
        Course second(jobs[1]);
        for (int i = 0; i < n; ++i) {
            const float p = first.step(a, i), q = second.step(b, i);
            sym[i] = sym[i] + p + q;
            bass[i] = bass[i] + jobs[0].location * p + jobs[1].location * q;
        }
        second.save(jobs[1]);
    } else {
        for (int i = 0; i < n; ++i) {
            const float p = first.step(a, i);
            sym[i] += p;
            bass[i] += jobs[0].location * p;
        }
    }
    first.save(jobs[0]);
}
