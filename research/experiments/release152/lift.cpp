// Offline-only probe for controlled release, separate from the shipping C ABI.
#include <algorithm>
#include <atelier/piano.h>
#include <stdexcept>

struct Command {
  int frame, kind, key, value;
};
struct Snapshot {
  int frame, held, latched, amount;
  float lift, vibration, sympathetic, rail;
};

extern "C" __declspec(dllexport) int run(int rate, int wide, int block,
                                         int watch, float room, float resonance,
                                         int count, int frames,
                                         const Command *events, float *output,
                                         Snapshot *snapshots) {
  if (rate < 32000 || rate > 96000 || block < 1 || block > 8192 || watch < 21 ||
      watch > 108 || count < 0 || frames < 1 || frames > rate * 700 ||
      !output || (count && !events))
    return -1;
  try {
    piano::Piano p(rate, wide ? piano::Backend::AVX2 : piano::Backend::SSE2);
    auto settings = p.params();
    settings.room = room;
    settings.resonance = resonance;
    p.setParams(settings);
    p.reset();
    int pos = 0, next = 0, n = 0;
    piano::Mechanism m;
    while (pos < frames) {
      while (next < count && events[next].frame == pos) {
        const auto &e = events[next++];
        switch (e.kind) {
        case 1:
          p.noteOn(e.key, e.value);
          break;
        case 2:
          p.releaseKey(e.key, e.value);
          break;
        case 3:
          p.control(e.key, e.value);
          break;
        case 4:
          p.noteOff(e.key);
          break;
        case 5:
          p.stopCourse(e.key);
          break;
        case 6:
          p.reset();
          break;
        default:
          return -2;
        }
      }
      int end = std::min(pos + block, frames);
      if (next < count)
        end = std::min(end, events[next].frame);
      if (end <= pos)
        return -3;
      p.render(output + 2 * pos, end - pos);
      pos = end;
      if (snapshots) {
        p.inspect(m);
        const auto &k = m.courses[watch - 21];
        snapshots[n++] = {pos,    k.held,      k.latched,     k.releaseVelocity,
                          k.lift, k.vibration, k.sympathetic, m.rail};
      }
    }
    return next == count ? n : -4;
  } catch (...) {
    return -5;
  }
}
