// C17 translation of A0 src/passive.cpp.
#include "lanes.h"

typedef struct Drive {
    float force[64], damping[64];
} Drive;

typedef struct Course {
    W x, v, c, s, drive;
} Course;

static void project(Drive *d, const Job *job, const Bridge *bridge, int n) {
    const float position = 2 * job->location - 1;
    for (int end = 0; end < n;) {
        end = end + 8 < n ? end + 8 : n;
        const int i = end - 8;
        const W own = _mm256_loadu_ps(job->local + i);
        const W remote = _mm256_sub_ps(_mm256_loadu_ps(bridge->common + i), own);
        const W gradient = _mm256_sub_ps(_mm256_loadu_ps(bridge->contrast + i),
                                         _mm256_mul_ps(_mm256_set1_ps(position), own));
        const W height = _mm256_loadu_ps(job->height + i);
        const W h = _mm256_loadu_ps(job->clearance + i);
        const W pressure = _mm256_loadu_ps(job->pressure + i);
        W f = _mm256_mul_ps(height, _mm256_loadu_ps(bridge->contact + i));
        f = _mm256_add_ps(f, _mm256_mul_ps(h, remote));
        f = _mm256_add_ps(f, _mm256_mul_ps(h, _mm256_mul_ps(_mm256_set1_ps(.18f * position), gradient)));
        f = _mm256_add_ps(f, _mm256_mul_ps(h, _mm256_mul_ps(_mm256_set1_ps(.385f), own)));
        _mm256_storeu_ps(d->force + i, f);
        const W loss = _mm256_mul_ps(_mm256_set1_ps(job->loss), pressure);
        _mm256_storeu_ps(d->damping + i, _mm256_sub_ps(_mm256_set1_ps(1), loss));
    }
}

static __forceinline void load(Course *c, const Job *j) {
    c->x = pairOf(j, 0);
    c->v = pairOf(j, 1);
    c->c = pairOf(j, 2);
    c->s = pairOf(j, 3);
    c->drive = pairOf(j, 4);
}

static __forceinline void save(const Course *c, const Job *j) {
    split(j, 0, c->x);
    split(j, 1, c->v);
}

static __forceinline float step(Course *c, const Drive *d, int i) {
    const W q = _mm256_add_ps(c->v, _mm256_mul_ps(_mm256_set1_ps(d->force[i]), c->drive));
    const W damping = _mm256_set1_ps(d->damping[i]);
    c->v = _mm256_mul_ps(_mm256_sub_ps(_mm256_mul_ps(c->c, q), _mm256_mul_ps(c->s, c->x)), damping);
    c->x = _mm256_mul_ps(_mm256_add_ps(_mm256_mul_ps(c->s, q), _mm256_mul_ps(c->c, c->x)), damping);
    __m128 y = _mm_add_ps(_mm256_castps256_ps128(c->v), _mm256_extractf128_ps(c->v, 1));
    y = _mm_add_ps(y, _mm_movehl_ps(y, y));
    return _mm_cvtss_f32(_mm_add_ss(y, _mm_shuffle_ps(y, y, 1)));
}

void receive(const Job *jobs, int count, const Bridge *bridge, int n, float *sym, float *bass) {
    Drive a, b;
    project(&a, jobs, bridge, n);
    if (count == 2)
        project(&b, jobs + 1, bridge, n);
    Course first;
    load(&first, jobs);
    if (count == 2) {
        Course second;
        load(&second, jobs + 1);
        for (int i = 0; i < n; ++i) {
            const float p = step(&first, &a, i), q = step(&second, &b, i);
            sym[i] = sym[i] + p + q;
            bass[i] = bass[i] + jobs[0].location * p + jobs[1].location * q;
        }
        save(&second, jobs + 1);
    } else {
        for (int i = 0; i < n; ++i) {
            const float p = step(&first, &a, i);
            sym[i] += p;
            bass[i] += jobs[0].location * p;
        }
    }
    save(&first, jobs);
}
