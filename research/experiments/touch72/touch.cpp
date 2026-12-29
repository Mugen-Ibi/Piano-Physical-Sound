// Offline only. Reuse the exact 24-bit writer, dither and constants of the CLI.
#include "renderer/render.cpp"
#include "score/notation.h"
#include <fstream>
#include <iomanip>
#include <iostream>

using namespace piano;

void checkTrace(bool ok) {
    if (!ok) throw std::runtime_error("Invalid score, trace or output");
}

int main(int argc, char **argv) try {
    checkTrace(argc == 2);
    std::filesystem::path out(argv[1]);
    checkTrace(std::filesystem::create_directory(out));
    const auto s = loadScore("examples/moonlight-iii.piano");
    auto note = s.notation->notes.begin();
    const int frames = int(std::ceil((s.duration + 4) * rate));
    Writer wav(out / "observed.wav");
    wav.header(frames);
    std::ofstream csv(out / "contacts.csv");
    csv.exceptions(std::ios::failbit | std::ios::badbit);
    csv << "frame,line,beat,key,velocity,voice,strike,delay_frames,peak,impulse,duration,truncated,"
           "ref_delay_frames,ref_peak,ref_impulse,ref_duration,ref_truncated\n" << std::setprecision(12);
    Piano live(rate), stopped(rate);
    for (auto *p : {&live, &stopped}) {
        p->setParams({});
        p->reset();
        p->observeContacts(true);
    }
    std::cout << frames << " frames, AVX2=" << (live.diagnostics().backend == Backend::AVX2) << std::endl;
    // Each trace remains available until the next launch on its own key.
    const Notation::Note *pending[128]{};
    unsigned strikes[128]{};
    auto collect = [&](int k) {
        if (auto *n = pending[k]) {
            csv << std::lround(n->on * rate) << ',' << n->line << ',' << n->beat << ',' << k << ','
                << n->velocity << ',' << n->voice << ',' << strikes[k];
            for (auto *p : {&live, &stopped}) {
                HammerTrace t;
                checkTrace(p->inspectContact(k, t) && t.complete && t.midi == k && t.rate == rate &&
                           t.strike == (p == &live ? strikes[k] : 1u));
                checkTrace((t.count > 0) == (t.delay >= 0));
                csv << ',' << (t.count ? std::lround(t.delay * rate) : -1) << ',' << t.peak << ','
                    << t.impulse << ',' << t.duration << ',' << t.truncated;
            }
            csv << '\n';
        }
    };
    size_t ix = 0;
    auto time = [&] {
        return ix == s.events.size() ? frames : int(std::lround(s.events[ix].seconds * rate));
    };
    float data[chunk * 2];
    for (int i = 0; i < frames;) {
        while (ix < s.events.size() && time() <= i) {
            const auto &e = s.events[ix];
            if (e.type == 1) {
                checkTrace(note != s.notation->notes.end() && note->eventIndex == ix && note->pitch == e.a &&
                           note->velocity == e.b && note->on == e.seconds && time() == i);
                collect(e.a);
                pending[e.a] = &*note++;
                ++strikes[e.a];
                stopped.stopCourse(e.a);
                stopped.noteOn(e.a, e.b);
                live.noteOn(e.a, e.b);
            } else {
                for (auto *p : {&live, &stopped})
                    if (e.type == 0) p->noteOff(e.a);
                    else p->control(e.a, e.b);
            }
            ++ix;
        }
        int n = std::min({chunk, frames - i, time() - i});
        stopped.render(data, n);
        live.render(data, n);
        constexpr int fade = rate / 4;
        for (int j = std::max(0, frames - i - fade); j < n; ++j) {
            float a = float(frames - 1 - i - j) / fade;
            data[2 * j] *= a;
            data[2 * j + 1] *= a;
        }
        wav.samples(data, n);
        i += n;
    }
    for (int k = 21; k <= 108; ++k) collect(k);
    checkTrace(ix == s.events.size() && note == s.notation->notes.end() && s.notation->notes.size() == 6532);
    csv.close();
    wav.finish();
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
