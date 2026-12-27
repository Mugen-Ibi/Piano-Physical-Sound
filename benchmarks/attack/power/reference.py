"""Replay R41f binary32 decisions and compare with a continuous contact law."""

from decimal import Decimal as D, localcontext
from struct import Struct

WORD = Struct("<I")
FLOAT = Struct("<f")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def f32(x):
    return FLOAT.unpack(FLOAT.pack(x))[0]


def word(x):
    return WORD.unpack(FLOAT.pack(x))[0]


def real(bits):
    return FLOAT.unpack(WORD.pack(bits))[0]


LOW, HIGH, TOL, SMALL = map(f32, (.18, 1.9, .00002, .00001))
MIN_DAMP, MAX_DAMP = D(LOW), D(HIGH)
CAP = D(950)


def replay(inputs, record):
    """Use the recorded returns only after checking the base at every call."""
    free, initial, c, dt, k, p, h = map(real, inputs)
    midpoint = f32(.5 * f32(free + initial))
    require(midpoint > 0, "non-contact trace")
    force = lo = 0.
    hi = min(950., f32(2 * midpoint / c))
    for step in range(7):
        mm = f32(1000 * f32(midpoint - f32(.5 * c * force)))
        require(step < record[2] and word(max(mm, 0.)) == record[4 + step], "base mismatch")
        rate = f32(f32(f32(free - initial) - f32(c * force)) / dt)
        damp = min(HIGH, max(LOW, f32(1 + f32(h * rate))))
        spring = f32(k * real(record[11 + step]))
        residual = f32(f32(spring * damp) - force)
        if abs(residual) < TOL:
            stop = "tolerance"
            break
        if residual < 0:
            hi = force
        else:
            lo = force
        elastic = f32(f32(f32(500 * p) * damp) / max(SMALL, mm))
        viscous = f32(h / dt) if LOW < damp < HIGH else 0.
        slope = f32(1 + f32(f32(spring * c) * f32(elastic + viscous)))
        new = f32(force + f32(residual / slope))
        if new == force or hi == lo:
            stop = "stall" if new == force else "bracket"
            break
        if new >= hi == 950.:
            force = hi
        else:
            force = new if lo < new < hi else f32(.5 * f32(lo + hi))
    else:
        stop = "cutoff"
    require(record[:4] == (word(force), word(force), step + 1, int(stop == "stall")), "result mismatch")
    return stop


def power_bounds(x, p):
    """Positive x,p. Decimal ln/exp are nearest-even. Widen each step by one decimal ulp."""
    require(x > 0 and p > 0, "positive operands required")
    log = x.ln()
    low = (log.next_minus() * p).next_minus().exp().next_minus()
    high = (log.next_plus() * p).next_plus().exp().next_plus()
    return low, high


def rounding(x, p, returns):
    low, high = power_bounds(x, p)
    value = (low + high) / 2
    # Approximate conversion proposes a word. Verify against BOTH midpoints,
    # even at an exponent transition where the spacings differ.
    candidate = word(float(value))
    require(0 < candidate < 0x7f7fffff, "unexpected binary32 range")
    previous, center, following = (D(real(i)) for i in (candidate - 1, candidate, candidate + 1))
    left, right = (previous + center) / 2, (center + following) / 2
    require(left < low <= high < right, "ambiguous rounding or double rounding")
    require(high < center or center < low, "uncertain spacing")
    ulp = center - previous if high < center else following - center
    errors = [(D(real(b)) - value) / ulp for b in returns]
    margin = min(right - value, value - left) / ulp
    return candidate, errors, margin


def equation(inputs, force):
    """Signed raw residual and the positive magnitude of its negative slope."""
    free, initial, c, dt, k, p, h = inputs
    mm = 500 * (free + initial - c * force)
    if mm <= 0:
        return -force, D(1)
    damp = min(MAX_DAMP, max(MIN_DAMP, 1 + h * (free - initial - c * force) / dt))
    spring = k * (p * mm.ln()).exp()
    speed = h / dt if MIN_DAMP < damp < MAX_DAMP else D(0)
    return spring * damp - force, 1 + spring * c * (500 * p * damp / mm + speed)


def root(inputs, start):
    """Bracketed Newton, followed by a two-sided sign check independent of the slope."""
    if equation(inputs, CAP)[0] >= 0:
        return CAP
    require(equation(inputs, D(0))[0] > 0, "no positive root")
    lo, hi = D(0), CAP
    force = start
    for _ in range(220):
        r, slope = equation(inputs, force)
        if abs(r) < D("1e-42"):
            radius = D("1e-35")
            require(0 < force - radius < force + radius < CAP, "near constraint")
            require(equation(inputs, force - radius)[0] > 0 > equation(inputs, force + radius)[0],
                    "reference bracket failed")
            return force
        if r < 0:
            hi = force
        else:
            lo = force
        proposal = force + r / slope
        force = proposal if lo < proposal < hi else (hi + lo) / 2
    raise ValueError("reference did not converge")


def compare(pair):
    a, b = map(abs, pair)
    return "win" if a < b else "linux" if b < a else "tie"


def number(x):
    return format(x, ".17E") if x else "0"


def evaluate(inputs, base, returns, loads, precision):
    with localcontext() as ctx:
        ctx.prec = precision
        args = tuple(D(real(b)) for b in inputs)
        nearest, errors, margin = rounding(D(real(base)), args[5], returns)
        forces = [D(real(b)) for b in loads]
        target = root(args, forces[0])
        raw = [equation(args, force)[0] for force in forces]
        projected = [min(r, CAP - force) for r, force in zip(raw, forces, strict=True)]
        discrepancy = [force - target for force in forces]
        if forces[0] != forces[1]:
            require(abs(abs(discrepancy[0]) - abs(discrepancy[1])) > D("2e-35"), "force order uncertain")
        out = {
            "nearest": f"{nearest:08x}", "midpoint_ulp": number(margin),
            "target_N": number(target), "saturated": target == CAP,
            "delta_N": number(abs(forces[0] - forces[1])),
        }
        for field, values in (("power_ulp", errors), ("raw_N", raw), ("projected_N", projected),
                              ("force_error_N", discrepancy)):
            out[field] = list(map(number, values))
            out[field + "_closer"] = compare(values)
        return out
