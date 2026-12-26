// Private experimental ABI. The caller guarantees the A0 invariants.
// 1..2 jobs, 8..64 frames. Inputs may be shared, outputs and modal
// state are disjoint. lo/hi point to five packed 16-byte vector fields
// each, ordered x, v, c, s, drive. Only x and v are written.
#pragma once
typedef struct Job {
    unsigned char *lo, *hi;
    const float *height, *clearance, *pressure, *local;
    float location, loss;
} Job;

typedef struct Bridge {
    const float *common, *contrast, *contact;
} Bridge;

#ifdef __cplusplus
extern "C" {
#endif
void receive(const Job *jobs, int count, const Bridge *bridge, int n, float *sym, float *bass);
float hammer(float freeCompression, float compression, float compliance, float dt,
             float hysteresis, float stiffnessN, float power);
#ifdef __cplusplus
}
#endif
