#include "base.h"
namespace coupled {
std::ofstream pressures("forces.f64", std::ios::binary);
using piano::simd::get;
using piano::simd::set;
constexpr int hz = 44100;
bool retainFoot = false;
int samples(int ms) { return (ms * hz + 500) / 1000; }
struct Losses {
  struct Group {
    Partial p;
    float footprint, decay{};
    int index, lane, kind;
  };
  std::vector<Group> groups;
  Stored start{};
  double minDecay = 1;
  int onset = -1;
  float pedal = 0, slide = 0, motion, lift;
  Losses(const Key &k)
      : pedal(k.pedalLoss), slide(k.slideLoss), motion(k.motion),
        lift(k.liftFromKey) {
    auto course = fromKey(k);
    int n = 0;
    if ((k.bPickup == 0) != (k.bShape == 0))
      throw std::logic_error("secondary");
    for (int i = 0; i < k.count; i++)
      for (int t = 0; t < piano::physics::lanes; t++) {
        auto &g = k.g[i];
        if (get(g.impulse, t) == 0 && get(g.shape, t) == 0 &&
            get(g.hProjection, t) == 0)
          continue;
        auto p = course.modes.at(n++);
        auto add = [&](Partial part, int kind) {
          for (int j = 0; j < part.count; j++) {
            auto &q = part.modes[j];
            q.x = kind == 2 ? k.bx : get(kind ? g.hx : g.x[j], t);
            q.v = kind == 2 ? k.bv : get(kind ? g.hv : g.v[j], t);
            start.position += q.p * q.x;
            start.energy += .5 * q.twiceEnergy();
          }
          groups.push_back({part, get(g.felt, t), 1, i, t, kind});
        };
        auto vertical = p;
        vertical.count = p.strings;
        add(vertical, 0);
        for (int j = p.strings; j < p.count; j++) {
          Partial side{};
          side.count = 1;
          side.modes[0] = p.modes[j];
          add(side, j - p.strings + 1);
        }
      }
    if (n != int(course.modes.size()))
      throw std::logic_error("lane");
  }
  void update(int i, const Key &k, float rail, float extra) {
    using namespace piano::physics;
    bool held = rail == 1 || (!retainFoot && i < samples(5)) ||
                k.damperState->alwaysOpen;
    float gap = std::max(rail, damperHeight(lift, k.fallStep, held));
    updateFoot(gap, k.dampRate, motion, k.excursionScale, k.dt, pedal, slide);
    if (pedal > 0 && onset < 0)
      onset = i;
    float blow = (pedal + extra) - pedal;
    for (auto &g : groups) {
      g.decay = g.kind == 2
                    ? 1 - (blow + slide)
                    : (1 - blow) - (g.kind ? slide : pedal) * g.footprint;
      minDecay = std::min(minDecay, double(g.decay));
    }
  }
  template <Wire w> Estimate predict() {
    Estimate e;
    for (auto &g : groups)
      g.p.prepare<w>(g.decay, e);
    if (!(e.compliance > 0 && std::isfinite(e.compliance + e.position)))
      throw std::domain_error("prediction");
    return e;
  }
  template <Wire w> Stored advance(double f) {
    Stored z;
    float travel = 0;
    for (auto &g : groups) {
      g.p.advance<w>(g.decay, f, z);
      if (!g.kind && !g.index && g.lane < 2)
        travel += (g.lane ? .5f : 1.f) *
                  std::abs(float(g.p.modes[g.p.strings - 1].x));
    }
    motion += (travel - motion) * (90 * (1.f / hz));
    return z;
  }
  float reach(Key &scratch) const {
    for (auto &g : groups)
      for (int j = 0; j < g.p.count; j++) {
        auto &a = scratch.g[g.index];
        auto &q = g.p.modes[j];
        if (g.kind == 2) {
          scratch.bx = float(q.x);
          scratch.bv = float(q.v);
        } else {
          set(g.kind ? a.hx : a.x[j], g.lane, float(q.x));
          set(g.kind ? a.hv : a.v[j], g.lane, float(q.v));
        }
      }
    return scratch.strings == 1   ? scratch.reach<1>()
           : scratch.strings == 2 ? scratch.reach<2>()
                                  : scratch.reach<3>();
  }
};
struct Monitor {
  float bound{};
  int retire = -1, freePositive = 0, gapPositive = 0, gapNegative = 0,
      lastCompression = -1;
  double negative = 0;
  bool hit = false;
  struct Window {
    double speed{}, gap{}, stored{};
    bool clear{};
  } windows[3];
  template <Wire w> Stored advance(Losses &l, Key &k, double f, double v) {
    if (f > 0)
      bound = 0;
    else if (v < 0 && !bound)
      bound = l.reach(k);
    return l.advance<w>(f);
  }
  void observe(Key &k, int i, double f, double, double, double x, double v,
               double delta, double wh, double u, Losses &l) {
    if (f > 0)
      hit = true;
    if (!f && v > 0) {
      freePositive++;
      if (hit)
        gapPositive++;
    }
    if (!f && v < 0 && hit)
      gapNegative++;
    negative += std::min(wh, 0.);
    if (delta > 0)
      lastCompression = i;
    if (retire < 0 && f == 0 && v < 0 && float(x) < -bound)
      retire = i;
    int j = 0;
    for (float t : {.025f, .050f, .100f}) {
      if (i + 1 == int(t / k.dt))
        windows[j] = {v, delta, u, !f && v < 0 && x < -l.reach(k)};
      j++;
    }
  }
};
struct Pair {
  int oldVel;
  float oldShift;
  int vel;
  float shift;
};
template <Wire method>
void run(std::ostream &csv, const Key &saved, Model model, int ms, float rail,
         Pair pair, double oldPosition, float oldPedal) {
  auto key = saved;
  Trial t{hz, key.midi, pair.vel, pair.shift, 1};
  Losses losses(key);
  const Stored start = losses.start;
  Monitor monitor;
  auto string = fromKey(key);
#include "loop.inc"
  pressures.write(reinterpret_cast<const char *>(force.data()),
                  frames * sizeof(double));
  csv << ',' << pair.oldVel << ',' << pair.oldShift << ',' << ms << ',' << rail
      << ',' << oldPedal << ',' << oldPosition << ',' << start.position << ','
      << key.xh << ',' << start.energy << ',' << key.contact << ','
      << key.strings;
  for (int j = 0; j < 3; j++)
    csv << ',' << (j < key.strings ? key.contactWeight[j] : 0);
  csv << ',' << losses.minDecay << ',' << losses.onset << ',' << monitor.retire
      << ',' << monitor.lastCompression << ',' << monitor.freePositive << ','
      << monitor.gapPositive << ',' << monitor.gapNegative << ','
      << monitor.negative;
  for (auto &w : monitor.windows)
    csv << ',' << w.speed << ',' << w.gap << ',' << w.stored << ',' << w.clear;
  csv << '\n';
}
void blocks(Bank &b, int n, float height) {
  while (n > 0) {
    constexpr int size = piano::physics::BridgeField::frames;
    alignas(32) float l[size]{}, r[size]{}, bass[size]{}, bridge[size]{},
        lift[size]{};
    std::fill_n(lift, size, height);
    b.block(l, r, std::min(n, size), lift, bass, bridge);
    n -= size;
  }
}
void collectReturn(std::ostream &csv) {
#include "header.inc"
  csv << ",oldVel,oldSoft,ms,rail,oldPedal,oldY,y,xh,S,window,strings,w0,w1,w2,"
         "minDecay,onset,retire,lastComp,freePos,gapPos,gapNeg,negativeJ";
  for (auto t : {25, 50, 100})
    csv << ",v" << t << ",gap" << t << ",u" << t << ",clear" << t;
  csv << "\n";
  constexpr Pair pairs[] = {{127, 0, 1, 0},   {127, 0, 1, 1}, {127, 0, 8, .5f},
                            {127, 0, 127, 1}, {127, 1, 1, 0}, {1, 1, 127, 0}};
  for (int midi : {21, 33, 45, 50, 60, 69, 72, 76, 84, 96, 108})
    for (int ms : {50, 73, 137, 311})
      for (float rail : {1.f, .45f, 0.f})
        for (auto pair : pairs) {
          auto b = std::make_unique<Bank>(hz);
          int j = midi - 21;
          b->strike(j, float(pair.oldVel), pair.oldShift, 1);
          blocks(*b, samples(20), 1);
          b->dampers[j].held = false;
          blocks(*b, samples(ms) - samples(20), rail);
          auto &k = b->keys[j];
          auto old = Losses(k).start;
          float pedal = k.pedalLoss, slide = k.slideLoss, lift = k.liftFromKey;
          if (k.contact)
            throw std::logic_error("previous strike still tracked");
          b->strike(j, float(pair.vel), pair.shift, 1);
          if (Losses(k).start.energy != old.energy || k.slideLoss ||
              k.pedalLoss)
            throw std::logic_error("handoff");
          if (retainFoot) {
            k.pedalLoss = pedal;
            k.slideLoss = slide;
            k.liftFromKey = lift;
          }
          for (Model m : {Model::secant, Model::corrected}) {
            csv << "A" << int(m) << ',';
            run<Wire::translated>(csv, k, m, ms, rail, pair, old.position,
                                  pedal);
            csv << "B" << int(m) << ',';
            run<Wire::velocity>(csv, k, m, ms, rail, pair, old.position, pedal);
          }
        }
}
} // namespace coupled
int main(int argc, char **argv) {
  if (argc != 2)
    return 2;
  std::string_view run = argv[1];
  if (run != "main" && run != "retained")
    return 2;
  coupled::retainFoot = run == "retained";
  std::ofstream csv("results.csv");
  csv << "label,";
  coupled::collectReturn(csv);
  coupled::pressures.close();
  csv.close();
  return csv && coupled::pressures ? 0 : 1;
}
