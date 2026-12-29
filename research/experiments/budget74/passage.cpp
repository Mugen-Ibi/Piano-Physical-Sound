// Offline, C++ API. No host, display or device. Inspect after each completed passage.
#define NOMINMAX
#include <windows.h>
#include <atelier/piano.h>
#include <score/score.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <vector>

static ULONG64 cycles() {
    ULONG64 n{};
    if (!QueryThreadCycleTime(GetCurrentThread(), &n)) throw std::runtime_error("cycles");
    return n;
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    FILE *pcm{}, *traces{};
    if (fopen_s(&pcm, argv[1], "wb") || fopen_s(&traces, argv[2], "wb")) return 3;
    for (int test : {0, 1, 2}) {
        const int rate = test == 2 ? 96000 : 48000, frames = test == 2 ? 65536 : 192000;
        std::vector<piano::Event> ev;
        if (test < 2) ev = piano::loadScore(test ? "examples/spindle.piano" : "examples/prism.piano").events;
        else for (int n=0; n<16; ++n) {
            for (int key : {29, 31, 35, 40, 49, 52, 57, 60, 64, 69, 74, 80}) {
                double t = n*4096. / rate;
                ev.push_back({t, 2, 67, n%4 ? 25+(key*7+n*13)%103 : 0});
                ev.push_back({t, 1, key, 20+(key*17+n*43)%108});
            }
            for (int key : {29, 31, 35, 40, 49, 52, 57, 60, 64, 69, 74, 80})
                ev.push_back({(n*4096.+2048)/rate, 0, key, 0});
        }
        piano::Piano model(rate, piano::Backend::AVX2);
        std::vector<float> ref(frames*2), out(frames*2);
        for (int i=0; i<8; ++i) {
            bool trace = i%4 == 1 || i%4 == 2;
            model.reset();
            model.observeContacts(trace);
            size_t j = 0;
            const auto start = cycles();
            for (int p=0; p<frames;) {
                int end = p+64;
                while (j<ev.size() && std::llround(ev[j].seconds*rate) < end) {
                    const auto &e = ev[j++];
                    int when = int(std::llround(e.seconds*rate));
                    if (when > p) model.render(out.data()+2*p, when-p);
                    p = std::max(when,p);
                    if (e.type == 2) model.control(e.a,e.b);
                    else if (e.type == 1) model.noteOn(e.a,e.b);
                    else model.noteOff(e.a);
                }
                model.render(out.data()+2*p,end-p);
                p = end;
            }
            auto elapsed = cycles()-start;
            if (!i) {
                ref = out;
                for (float x : ref) if (!std::isfinite(x)) return 4;
                if (std::fwrite(ref.data(),sizeof(float),ref.size(),pcm)!=ref.size()) return 5;
            } else if (std::memcmp(ref.data(), out.data(), out.size()*sizeof(float))) return 6;
            unsigned count = 0;
            for (int k=21; k<=108; ++k) {
                piano::HammerTrace h{};
                if (model.inspectContact(k,h)) {
                    ++count;
                    // Padding and unused tail samples are outside the public trace.
                    auto emit = [traces](const auto &value) {
                        if (std::fwrite(&value,sizeof value,1,traces)!=1) throw std::runtime_error("trace");
                    };
                    emit(h.midi); emit(h.rate); emit(h.count); emit(h.strike); emit(h.delay);
                    emit(h.peak); emit(h.impulse); emit(h.duration); emit(h.complete); emit(h.truncated);
                    for (int j=0; j<h.count; ++j) emit(h.force[j]);
                }
            }
            if (bool(count)!=trace) return 8;
            std::printf("%d,%d,%d,%d,%u,%llu\n",test,frames,i,int(trace),count,elapsed);
        }
    }
    return std::fclose(pcm) || std::fclose(traces);
}
