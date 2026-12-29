//! Same arithmetic and CRT powf as A0's unilateral contact solve.
#![no_std]
unsafe extern "C" {
    fn powf(x: f32, y: f32) -> f32;
}

#[unsafe(no_mangle)]
pub extern "C" fn hammer(
    free: f32,
    compression: f32,
    compliance: f32,
    dt: f32,
    hysteresis: f32,
    stiffness: f32,
    power: f32,
) -> f32 {
    let midpoint = 0.5 * (free + compression);
    let mut force = 0.0;
    if midpoint > 0.0 {
        let limit = 2.0 * midpoint / compliance;
        let mut lo = 0.0;
        let mut hi = if limit < 950.0 { limit } else { 950.0 };
        for _ in 0..7 {
            let mm = 1000.0 * (midpoint - 0.5 * compliance * force);
            let rate = (free - compression - compliance * force) / dt;
            let d = 1.0 + hysteresis * rate;
            let damp = if d < 0.18 {
                0.18
            } else if d > 1.9 {
                1.9
            } else {
                d
            };
            let base = if mm < 0.0 { 0.0 } else { mm };
            // CRT function by value. The base is nonnegative for finite A0 inputs.
            let spring = stiffness * unsafe { powf(base, power) };
            let residual = spring * damp - force;
            if residual.abs() < 0.00002 {
                break;
            }
            if residual < 0.0 {
                hi = force;
            } else {
                lo = force;
            }
            let depth = if mm > 0.00001 { mm } else { 0.00001 };
            let slope = 1.0
                + spring
                    * compliance
                    * (500.0 * power * damp / depth
                        + if damp > 0.18 && damp < 1.9 {
                            hysteresis / dt
                        } else {
                            0.0
                        });
            let candidate = force + residual / slope;
            if candidate == force || hi == lo {
                break;
            }
            force = if candidate >= hi && hi == 950.0 {
                hi
            } else if candidate > lo && candidate < hi {
                candidate
            } else {
                0.5 * (lo + hi)
            };
        }
    }
    force
}
