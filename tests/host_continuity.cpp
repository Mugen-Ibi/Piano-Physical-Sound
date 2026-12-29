// Compile the actual callback in this test only. No WASAPI endpoint,
// worker thread, wall clock scheduling or public offline device API.
#include "../applications/windows/host.cpp"

namespace piano {
void expect(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

struct HostTest {
    Host host;
    explicit HostTest(int rate) {
        auto& s = *host.state;
        s.info.rate = rate;
        s.instrument = std::make_unique<Piano>(rate);
        s.alive = true;
    }
    std::vector<float> process(int frames) {
        std::vector<float> audio(2 * frames);
        host.state->synthesize(audio.data(), frames);
        return audio;
    }
    Mechanism action() const {
        Mechanism result;
        host.state->instrument->inspect(result);
        return result;
    }
};

Score passage() {
    return {{{0., 2, 67, 100}, {0., 1, 43, 89}, {.02, 2, 66, 127}, {.04, 0, 43, 0},
             {.05, 2, 67, 0}, {.06, 2, 64, 118}, {.07, 1, 60, 83}, {.08, 1, 72, 91},
             {.10, 0, 72, 0}, {.30, 0, 60, 0}, {.35, 2, 66, 0}, {.45, 2, 64, 0},
             {.60, 1, 46, 92}, {.7, 0, 46, 0}}, .7};
}

void continuous(int rate, int at) {
    const auto score = passage();
    HostTest reference(rate), test(rate);
    auto& host = test.host;
    reference.host.play(score);
    host.play(score);
    const auto before = test.process(at);
    expect(before == reference.process(at), "uninterrupted prefix");
    const auto initial = test.action();
    const auto position = host.position();
    host.pause();
    const auto edge = test.process(1);
    expect(edge[0] == before[before.size() - 2] && edge[1] == before.back(), "pause edge");
    test.process(rate / 250);
    host.receiveMidi(0x80 | (60 << 8)); // unmatched live release
    const auto silence = test.process(rate / 2);
    expect(std::all_of(silence.begin(), silence.end(), [](float x) { return x == 0; }), "pause silence");
    const auto held = test.action();
    expect(host.paused() && !host.playing() && host.position() == position &&
               held.frame == initial.frame && held.generation == initial.generation &&
               held.rail == initial.rail && held.soft == initial.soft, "frozen clock and pedals");
    if (at == rate / 5)
        expect(held.courses[43 - 21].latched && held.courses[60 - 21].held &&
                   !held.courses[72 - 21].held && held.courses[72 - 21].vibration > 0 &&
                   host.stats().sustain == 118 && host.stats().sostenuto == 127, "three different holds");
    host.resume();
    int total = 0;
    float peak = 0;
    for (int block : {1, 71, 127, 59, 343, 113, rate / 4}) {
        auto audio = test.process(block);
        auto control = reference.process(block);
        if (!total) expect(!audio[0] && !audio[1], "resume edge");
        for (int i = 0; i < block * 2; ++i) {
            if (total + i / 2 >= rate / 250) {
                expect(std::memcmp(&audio[i], &control[i], sizeof(float)) == 0, "waveform after ramp");
                peak = std::max(peak, std::abs(audio[i]));
            } else
                expect(std::abs(audio[i]) <= std::abs(control[i]), "bounded fade-in");
        }
        total += block;
        const auto actual = test.action(), wanted = reference.action();
        expect(host.playing() && !host.paused() && host.position() == reference.host.position() &&
                   actual.frame == wanted.frame && actual.generation == wanted.generation, "resume clock");
        for (int k = 0; k < 88; ++k) {
            const auto &a = actual.courses[k], &b = wanted.courses[k];
            expect(a.strike == b.strike && a.elapsed == b.elapsed && a.impact == b.impact &&
                       a.vibration == b.vibration && a.lift == b.lift && a.latched == b.latched, "no restrike");
        }
    }
    expect(peak > 1.e-7f, "nontrivial reference tail");
    std::printf("%d Hz pause=%d matched=%d stereo frames peak=%g\n", rate, at, total - rate / 250, peak);
}

void commands() {
    HostTest test(48000);
    auto& host = test.host;
    auto score = std::make_shared<Score>(passage());
    std::weak_ptr<const Score> old = score;
    host.playSnapshot(std::move(score));
    test.process(9600);
    host.pause();
    host.resume();
    test.process(48);
    expect(test.action().frame == 9648 && !old.expired(), "coalesced pair");
    for (int i = 0; i < 16; ++i) {
        host.pause();
        host.resume();
    }
    bool rejected = false;
    try {
        host.pause();
    } catch (const std::runtime_error&) {
        rejected = true;
    }
    test.process(48);
    expect(rejected && host.playing() && !host.paused() && !old.expired(), "queue full retains score");
    host.pause();
    test.process(500);
    host.note(61, 88);
    host.receiveMidi(0x90 | (72 << 8) | (92 << 16));
    host.receiveMidi(0xb0 | (64 << 8) | (87 << 16));
    test.process(2400);
    auto keys = host.stats();
    expect(!keys.keys[60] && keys.keys[61] == 88 && keys.keys[72] == 92 &&
               keys.sustain == 87 && !keys.sostenuto && !test.action().courses[43 - 21].strike,
           "live takeover without stale sustain");
    host.resume();
    test.process(48);
    keys = host.stats();
    expect(!old.expired() && keys.keys[60] == 83 && keys.keys[61] && keys.keys[72] && keys.sustain == 118,
           "seek fallback preserves live keys");
    host.pause();
    test.process(100);
    keys = host.stats();
    expect(!keys.keys[60] && keys.keys[61] && keys.keys[72] && keys.sustain == 87, "live input never frozen");
    host.note(61, 0);
    host.receiveMidi(0xb0 | (123 << 8));
    test.process(100);
    host.resume();
    test.process(200);
    host.pause();
    test.process(200);
    auto replacement = std::make_shared<Score>(Score{{{.3, 1, 84, 78}, {.4, 0, 84, 0}}, .4});
    host.playSnapshot(replacement, .1);
    host.pause();
    expect(host.position() == .1, "pending seek position");
    test.process(200);
    host.resume();
    const auto clean = test.process(512);
    expect(std::all_of(clean.begin(), clean.end(), [](float x) { return x == 0; }) &&
               !host.stats().lastVelocity && host.position() > .1, "no previous score");
    host.playSnapshot(replacement, .32);
    test.process(100);
    expect(old.expired() && host.stats().keys[84], "release older snapshots");
    host.playSnapshot(replacement, .1);
    host.pause();
    host.resume();
    test.process(100);
    expect(host.position() < .11 && !host.stats().keys[84], "same snapshot, new seek");
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.pause();
    test.process(100);
    host.halt();
    host.resume();
    test.process(100);
    expect(!host.paused() && !host.playing() && !host.stats().keys[84], "halt discards pause");
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.halt();
    host.note(55, 87);
    test.process(100);
    expect(host.stats().keys[55] && !test.action().courses[84 - 21].strike, "same-buffer edit preview");
    host.note(55, 0);
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.pause();
    host.panic();
    host.resume();
    test.process(100);
    expect(!host.stats().lastVelocity && !host.playing(), "panic cancels pause");
    host.playSnapshot(replacement, .32);
    test.process(100);
    host.pause();
    test.process(100);
    for (int i = 0; i < 513; ++i) host.note(60, 80);
    test.process(100);
    expect(host.stats().drops && !host.stats().lastVelocity && !host.stats().keys[60], "overflow recovery");
    host.resume();
    test.process(100);
    expect(host.stats().keys[84] && !host.stats().keys[60], "overflow discarded previous instrument");
}
} // namespace piano

int main() try {
    for (int rate : {44100, 48000, 96000})
        for (int frame : {rate / 5, rate * 3 / 5, rate * 4 / 5}) piano::continuous(rate, frame);
    piano::commands();
    return 0;
} catch (const std::exception& e) {
    std::fprintf(stderr, "%s\n", e.what());
    return 1;
}
