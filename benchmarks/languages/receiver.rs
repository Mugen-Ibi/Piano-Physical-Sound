//! Rust 2024, mirror of A0 src/passive.cpp. See abi.h for the caller's contract.
#![no_std]

use core::arch::x86_64::*;
use core::mem::{MaybeUninit, offset_of, size_of};

#[repr(C)]
pub struct Job {
    lo: *mut u8,
    hi: *mut u8,
    height: *const f32,
    clearance: *const f32,
    pressure: *const f32,
    local: *const f32,
    location: f32,
    loss: f32,
}

#[repr(C)]
pub struct Bridge {
    common: *const f32,
    contrast: *const f32,
    contact: *const f32,
}

const _: () = assert!(size_of::<Job>() == 56 && offset_of!(Job, location) == 48);
const _: () = assert!(size_of::<Bridge>() == 24);

struct Drive {
    force: [MaybeUninit<f32>; 64],
    damping: [MaybeUninit<f32>; 64],
}

impl Drive {
    const EMPTY: Self = Self {
        force: [MaybeUninit::uninit(); 64],
        damping: [MaybeUninit::uninit(); 64],
    };

    unsafe fn project(&mut self, j: &Job, bridge: &Bridge, n: usize) {
        let position = 2.0 * j.location - 1.0;
        let mut end = 0;
        // Each vector ends in [8, n]. A final partial vector rewrites
        // some of the preceding samples before the recurrence starts.
        unsafe {
            while end < n {
                end = (end + 8).min(n);
                let i = end - 8;
                let own = _mm256_loadu_ps(j.local.add(i));
                let remote = _mm256_sub_ps(_mm256_loadu_ps(bridge.common.add(i)), own);
                let gradient = _mm256_sub_ps(
                    _mm256_loadu_ps(bridge.contrast.add(i)),
                    _mm256_mul_ps(_mm256_set1_ps(position), own),
                );
                let height = _mm256_loadu_ps(j.height.add(i));
                let h = _mm256_loadu_ps(j.clearance.add(i));
                let pressure = _mm256_loadu_ps(j.pressure.add(i));
                let mut f = _mm256_mul_ps(height, _mm256_loadu_ps(bridge.contact.add(i)));
                f = _mm256_add_ps(f, _mm256_mul_ps(h, remote));
                let grad = _mm256_mul_ps(_mm256_set1_ps(0.18 * position), gradient);
                f = _mm256_add_ps(f, _mm256_mul_ps(h, grad));
                let self_drive = _mm256_mul_ps(_mm256_set1_ps(0.385), own);
                f = _mm256_add_ps(f, _mm256_mul_ps(h, self_drive));
                _mm256_storeu_ps(self.force.as_mut_ptr().add(i).cast(), f);
                let loss = _mm256_mul_ps(_mm256_set1_ps(j.loss), pressure);
                let damp = _mm256_sub_ps(_mm256_set1_ps(1.0), loss);
                _mm256_storeu_ps(self.damping.as_mut_ptr().add(i).cast(), damp);
            }
        }
    }
}

struct Course {
    x: __m256,
    v: __m256,
    c: __m256,
    s: __m256,
    drive: __m256,
}

impl Course {
    #[inline(always)]
    unsafe fn load(j: &Job) -> Self {
        // The C++ adapter asserts each 16-byte field offset and object size.
        let pair = |field| unsafe {
            let lo = j.lo.add(field * 16usize).cast::<__m128>().read_unaligned();
            let hi = j.hi.add(field * 16usize).cast::<__m128>().read_unaligned();
            _mm256_insertf128_ps::<1>(_mm256_castps128_ps256(lo), hi)
        };
        Self {
            x: pair(0),
            v: pair(1),
            c: pair(2),
            s: pair(3),
            drive: pair(4),
        }
    }

    #[inline(always)]
    unsafe fn save(&self, j: &Job) {
        let split = |field, value| unsafe {
            let lo = _mm256_castps256_ps128(value);
            let hi = _mm256_extractf128_ps::<1>(value);
            j.lo.add(field * 16usize)
                .cast::<__m128>()
                .write_unaligned(lo);
            j.hi.add(field * 16usize)
                .cast::<__m128>()
                .write_unaligned(hi);
        };
        split(0, self.x);
        split(1, self.v);
    }

    #[inline(always)]
    unsafe fn step(&mut self, d: &Drive, i: usize) -> f32 {
        // The projection has initialized [0, n), and i is in this range.
        unsafe {
            let force = _mm256_set1_ps(d.force.as_ptr().add(i).read().assume_init());
            let damping = _mm256_set1_ps(d.damping.as_ptr().add(i).read().assume_init());
            let q = _mm256_add_ps(self.v, _mm256_mul_ps(force, self.drive));
            let v = _mm256_sub_ps(_mm256_mul_ps(self.c, q), _mm256_mul_ps(self.s, self.x));
            let x = _mm256_add_ps(_mm256_mul_ps(self.s, q), _mm256_mul_ps(self.c, self.x));
            self.v = _mm256_mul_ps(v, damping);
            self.x = _mm256_mul_ps(x, damping);
            let y = _mm_add_ps(
                _mm256_castps256_ps128(self.v),
                _mm256_extractf128_ps::<1>(self.v),
            );
            let y = _mm_add_ps(y, _mm_movehl_ps(y, y));
            _mm_cvtss_f32(_mm_add_ss(y, _mm_shuffle_ps::<1>(y, y)))
        }
    }
}

/// # Safety
/// AVX2. Caller must meet abi.h's length, lifetime and disjointness contract.
/// Inputs remain readable and state/output buffers writable until return.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn receive(
    jobs: *const Job,
    count: i32,
    bridge: *const Bridge,
    n: i32,
    sym: *mut f32,
    bass: *mut f32,
) {
    let n = n as usize;
    let mut a = Drive::EMPTY;
    let mut b = Drive::EMPTY;
    unsafe {
        a.project(&*jobs, &*bridge, n);
        if count == 2 {
            b.project(&*jobs.add(1), &*bridge, n);
        }
        let mut first = Course::load(&*jobs);
        if count == 2 {
            let mut second = Course::load(&*jobs.add(1));
            for i in 0..n {
                let p = first.step(&a, i);
                let q = second.step(&b, i);
                *sym.add(i) = *sym.add(i) + p + q;
                *bass.add(i) = *bass.add(i) + (*jobs).location * p + (*jobs.add(1)).location * q;
            }
            second.save(&*jobs.add(1));
        } else {
            for i in 0..n {
                let p = first.step(&a, i);
                *sym.add(i) += p;
                *bass.add(i) += (*jobs).location * p;
            }
        }
        first.save(&*jobs);
    }
}
