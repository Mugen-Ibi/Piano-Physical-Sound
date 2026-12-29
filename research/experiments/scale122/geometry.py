"""Independent check of plain-wire estimates, k80 load and contact geometry."""
import math


def curve(k, data):
    q = (k - 21) / 12
    j = int(q)
    return data[j] + (q - j) * (data[j + 1] - data[j])


def ease(v):
    v = max(0., min(1., v))
    return v**2 * (3 - 2 * v)


def length(k):
    ends = [(41, 1.837), (48, 1.2875), (60, .6605), (72, .3435),
            (84, .180), (96, .095), (108, .0492)]
    for (a, low), (b, high) in zip(ends, ends[1:]):
        if a <= k <= b:
            return low * (high/low)**((k-a)/(b-a))
    raise ValueError(k)


def diameter(k):
    # Consecutive keys counted from C8 toward F2.
    count = 108 - k
    for n, mm in [(4, .8), (4, .825), (4, .85), (5, .875), (8, .9), (6, .925),
                  (6, .95), (8, .975), (6, 1.025), (7, 1.075), (6, 1.125), (4, 1.175)]:
        if count < n:
            return mm * .001
        count -= n
    raise ValueError(k)


def key(k):
    pitch = curve(k, (-17, -8, -3, -.4, 0, 3, 10, 26, 42))
    hz = 440 * 2**((k-69+pitch/100)/12)
    b = (59.e-6 * math.exp(.47635 * ((k-33)/12)**2) if k <= 45 else
         math.exp(curve(k, (-8.74, -9.74, -9.262, -8.35, -7.202, -6.27, -5.16, -4.28, -3.68))))
    d = diameter(k)
    rho = 7850
    line_mass = rho * math.pi * (d/2)**2
    old_l = min(2.01 * math.exp(-.013*(k-21)), 390 * hz**(-.965))
    old_t = curve(k, (780, 760, 710, 700, 690, 680, 660, 640, 630))
    old_m = old_t * (1+b) / (4 * hz**2 * old_l)
    old_d = (4*old_m / (old_l * rho * math.pi))**.5
    new_l = length(k)
    new_t = (2 * new_l * hz)**2 * line_mass / (1+b)
    bend = math.pi**3 * 2.10e11 * d**4 / (64 * new_t * new_l**2)
    point = .137 - .051 * ((k - 21) / 87)**2 - .0047 * ease((k-53)/8) * (1-ease((k-71)/12))
    if k < 59:
        point = .1226 + (point-.1226)*ease((k-56)/3)
    width = .004 * (1+min(1, max(0, (k-62)/10)))
    spill = .5 * math.erfc(new_l * point / (2**.5 * width))
    if k == 80:
        for size in (old_l, new_l):
            reaction = point
            for n in range(1, 97):
                fn = n*hz*((1+b*n*n)/(1+b))**.5
                if fn > 16000:
                    break
                shape = math.sin(n * math.pi * point) * math.exp(-.5*(n * math.pi * width/size)**2)
                reaction += (-1)**n * 2*shape/(math.pi*n*(1+(fn/3200)**2))
            print("k80 terms", n-1, "upper/contact", reaction*ease(2/17)/(1-ease(17/20)))
    return (old_l, new_l, old_t, new_t, old_d*1000, d*1000,
            (line_mass*new_l)/old_m, bend/b, point*new_l*1e3, 100*spill)


if __name__ == "__main__":
    print("key length_J/m length_D/m tension_J/N tension_D/N d_J/mm d_D/mm mass_ratio B_ratio point/mm outside/%")
    for midi in range(41, 109):
        print(midi, " ".join(f"{x:.6f}" for x in key(midi)))
