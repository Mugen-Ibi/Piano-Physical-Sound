// R159. Sweep pedal-up across every sample from key release to nominal seating.
// No sound files or engine state from the app. Look at the four mode velocities
// at the same time after each stroke, plus total non-negative drive energy.
#include "physics/pedal.h"
#include "physics/returns.h"
#include <array>
#include <cmath>
#include <cstdio>
#include <vector>

extern "C" __declspec(dllexport) int rail(int rate, int midi, int vel, int cc,
                                          double *out, int capacity) {
  using namespace piano::physics;
  if (rate < 40000 || rate > 96000 || midi < 21 || midi >= 88 || vel < 0 ||
      vel > 127 || cc < 0 || cc > 127 || !out)
    return 0;
  constexpr int n = BridgeField::frames;
  const float dt = 1.f / rate;
  const int k = midi - 21;
  DamperReturn model;
  model.init(dt);
  model.arm(midi, 2);
  auto &stroke = model.flights[k];
  stroke.remaining = 1;
  stroke.impulse = _mm_set1_ps(1);
  const int steps =
      n * int(std::ceil(rate * (.026 + returnDelay(vel)) / n)) + n;
  if (capacity < steps)
    return 0;
  // A stable foot setting, followed by pedal-up.
  Pedals pedal;
  pedal.railDepth = cc / 127.f;
  std::vector<float> rail(2 * steps, pedal.clearance());
  float mech[n];
  for (int pos = steps; pos < 2 * steps; pos += n)
    pedal.advance(n, dt, rail.data() + pos, mech);
  for (int t = 0; t < steps; ++t) {
    const float *lift = rail.data() + steps - t;
    auto box = model;
    std::array<Damper, 88> keys{};
    auto &f = keys[k].finger;
    if (returnDelay(vel) > 0)
      f.guide(returnDelay(vel), stroke.step, dt);
    float remaining = 1;
    double energy = 0;
    for (int pos = 0; pos < steps; pos += n) {
      box.collect(keys, lift + pos, n);
      for (int i = 0; i < n; ++i) {
        f.advance(remaining, stroke.step, false);
        energy += _mm_cvtss_f32(box.energy[i]);
        box.next(i);
      }
    }
    if (box.flights[k].remaining > 0 || !std::isfinite(energy) ||
        energy > 1.00001)
      return -1;
    out[0] = energy;
    float q[4], u[4];
    _mm_storeu_ps(q, box.ring.x);
    _mm_storeu_ps(u, box.ring.v);
    for (int j = 0; j < 4; ++j) {
      out[1 + 2 * j] = q[j];
      out[2 + 2 * j] = u[j];
    }
    out += 9;
  }
  return steps;
}
