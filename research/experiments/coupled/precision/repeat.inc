// R38f execution scaffolding. This is an observer only.
constexpr int hz = 44100;

void continueBank(Bank &bank, int length, float height) {
    constexpr int limit = BridgeField::frames;
    alignas(32) float lift[limit]{};
    std::fill_n(lift, limit, height);
    while (length > 0) {
        alignas(32) float l[limit]{}, r[limit]{}, bass[limit]{}, bridge[limit]{};
        const int n = std::min(limit, length);
        bank.block(l, r, n, lift, bass, bridge);
        length -= n;
    }
}

void run(std::ostream &table, std::ostream &raw, int key, int earlyVel, float earlyShift,
         int velocity, float shift, int ms, int rail) {
    const int rate = hz;
    const float bright = 1.f;
    auto instrument = std::make_unique<Bank>(hz);
    Bank &bank = *instrument;
    auto samples = [](int duration) { return int(std::lround(.001 * duration * hz)); };
    const int release = std::min(samples(ms)-1, samples(20));
    const float lift = rail / 100.f;
    Key &k = bank.keys[key-21];
    k.strike(float(earlyVel), earlyShift, bright);
    continueBank(bank, release, 1.f);
    k.damperState->held = false;
    continueBank(bank, samples(ms)-release, lift);
    const auto oldPoint = Observer(k).getState(k);
    const int silent = k.life == 0;
    const int tracking = k.contact;
    const double prior = transport::mode == transport::Memory::force
                       ? double(float(k.reaction38.force)) : k.reaction38.force;
    const double oldForce = tracking ? prior : 0.;
    const double oldKinetic = tracking ? .5 * k.felt.mass * k.strikeV * k.strikeV : 0.;
    const double oldPotential = tracking ? stored(k, k.strikeX-oldPoint.position, k.material.memory) : 0.;
    k.strike(float(velocity), shift, bright);
    const int horizon = k.contact;
    Observer observe(k);
    Audit a;
    double v = k.strikeV, x = k.strikeX, h = k.dt, m = k.felt.mass;
    auto z = observe.getState(k);
    double u = 0, delta = x - z.position;
    const double H = .5 * m * v * v, speed = v;
    const double e0 = H + z.energy;
    const double switchIn = z.energy - oldPoint.energy;
    const double initialGap = delta;
    double energy = e0;
    if (!(H > 0. && z.energy >= 0. && std::isfinite(e0)))
        throw std::logic_error("invalid second strike");
    const int frames = samples(100);
