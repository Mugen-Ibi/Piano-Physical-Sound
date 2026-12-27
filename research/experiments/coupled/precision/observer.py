"""Additional independent reads of stored modal state and the precision switch."""

from research.framework import variant

from ..instrument import variants as old


def source():
    code = old.file("probe.cpp")

    def apply(before, after):
        nonlocal code
        code = variant.Edit("probe.cpp", before, after).apply(code)

    apply("// R38c, diagnostic only.", "// R38e, diagnostic only.")
    apply(
        "    Point getState(const Key &k) const {",
        "    Point getState(const Key &k, bool rounded = false) const {",
    )
    apply(
        """            const double x = j < 3 ? get(z.x[j],n) : j == 3 ? get(z.hx,n) : k.bx;
            const double v = j < 3 ? get(z.v[j],n) : j == 3 ? get(z.hv,n) : k.bv;""",
        """            const double fx = j < 3 ? get(z.x[j],n) : j == 3 ? get(z.hx,n) : k.bx;
            const double fv = j < 3 ? get(z.v[j],n) : j == 3 ? get(z.hv,n) : k.bv;
            const auto &part = k.mechanical[m.group*lanes+n];
            const auto &a = j < 3 ? part.normal[j] : j == 3 ? part.side : k.auxiliary;
            if (k.precise && (float(a.x) != fx || float(a.v) != fv))
                throw std::logic_error("incorrect mirror");
            const double x = k.precise && !rounded ? a.x : fx;
            const double v = k.precise && !rounded ? a.v : fv;""",
    )
    apply(
        "    std::vector<double> forces(frames);",
        """    std::vector<double> forces(frames);
    int handoff = -1;
    double switchEnergy = 0., switchPosition = 0.;""",
    )
    apply(
        "        const bool impact = k.contact != 0;",
        """        const bool impact = k.contact != 0;
        const bool transition = !impact && k.precise && !transport::fullTail;
        if (transition) {
            if (handoff >= 0 || !i)
                throw std::logic_error("invalid transfer");
            const auto low = observe.getState(k, true);
            handoff = i;
            switchEnergy = (low.energy - z.energy) / e0;
            switchPosition = low.position - z.position;
        }""",
    )
    apply(
        "        const double f = forces[i] = impact ? float(k.reaction38.force) : 0.;",
        """        if (k.precise != (impact || transport::fullTail))
            throw std::logic_error("incorrect authority");
        const double load = transport::mode == transport::Memory::force
                          ? double(float(k.reaction38.force)) : k.reaction38.force;
        const double f = forces[i] = impact ? load : 0.;""",
    )
    apply(
        "          << ',' << a.iterations << ',' << a.freeGain;",
        """          << ',' << a.iterations << ',' << a.freeGain
          << ',' << handoff << ',' << switchEnergy << ',' << switchPosition;""",
    )
    apply(
        '"iterations,free_gain,speed,dt,mass,K,power,alpha,initial,min_cs,force,impulse,bounce,total,"',
        '"iterations,free_gain,handoff,switch_energy,switch_x,speed,dt,mass,K,power,alpha,initial,min_cs,force,impulse,bounce,total,"',
    )
    return code + "\n"
