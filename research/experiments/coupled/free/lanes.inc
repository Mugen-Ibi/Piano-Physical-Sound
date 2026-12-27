// Half of the ordinary float pack, preserving the ordering of partials.
namespace transport::fp64 {
#ifdef ATELIER_WIDE
using D = __m256d;
inline D load(const double *p) { return _mm256_load_pd(p); }
inline void store(double *p, D v) { _mm256_store_pd(p, v); }
inline D up(V a, int h) {
    return _mm256_cvtps_pd(h ? _mm256_extractf128_ps(a, 1) : _mm256_castps256_ps128(a));
}
inline V down(D a, D b) {
    return _mm256_insertf128_ps(_mm256_castps128_ps256(_mm256_cvtpd_ps(a)), _mm256_cvtpd_ps(b), 1);
}
inline D plus(D a, D b) { return _mm256_add_pd(a, b); }
inline D minus(D a, D b) { return _mm256_sub_pd(a, b); }
inline D times(D a, D b) { return _mm256_mul_pd(a, b); }
inline D zero64() { return _mm256_setzero_pd(); }
inline D combine(D a, D b) { return _mm256_or_pd(a, b); }
inline D isZero(D a) { return _mm256_cmp_pd(a, zero64(), _CMP_EQ_OQ); }
inline int mask(D a) { return _mm256_movemask_pd(a); }
#else
using D = __m128d;
inline D load(const double *p) { return _mm_load_pd(p); }
inline void store(double *p, D v) { _mm_store_pd(p, v); }
inline D up(V a, int h) { return _mm_cvtps_pd(h ? _mm_movehl_ps(a, a) : a); }
inline V down(D a, D b) { return _mm_movelh_ps(_mm_cvtpd_ps(a), _mm_cvtpd_ps(b)); }
inline D plus(D a, D b) { return _mm_add_pd(a, b); }
inline D minus(D a, D b) { return _mm_sub_pd(a, b); }
inline D times(D a, D b) { return _mm_mul_pd(a, b); }
inline D zero64() { return _mm_setzero_pd(); }
inline D combine(D a, D b) { return _mm_or_pd(a, b); }
inline D isZero(D a) { return _mm_cmpeq_pd(a, zero64()); }
inline int mask(D a) { return _mm_movemask_pd(a); }
#endif
constexpr int half = lanes / 2;
static_assert(sizeof(D) == sizeof(double) * half);
struct State {
    D x, v;
    D zeros() const { return combine(isZero(x), isZero(v)); }
};
struct alignas(32) AxisPacket {
    double x[lanes], v[lanes];
    State predict(int n, D c, D s) const {
        const D px = load(x + n), pv = load(v + n);
        return {plus(times(c, px), times(s, pv)), minus(times(c, pv), times(s, px))};
    }
    void commit(int n, State a) {
        store(x + n, a.x);
        store(v + n, a.v);
    }
    void mirror(V &a, V &b) const {
        a = down(load(x), load(x + half));
        b = down(load(v), load(v + half));
    }
    void take(int n, const Axis &a) {
        x[n] = a.x;
        v[n] = a.v;
    }
    void give(int n, Axis &a) const {
        a.x = x[n];
        a.v = v[n];
    }
};
struct Packet {
    AxisPacket normal[3], side;
    void take(int n, int strings, const Partial &p) {
        for (int j = 0; j < strings; ++j)
            normal[j].take(n, p.normal[j]);
        side.take(n, p.side);
    }
    void give(int n, int strings, Partial &p) const {
        for (int j = 0; j < strings; ++j)
            normal[j].give(n, p.normal[j]);
        side.give(n, p.side);
    }
};
} // namespace transport::fp64
