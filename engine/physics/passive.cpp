#include "physics/passive.h"

namespace piano::physics {
namespace {
using W = __m256;
W pairOf(__m128 a, __m128 b) {
    return _mm256_insertf128_ps(_mm256_castps128_ps256(a), b, 1);
}
// Projection is independent across time. Recompute a few inputs in
// the last vector if needed, without advancing any modal state twice.
struct Drive {
    float force[BridgeField::frames], damping[BridgeField::frames];
    void project(const ReceiverInput &job, const BridgeField &bridge, int n) {
        const auto &support = *job.support;
        const float position = 2 * job.location - 1;
        for (int end = 0; end < n;) {
            end = std::min(end + 8, n);
            const int i = end - 8;
            const W own = _mm256_loadu_ps(job.local + i);
            const W remote = _mm256_sub_ps(_mm256_loadu_ps(&bridge.common[i]), own);
            const W gradient = _mm256_sub_ps(_mm256_loadu_ps(&bridge.contrast[i]),
                                            _mm256_mul_ps(_mm256_set1_ps(position), own));
            const W height = _mm256_loadu_ps(support.height + i);
            const W h = _mm256_loadu_ps(support.clearance + i);
            const W pressure = _mm256_loadu_ps(support.pressure + i);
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
    explicit Course(const ReceiverInput &j)
        : x(pairOf(j.lo->x, j.hi->x)), v(pairOf(j.lo->v, j.hi->v)), c(pairOf(j.lo->c, j.hi->c)),
          s(pairOf(j.lo->s, j.hi->s)), drive(pairOf(j.lo->drive, j.hi->drive)) {}
    void save(const ReceiverInput &j) const {
        j.lo->x = _mm256_castps256_ps128(x);
        j.lo->v = _mm256_castps256_ps128(v);
        j.hi->x = _mm256_extractf128_ps(x, 1);
        j.hi->v = _mm256_extractf128_ps(v, 1);
    }
    ATELIER_FORCE_INLINE float step(const Drive &d, int i) {
        const W q = _mm256_add_ps(v, _mm256_mul_ps(_mm256_set1_ps(d.force[i]), drive));
        const W damping = _mm256_set1_ps(d.damping[i]);
        v = _mm256_mul_ps(_mm256_sub_ps(_mm256_mul_ps(c, q), _mm256_mul_ps(s, x)), damping);
        x = _mm256_mul_ps(_mm256_add_ps(_mm256_mul_ps(s, q), _mm256_mul_ps(c, x)), damping);
        // Fold the high half onto the low half before the original SSE reduction.
        __m128 y = _mm_add_ps(_mm256_castps256_ps128(v), _mm256_extractf128_ps(v, 1));
        y = _mm_add_ps(y, _mm_movehl_ps(y, y));
        return _mm_cvtss_f32(_mm_add_ss(y, _mm_shuffle_ps(y, y, 1)));
    }
};
} // namespace
void receiveAVX(const ReceiverInput *jobs, int count, const BridgeField &bridge, int n,
                float *sym, float *symBass) {
    Drive a, b;
    a.project(jobs[0], bridge, n);
    if (count == 2)
        b.project(jobs[1], bridge, n);
    Course first(jobs[0]);
    if (count == 2) {
        Course second(jobs[1]);
        // Interleave two independent recurrences, keeping both additions
        // in course order for each sample and each output.
        for (int i = 0; i < n; ++i) {
            const float p = first.step(a, i), q = second.step(b, i);
            sym[i] = sym[i] + p + q;
            symBass[i] = symBass[i] + jobs[0].location * p + jobs[1].location * q;
        }
        second.save(jobs[1]);
    } else {
        for (int i = 0; i < n; ++i) {
            const float p = first.step(a, i);
            sym[i] += p;
            symBass[i] += jobs[0].location * p;
        }
    }
    first.save(jobs[0]);
}
} // namespace piano::physics
