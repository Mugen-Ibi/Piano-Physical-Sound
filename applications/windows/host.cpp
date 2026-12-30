#include "windows/host.h"
#include "transport.h"
#include "observation.h"
#include <windows.h>
#include <avrt.h>
#include <audioclient.h>
#include <mmdeviceapi.h>
#include <mmsystem.h>
#include <functiondiscoverykeys_devpkey.h>
#include <wrl/client.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <future>
#include <stdexcept>
#include <thread>
#include <utility>
#include <xmmintrin.h>

namespace piano {
namespace {
using Microsoft::WRL::ComPtr;
using u64 = std::uint64_t;
static_assert(std::atomic<u64>::is_always_lock_free && std::atomic<double>::is_always_lock_free);

void check(HRESULT hr, const char* operation) {
    if (SUCCEEDED(hr)) return;
    char code[24];
    std::snprintf(code, sizeof(code), " (0x%08lX)", static_cast<unsigned long>(hr));
    throw std::runtime_error(std::string(operation) + code);
}

struct Apartment {
    HRESULT hr;
    explicit Apartment(DWORD mode) : hr(CoInitializeEx(nullptr, mode)) {
        if (hr != RPC_E_CHANGED_MODE) check(hr, "COM");
    }
    ~Apartment() {
        if (SUCCEEDED(hr)) CoUninitialize();
    }
};

ComPtr<IMMDeviceEnumerator> enumerator() {
    ComPtr<IMMDeviceEnumerator> list;
    check(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&list)),
          "WASAPI enumeration");
    return list;
}

struct Signal {
    HANDLE handle = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    Signal() {
        if (!handle) throw std::runtime_error("CreateEvent");
    }
    ~Signal() { CloseHandle(handle); }
};

struct Priority {
    DWORD task{};
    HANDLE handle = AvSetMmThreadCharacteristicsW(L"Pro Audio", &task);
    ~Priority() {
        if (handle) AvRevertMmThreadCharacteristics(handle);
    }
};

u64 ticks() noexcept {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}

using namespace host_detail;

enum Source { Local, Midi, Song, Sources };
struct Message {
    Action action{};
    int a{}, b{};
    u64 time{};
    Params params{};
    int channel{-1}; // -1 for the whole port on disconnect
    std::uint8_t off{}; // b remains zero on key-up, including a measured 0x8n.
};

void CALLBACK midiProc(HMIDIIN, UINT message, DWORD_PTR target, DWORD_PTR data, DWORD_PTR) {
    if (message == MIM_DATA || message == MIM_MOREDATA)
        reinterpret_cast<Host*>(target)->receiveMidi(static_cast<std::uint32_t>(data));
}

struct Stream {
    Signal ready;
    ComPtr<IAudioClient3> client;
    ComPtr<IAudioRenderClient> writer;
    UINT32 rate{}, channels{}, period{}, frames{};
    REFERENCE_TIME latency{};
    bool fast{};
    Stream(const std::wstring& id, bool lowLatency) {
        auto list = enumerator();
        ComPtr<IMMDevice> device;
        check(id.empty() ? list->GetDefaultAudioEndpoint(eRender, eConsole, &device)
                         : list->GetDevice(id.c_str(), &device),
              "出力デバイスを選択できません");
        auto activate = [&] {
            client.Reset();
            check(device->Activate(__uuidof(IAudioClient3), CLSCTX_INPROC_SERVER, nullptr,
                                   reinterpret_cast<void**>(client.GetAddressOf())),
                  "IAudioClient3");
        };
        activate();
        WAVEFORMATEX* raw = nullptr;
        check(client->GetMixFormat(&raw), "GetMixFormat");
        std::unique_ptr<WAVEFORMATEX, decltype(&CoTaskMemFree)> mix(raw, CoTaskMemFree);
        const auto* ext = reinterpret_cast<const WAVEFORMATEXTENSIBLE*>(raw);
        bool native = raw->wBitsPerSample == 32 &&
                      (raw->wFormatTag == WAVE_FORMAT_IEEE_FLOAT ||
                       (raw->wFormatTag == WAVE_FORMAT_EXTENSIBLE && raw->cbSize >= 22 &&
                        ext->SubFormat == KSDATAFORMAT_SUBTYPE_IEEE_FLOAT)) &&
                      raw->nSamplesPerSec >= 44100 && raw->nSamplesPerSec <= 96000 && raw->nChannels >= 1 &&
                      raw->nChannels <= 32 && raw->nBlockAlign == raw->nChannels * 4;
        WAVEFORMATEX fallback{WAVE_FORMAT_IEEE_FLOAT, 2, 48000, 48000 * 8, 8, 32, 0};
        auto* format = native ? raw : &fallback;
        rate = format->nSamplesPerSec;
        channels = format->nChannels;
        const DWORD event = AUDCLNT_STREAMFLAGS_EVENTCALLBACK;
        if (lowLatency && native) {
            UINT32 def{}, base{}, minimum{}, maximum{};
            if (SUCCEEDED(client->GetSharedModeEnginePeriod(format, &def, &base, &minimum, &maximum)) && base &&
                maximum >= minimum && minimum) {
                // Prefer ~4 ms. Going below that costs substantial wakeup headroom.
                period = std::clamp(((rate / 250 + base - 1) / base) * base, minimum, maximum);
                fast = SUCCEEDED(client->InitializeSharedAudioStream(event, period, format, nullptr));
                if (!fast) activate(); // never reuse a partially initialized client
            }
        }
        if (!fast) {
            DWORD flags = event;
            if (!native) flags |= AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
            check(client->Initialize(AUDCLNT_SHAREMODE_SHARED, flags, 0, 0, format, nullptr),
                  "WASAPI を初期化できません");
            REFERENCE_TIME def{};
            check(client->GetDevicePeriod(&def, nullptr), "GetDevicePeriod");
            period = static_cast<UINT32>(std::llround(def * rate * 1e-7));
        }
        check(client->SetEventHandle(ready.handle), "SetEventHandle");
        check(client->GetBufferSize(&frames), "GetBufferSize");
        if (frames < 1 || frames > rate * 2 || !period) throw std::runtime_error("Invalid device buffer");
        check(client->GetService(IID_PPV_ARGS(&writer)), "IAudioRenderClient");
        client->GetStreamLatency(&latency);
    }
};
} // namespace

namespace host_detail {
// Only the transport ring crosses into the audio callback. The same
// allocation carries the retired piano back to the control thread.
struct PreparedStart {
    std::unique_ptr<Piano> piano;
    std::array<int, 128> keys{}, controls{};
    std::array<bool, 128> restored{};
    std::uint64_t next{}, frame{}, input{};
    int lastStrike{};
    unsigned observer{};
};
} // namespace host_detail

struct Host::State {
    Signal quit;
    std::thread worker;
    HMIDIIN midiHandle{};
    std::atomic<bool> alive{}, overflow{}, active{};
    std::atomic<bool> preserveTiming{};
    std::atomic<bool> midiRelease{};
    std::atomic<double> midiOffsetMs{};
    std::atomic<u64> ended{}; // Last finished or interrupted take, even on a pending pause.
    std::atomic<u64> seen{}, silentSignal{}, count{}, late{}, gaps{}, drops{}, inputCount{}, empty{}, nonFinite{}, limited{},
        total{};
    std::atomic<double> cursor{}, load{}, maxLoad{}, average{}, waitMs{}, maxWait{}, queued{};
    std::atomic<float> peak{}, left{}, right{};
    std::array<std::atomic<int>, 128> down{}, pedals{};
    std::atomic<int> lastStrike{}; // Publish pitch and velocity as a single coherent pair.
    std::string lastError;
    HostStats info{};
    static constexpr unsigned inputLimit = 512;
    Ring<Message, inputLimit> ui, midi;
    TransportQueue transport;
    PlaybackRequest request;
    Observation observation;
    std::atomic<int> watch{};
    // Control thread only. Never increment or release references in synthesis.
    std::vector<std::pair<u64, std::shared_ptr<const Score>>> snapshots;
    struct PickupJob {
        std::shared_ptr<const Score> score;
        PlaybackStart target;
        int rate{};
        unsigned observer{};
        Params settings;
        u64 input{}, drops{}, invalid{};
        std::atomic<bool> cancelled{};
        std::future<std::unique_ptr<PreparedStart>> result;
    };
    // One worker, one replaceable destination and at most one exchange
    // awaiting acknowledgement. Cancelling never waits in an input handler.
    std::unique_ptr<PickupJob> loading, replacement;
    std::unique_ptr<PreparedStart> exchange;
    u64 sent{};
    Pickup notice{};
    std::atomic<u64> interrupted{};
    std::atomic<u64> midiAttacks{}; // WinMM producer. A short live tap also wins.

    static std::unique_ptr<PreparedStart> prerender(PickupJob* job);
    void launch(std::unique_ptr<PickupJob> job) {
        job->result = std::async(std::launch::async, &State::prerender, job.get());
        loading = std::move(job);
    }
    bool preparing() const noexcept {
        return replacement || (loading && !loading->cancelled.load(std::memory_order_relaxed));
    }
    void cancelPickup(Pickup why = Pickup::Cancelled) noexcept {
        if (preparing() || (why == Pickup::Cancelled && notice == Pickup::Interrupted)) notice = why;
        if (loading) loading->cancelled.store(true, std::memory_order_relaxed);
        replacement.reset();
    }

    // Below here: audio thread only during playback.
    std::unique_ptr<Piano> instrument;
    unsigned observer{};
    std::uint32_t epoch{};
    const Score* song{};
    u64 next{}, frame{}, entrance{}, inputSamples{};
    u64 take{}; // Also identifies a mixed tail after releasing the score for live input.
    bool frozen{};
    // Output only. Never feed the transition back into the strings or room.
    struct Transition {
        float last[2]{}, from[2]{};
        unsigned length{}, index{};
        void begin(int rate) {
            length = rate / 250; // 4 ms, independent of callback boundaries
            index = 0;
            from[0] = last[0];
            from[1] = last[1];
        }
        void apply(float* samples, unsigned frames) {
            if (!frames) return;
            for (unsigned i = 0; i < frames && index < length; ++i, ++index) {
                const float t = float(index) / length;
                const float mix = t * t * (3 - 2 * t);
                for (unsigned ch = 0; ch < 2; ++ch) {
                    auto& sample = samples[2 * i + ch];
                    sample = (1 - mix) * from[ch] + mix * sample;
                }
            }
            last[0] = samples[2 * frames - 2];
            last[1] = samples[2 * frames - 1];
        }
    } transition;
    double secondsPerTick{}, inputSum{};
    std::array<std::array<int, 128>, Sources> keys{}, controls{};
    // The latest blow on each course can still be inspected after key-up.
    std::array<bool, 128> restoredStrike{};
    // One piano, but each Note On owns a matching release on its channel.
    // Only the audio thread modifies these counts, including after a panic.
    std::array<std::array<std::uint16_t, 16>, 128> midiHeld{};
    std::array<int, 4> pedalChannel{};
    // Only timestamped MIDI notes and pedals need staging. Never retain a
    // Message (including Params) or a ring slot across a render call.
    struct TimedMidi {
        UINT32 offset;
        std::uint8_t a, b, channel;
        bool pedal;
        std::uint8_t off;
    };
    std::array<TimedMidi, inputLimit> scheduled;
    unsigned scheduledCount{};
    u64 midiSamples{}, midiOffsets{};

    void dropped() noexcept {
        ++drops;
        overflow = true;
    }
    void send(Message msg) {
        if (alive && !ui.send(msg)) dropped();
    }
    void command(Transport t) {
        cancelPickup();
        if (!alive) throw std::runtime_error("オーディオ出力が停止しています");
        if (t.action == Panic) t.discard = {ui.published(), midi.published()};
        // Reserve one slot for Esc. A full queue already ends in Panic.
        if (!request.send(transport, t)) {
            if (t.action == Panic) {
                // A second emergency stop with no room for a newer mark.
                overflow = true;
                return;
            }
            throw std::runtime_error("再生操作が混み合っています");
        }
        // Pause and Resume also use the previous snapshot. Keep its lifetime
        // tied to the newest successful request, including coalesced batches.
        if ((t.action == Pause || t.action == Resume) && !snapshots.empty() &&
            snapshots.back().first == t.generation - 1)
            snapshots.back().first = t.generation;
    }
    void submit(std::shared_ptr<const Score> score, PlaybackStart start, PreparedStart* ready = nullptr) {
        // Retain the acknowledged generation and every queued successor.
        const auto ack = seen.load(std::memory_order_acquire);
        std::erase_if(snapshots, [ack](const auto& item) { return item.first < ack; });
        snapshots.emplace_back(request.generation + 1, std::move(score));
        try {
            Transport t{Begin, start};
            t.prepared = ready;
            command(t);
        } catch (...) {
            snapshots.pop_back();
            throw;
        }
    }

    void key(Source source, int n, int v, bool restored = false, int off = 0) {
        if (n < 21 || n > 108) return;
        keys[source][n] = v;
        int held = std::max({keys[Local][n], keys[Midi][n], keys[Song][n]});
        down[n].store(held, std::memory_order_relaxed);
        if (v) {
            // F4 may have opened just after this block began but before
            // the command queue supplied the first live note.
            syncObservation();
            restoredStrike[n] = restored;
            lastStrike.store(n * 128 + v, std::memory_order_relaxed);
            instrument->noteOn(n, v);
        } else if (!held)
            instrument->releaseKey(n, off);
    }
    void pedal(Source source, int n, int v) {
        if (n != 64 && n != 66 && n != 67) return;
        controls[source][n] = v;
        int amount = std::max({controls[Local][n], controls[Midi][n], controls[Song][n]});
        if (amount != pedals[n].load(std::memory_order_relaxed)) {
            pedals[n].store(amount, std::memory_order_relaxed);
            instrument->control(n, amount);
        }
    }
    void midiOff(int channel, int n, bool all, int off = 0) {
        auto& channels = midiHeld[n];
        auto& held = channels[channel];
        if (!held) return;
        held = all ? 0 : held - 1;
        if (std::none_of(channels.begin(), channels.end(), [](auto v) { return v != 0; }))
            key(Midi, n, 0, false, off);
    }
    void midiKey(int channel, int n, int velocity, int off) {
        if (n < 21 || n > 108) return;
        if (!velocity) return midiOff(channel, n, false, off);
        auto& held = midiHeld[n][channel];
        if (held == UINT16_MAX) {
            dropped(); // malformed stream, recover as for a lost message
            return;
        }
        ++held;
        // Match the SMF reader's release/attack pair without publishing an
        // intermediate key-up or lifting a key also held by another source.
        if (keys[Midi][n] && !keys[Local][n] && !keys[Song][n]) instrument->noteOff(n);
        key(Midi, n, velocity);
    }
    void resetPedals(Source source, int channel = -1) {
        for (int n : {64, 66, 67})
            if (channel < 0 || pedalChannel[n - 64] == channel) pedal(source, n, 0);
    }
    void release(Source source, int channel = -1) {
        resetPedals(source, channel);
        if (source == Midi && channel >= 0) {
            for (int n = 21; n <= 108; ++n) midiOff(channel, n, true);
            return;
        }
        if (source == Midi) midiHeld = {};
        for (int n = 21; n <= 108; ++n)
            if (keys[source][n]) key(source, n, 0);
    }
    void clearKeys() {
        lastStrike.store(0, std::memory_order_relaxed);
        for (auto& k : down) k = 0;
        for (auto& c : pedals) c = 0;
        keys = {};
        controls = {};
        restoredStrike = {};
        midiHeld = {};
        pedalChannel = {};
    }
    bool liveInput() const {
        for (auto source : {Local, Midi}) {
            for (int cc : {64, 66, 67})
                if (controls[source][cc]) return true;
            for (int note = 21; note <= 108; ++note)
                if (keys[source][note]) return true;
        }
        return false;
    }
    void reset(bool smooth = false) {
        frozen = false;
        take = 0;
        if (smooth)
            transition.begin(info.rate);
        else
            transition = {};
        ++epoch;
        instrument->reset();
        clearKeys();
        song = nullptr;
        active = false;
    }

    void midiPedal(int channel, int n, int value) {
        // A shared pedal belongs to its most recent writer for channel release.
        if (n >= 64 && n <= 67) pedalChannel[n - 64] = channel;
        pedal(Midi, n, value);
    }
    void midiGesture(const TimedMidi& e) {
        if (e.pedal) midiPedal(e.channel, e.a, e.b);
        else midiKey(e.channel, e.a, e.b, e.off);
    }
    bool scheduleMidi(const Message& m, UINT32 frames, u64 start) {
        if (!m.time || (m.action != Note && m.action != Pedal)) return false;
        // Keep enough headroom for the entire batch. A saturated hold
        // must trigger recovery before rendering even the first sample.
        if (m.action == Note && m.b && midiHeld[m.a][m.channel] > UINT16_MAX - inputLimit) return false;
        // Anchor to the end of this write, not the nominal period or the
        // first message. Clamp before conversion and preserve FIFO order.
        const auto age = start > m.time ? start - m.time : 0;
        const double phase = frames - age * secondsPerTick * info.rate;
        const double low = scheduledCount ? scheduled[scheduledCount - 1].offset : 0;
        const auto offset = static_cast<UINT32>(std::clamp(phase + .5, low, double(frames - 1)));
        scheduled[scheduledCount++] = {offset, static_cast<std::uint8_t>(m.a), static_cast<std::uint8_t>(m.b),
                                       static_cast<std::uint8_t>(m.channel), m.action == Pedal, m.off};
        return true;
    }

    void applyInputs(UINT32 frames, u64 callbackStart) {
        // Snapshot gestures first. If a panic misses this batch, gestures
        // posted after that panic must wait for the next batch as well.
        unsigned localCount = ui.pending(), midiCount = midi.pending();
        Transport t;
        bool panic{};
        bool requested = readTransport(transport, t, panic);
        if (panic) {
            auto discard = [this](auto& queue, unsigned mark, unsigned& count) {
                const auto old = queue.upTo(mark);
                count -= std::min(count, old);
                Message msg;
                for (unsigned i = 0; i < old && queue.read(msg); ++i)
                    if (msg.action == SetParams) instrument->setParams(msg.params);
            };
            discard(ui, t.discard.local, localCount);
            discard(midi, t.discard.midi, midiCount);
            reset();
        }
        const bool enabled = preserveTiming.load(std::memory_order_relaxed);
        bool timed = enabled && frames && callbackStart && !requested && !frozen;
        unsigned gestures = 0;
        scheduledCount = 0;
        // A pause (or a rapid pause/resume) posted while rendering the
        // terminal block must not resurrect its old cursor or held notes.
        if (requested && !panic && (t.action == Pause || t.action == Resume) && ended == t.take) {
            seen = t.generation;
            requested = false;
        }
        // A preview note can arrive in the same buffer as halt/edit. Detach
        // the old score before the first such gesture, not after its attack.
        bool detach = requested && !panic && take && t.action != Resume && !liveInput();
        bool touched = false;
        // Snapshot one message per producer and merge the bounded batches
        // by receipt time. A local and a MIDI release of the same key can
        // now carry different velocities. Keep FIFO order within a port,
        // local first on ties. Never consult new arrivals after the snapshot.
        Message local, external;
        auto useImmediate = [&] {
            for (unsigned i = 0; i < scheduledCount; ++i) midiGesture(scheduled[i]);
            scheduledCount = 0;
            timed = false;
        };
        if (localCount && !ui.read(local)) localCount = 0;
        if (midiCount && !midi.read(external)) midiCount = 0;
        while (localCount || midiCount) {
            const Source source = !localCount || (midiCount && external.time < local.time) ? Midi : Local;
            auto& pending = source == Midi ? midiCount : localCount;
            auto& queue = source == Midi ? midi : ui;
            auto& head = source == Midi ? external : local;
            const Message m = head;
            if (--pending && !queue.read(head)) pending = 0;
            const bool gesture = m.time && (m.action == Note || m.action == Pedal);
            if (gesture) {
                const auto now = ticks();
                double ms = (now > m.time ? now - m.time : 0) * secondsPerTick * 1e3;
                maxWait = std::max(ms, maxWait.load());
                inputSum += ms;
                waitMs = inputSum / static_cast<double>(++inputSamples);
                inputCount = inputSamples;
            }
            if ((frozen || detach) && m.action != SetParams && m.action != Panic) {
                // No live key or pedal was held at freeze time. Ignore
                // stray releases. A real gesture takes over a clean piano.
                if (!m.b || (m.action == Note && (m.a < 21 || m.a > 108)) ||
                    (m.action == Pedal && m.a != 64 && m.a != 66 && m.a != 67))
                    continue;
                reset(true);
                detach = false;
            }
            // Mixed gestures are immediate. Flush any earlier MIDI notes
            // before this local gesture, not after it at their old offsets.
            if (source == Local && m.action != SetParams) useImmediate();
            if (source == Midi && enabled) {
                if (m.action == Note && (m.a < 21 || m.a > 108)) continue;
                if (gesture) ++gestures;
                if (timed) {
                    if (scheduleMidi(m, frames, callbackStart)) continue;
                    useImmediate();
                }
            }
            switch (m.action) {
            case Note:
                touched |= m.b > 0 && m.a >= 21 && m.a <= 108;
                if (source == Midi)
                    midiKey(m.channel, m.a, m.b, m.off);
                else
                    key(source, m.a, m.b, false, m.off);
                break;
            case Pedal:
                touched |= m.b > 0 && (m.a == 64 || m.a == 66 || m.a == 67);
                if (source == Midi)
                    midiPedal(m.channel, m.a, m.b);
                else
                    pedal(source, m.a, m.b);
                break;
            case Release:
                release(static_cast<Source>(m.a), m.channel);
                break;
            case ResetPedals:
                resetPedals(source);
                break;
            case SetParams:
                instrument->setParams(m.params);
                break;
            case Panic:
                reset();
                break;
            default:
                break;
            }
        }
        if (requested) {
            const auto& start = t.start;
            const bool same = !panic && song && take == t.take;
            const bool live = liveInput();
            if (same && t.action == Pause && !live) {
                if (!frozen) transition.begin(info.rate);
                frozen = true;
            } else if (same && t.action == Resume) {
                // A fast pause/resume pair can also collapse to a no-op.
                if (frozen) transition.begin(info.rate);
                frozen = false;
            } else if (t.prepared) {
                // A complete MIDI tap can be consumed by the previous callback
                // between pollPickup's last input check and queue publication.
                if (live || touched || midiAttacks.load(std::memory_order_relaxed) != t.prepared->input) {
                    release(Song);
                    song = nullptr;
                    take = 0;
                    frozen = false;
                    cursor = start.offset;
                    interrupted = t.take;
                    ended = t.take;
                } else {
                    enter(t);
                }
            } else {
                if (!panic && !live && (take || t.action == Resume))
                    reset(true);
                else
                    release(Song);
                song = t.action == Pause ? nullptr : start.score;
                if (t.action == Pause && !same) cursor = start.offset;
                if (song) begin(t);
            }
            active = song && !frozen;
            seen = t.generation;
        }
        if (overflow.exchange(false)) {
            midi.clear();
            ui.clear();
            scheduledCount = gestures = 0;
            reset();
        }
        if (enabled && gestures) {
            midiSamples += gestures;
            for (unsigned i = 0; i < scheduledCount; ++i) midiOffsets += scheduled[i].offset;
            midiOffsetMs = 1000. * midiOffsets / midiSamples / info.rate;
        } else if (!enabled && midiSamples) {
            midiOffsets = midiSamples = 0;
            midiOffsetMs = 0;
        }
    }
    void enter(const Transport& t) {
        auto& ready = *t.prepared;
        transition.begin(info.rate);
        // Let the short transition finish *before* a possible attack on
        // the requested frame. A start in the first 4 ms may have less
        // lead-in. Never cut off a previous nonzero sample in that case.
        entrance = static_cast<u64>(std::llround(t.start.offset * info.rate));
        if (transition.from[0] == 0 && transition.from[1] == 0)
            transition.length = static_cast<unsigned>(entrance - ready.frame);
        ++epoch;
        const auto current = instrument->params();
        instrument.swap(ready.piano);
        instrument->setParams(current); // A slider may have moved since publication.
        observer = ready.observer;
        syncObservation();
        clearKeys();
        keys[Song] = ready.keys;
        controls[Song] = ready.controls;
        restoredStrike = ready.restored;
        for (int n = 21; n <= 108; ++n) down[n].store(ready.keys[n], std::memory_order_relaxed);
        for (int n : {64, 66, 67}) pedals[n].store(ready.controls[n], std::memory_order_relaxed);
        lastStrike.store(ready.lastStrike, std::memory_order_relaxed);
        song = t.start.score;
        take = t.take;
        frozen = t.action == Pause;
        frame = ready.frame;
        cursor = t.start.offset;
        next = ready.next;
    }
    void begin(const Transport& t) {
        take = t.take;
        entrance = 0;
        const auto& start = t.start;
        frame = static_cast<u64>(std::llround(start.offset * info.rate));
        cursor = start.offset;
        next = start.index;
        pedal(Song, 64, start.cc[64]);
        // Una corda affects the strike only. Restore each key with the
        // depth it had at onset, including any live override now held.
        auto restore = [&](int n) {
            pedal(Song, 67, start.attackSoft[n]);
            key(Song, n, start.keys[n], true);
        };
        // Rebuild the sostenuto edge before notes played after that edge.
        // Released notes are never re-attacked just to reconstruct a tail.
        for (int n = 21; n <= 108; ++n)
            if (start.keys[n] && start.captured[n]) restore(n);
        pedal(Song, 66, start.cc[66]);
        for (int n = 21; n <= 108; ++n)
            if (start.keys[n] && !start.captured[n]) restore(n);
        pedal(Song, 67, start.cc[67]);
    }
    void syncObservation() noexcept {
        const auto token = observation.token();
        if (token != observer) {
            instrument->observeContacts(false);
            if (token & 1) instrument->observeContacts(true);
            observer = token;
        }
    }
    void synthesize(float* out, UINT32 frames, u64 start) {
        syncObservation();
        applyInputs(frames, start);
        if (frozen)
            std::fill_n(out, frames * 2, 0.f);
        else
            render(out, frames);
        transition.apply(out, frames);
    }
    void render(float* out, UINT32 frames) {
        UINT32 offset = 0;
        unsigned input = 0;
        while (frames) {
            UINT32 block = frames;
            if (input < scheduledCount) {
                const auto& e = scheduled[input];
                if (e.offset == offset) {
                    midiGesture(e);
                    ++input;
                    continue;
                }
                block = e.offset - offset;
            }
            if (song && next < song->events.size()) {
                const Event& e = song->events[next];
                auto when = static_cast<u64>(std::llround(e.seconds * info.rate));
                if (when <= frame) {
                    if (e.type == 2)
                        pedal(Song, e.a, e.b);
                    else
                        key(Song, e.a, e.type == 1 ? e.b : 0, frame < entrance, e.type == 0 ? e.b : 0);
                    ++next;
                    continue;
                }
                block = static_cast<UINT32>(std::min<u64>(block, when - frame));
            }
            instrument->render(out, static_cast<int>(block));
            out += block * 2;
            frames -= block;
            offset += block;
            if (song) frame += block;
        }
        if (song) {
            double time = static_cast<double>(frame) / info.rate;
            // A small buffer may contain only the lead-in. Do not select
            // the previous section while joining the requested one.
            if (frame > entrance) cursor = time;
            if (time >= song->duration + 4.) {
                release(Song);
                song = nullptr;
                ended = take;
                active = false;
            }
        }
    }

    void readKeys(KeyboardState& out) const noexcept {
        for (int i = 21; i <= 108; ++i) out.keys[i] = down[i].load(std::memory_order_relaxed);
        out.sustain = pedals[64].load(std::memory_order_relaxed);
        out.sostenuto = pedals[66].load(std::memory_order_relaxed);
        out.soft = pedals[67].load(std::memory_order_relaxed);
        int strike = lastStrike.load(std::memory_order_relaxed);
        out.lastPitch = strike / 128;
        out.lastVelocity = strike % 128;
        out.transport = seen.load(std::memory_order_relaxed);
    }

    void publishObservation() noexcept {
        observation.publish(observer, [&](Mechanism& snapshot, KeyboardState& keyboard, ContactReadout& contacts,
                                           UnisonReadout& unisons, int focus) {
            instrument->inspect(snapshot);
            snapshot.generation = epoch;
            readKeys(keyboard);
            if (int midi = watch.load(std::memory_order_relaxed)) {
                if (instrument->inspectContact(midi, contacts.focus))
                    contacts.focusRestored = restoredStrike[midi];
                if (keyboard.lastPitch && keyboard.lastPitch != midi &&
                    instrument->inspectContact(keyboard.lastPitch, contacts.recent))
                    contacts.recentRestored = restoredStrike[keyboard.lastPitch];
            }
            if (focus) {
                instrument->inspectUnison(focus, unisons.focus);
                if (keyboard.lastPitch && keyboard.lastPitch != focus)
                    instrument->inspectUnison(keyboard.lastPitch, unisons.recent);
            }
        });
    }

    void run(std::promise<void>& ready, const std::wstring& id, bool lowLatency, bool mute) {
        _mm_setcsr(_mm_getcsr() | 0x8040); // FTZ/DAZ, private audio thread
        Apartment com(COINIT_MULTITHREADED);
        Stream stream(id, lowLatency);
        info = {};
        info.rate = static_cast<int>(stream.rate);
        info.channels = static_cast<int>(stream.channels);
        info.latencyMs = stream.latency / 10000.;
        info.period = static_cast<int>(stream.period);
        info.buffer = static_cast<int>(stream.frames);
        info.lowLatency = stream.fast;
        instrument = std::make_unique<Piano>(info.rate);
        observer = 0;
        ++epoch;
        std::vector<float> stereo(2 * stream.frames);
        LARGE_INTEGER frequency;
        QueryPerformanceFrequency(&frequency);
        secondsPerTick = 1. / frequency.QuadPart;
        // Some devices provide more than two periods even in low-latency mode.
        // Leave ~0.8 period queued at wake. Recover full headroom on a late block.
        auto target = stream.fast ? std::min(stream.frames, stream.period * 9 / 5) : stream.frames;
        BYTE* data;
        check(stream.writer->GetBuffer(target, &data), "WASAPI prefill");
        check(stream.writer->ReleaseBuffer(target, AUDCLNT_BUFFERFLAGS_SILENT), "WASAPI prefill");
        Priority priority;
        info.mmcss = priority.handle != nullptr;
        check(stream.client->Start(), "WASAPI start");
        alive = true;
        ready.set_value();
        HANDLE signals[] = {quit.handle, stream.ready.handle};
        u64 last{}, rendered{}, spent{}, paddingSum{};
        while (true) {
            auto result = WaitForMultipleObjects(2, signals, FALSE, 2000);
            if (result == WAIT_OBJECT_0) break;
            if (result != WAIT_OBJECT_0 + 1) throw std::runtime_error("WASAPI タイムアウト");
            UINT32 padding{};
            check(stream.client->GetCurrentPadding(&padding), "WASAPI padding");
            if (padding >= target) continue;
            u64 start = ticks();
            if (last && (start - last) * secondsPerTick > 2.5 * stream.period / stream.rate) {
                ++gaps;
                target = stream.frames;
            }
            if (last && !padding) {
                ++empty;
                target = stream.frames;
            }
            auto frames = target - padding;
            paddingSum += padding;
            queued = 1000. * paddingSum / (count.load() + 1) / stream.rate;
            last = start;
            synthesize(stereo.data(), frames, start);
            check(stream.writer->GetBuffer(frames, &data), "WASAPI GetBuffer");
            auto* output = reinterpret_cast<float*>(data);
            float l = 0, r = 0;
            unsigned hot = 0, invalid = 0;
            for (UINT32 i = 0; i < frames; ++i) {
                float a = stereo[2 * i], b = stereo[2 * i + 1];
                if (!std::isfinite(a) || !std::isfinite(b)) {
                    a = b = 0;
                    ++invalid;
                }
                if (std::max(std::abs(a), std::abs(b)) > .68f) ++hot;
                l = std::max(l, std::abs(a));
                r = std::max(r, std::abs(b));
                if (stream.channels == 1)
                    *output++ = (a + b) * 0.5f;
                else {
                    *output++ = a;
                    *output++ = b;
                    for (UINT32 j = 2; j < stream.channels; ++j) *output++ = 0;
                }
            }
            check(stream.writer->ReleaseBuffer(frames, mute ? AUDCLNT_BUFFERFLAGS_SILENT : 0),
                  "WASAPI ReleaseBuffer");
            if (invalid) {
                nonFinite += invalid;
                reset();
            }
            publishObservation();
            // The decaying UI meters may still show the previous score.
            // Confirm a raw buffer from this command in silent diagnostics.
            if (mute && song && !frozen && std::max(l, r) > 1.e-6f)
                silentSignal.store(seen.load(std::memory_order_relaxed), std::memory_order_release);
            limited += hot;
            auto elapsed = ticks() - start;
            spent += elapsed;
            rendered += frames;
            total = rendered;
            double cost = elapsed * secondsPerTick * stream.rate / frames;
            if (cost > 1) ++late;
            if (cost > .7) target = stream.frames;
            double prev = std::exp(-double(frames) / stream.rate * 5.);
            load = cost + (load.load() - cost) * prev;
            maxLoad = std::max(cost, maxLoad.load());
            average = spent * secondsPerTick * stream.rate / rendered;
            peak = std::max({peak.load(), l, r});
            left = std::max(float(left.load() * prev), l);
            right = std::max(float(right.load() * prev), r);
            ++count;
        }
        stream.client->Stop();
    }
};

std::unique_ptr<PreparedStart> Host::State::prerender(PickupJob* job) {
    // std::async may reuse the worker. Match the private audio thread's
    // denormal policy just for this job, including exceptional exits.
    struct FloatingPoint {
        unsigned saved = _mm_getcsr();
        ~FloatingPoint() { _mm_setcsr(saved); }
    } fp;
    _mm_setcsr(fp.saved | 0x8040);
    auto abandoned = [&] { return job->cancelled.load(std::memory_order_relaxed); };
    if (abandoned()) return {};
    // Reuse the real transport and renderer on an isolated, device-free
    // host. In particular this shares pedal capture order and rounding.
    auto stage = std::make_unique<State>();
    stage->info.rate = job->rate;
    stage->instrument = std::make_unique<Piano>(job->rate);
    stage->instrument->setParams(job->settings);
    stage->instrument->reset();
    stage->observation.enable(job->observer & 1);
    stage->syncObservation();
    stage->song = job->score.get();
    stage->begin({Begin, preparePlayback(*stage->song, std::max(0., job->target.offset - 4.))});
    // Use begin's rounded score frame, including any fractional-frame offset.
    // Keep the mechanism clock local to this instrument and let the noise
    // filters warm up during the existing pre-roll.
    stage->instrument->alignActionNoise(stage->frame);
    const auto mark = static_cast<u64>(std::llround(job->target.offset * job->rate));
    const auto target = mark - std::min<u64>(mark, job->rate / 250);
    float scratch[1024];
    while (stage->frame < target) {
        if (abandoned()) return {};
        const auto n = static_cast<UINT32>(std::min<u64>(512, target - stage->frame));
        stage->render(scratch, n);
        if (!std::all_of(scratch, scratch + 2 * n, [](float v) { return std::isfinite(v); }))
            throw std::runtime_error("余韻の準備中に異常な出力を検出しました");
    }
    auto out = std::make_unique<PreparedStart>();
    out->piano = std::move(stage->instrument);
    out->keys = stage->keys[Song];
    out->controls = stage->controls[Song];
    // Pre-roll traces predate the marker. The transition marks its own
    // launches in render(). The first strike on the marker clears the flag.
    out->restored.fill(true);
    out->lastStrike = stage->lastStrike.load();
    out->observer = job->observer;
    out->input = job->input;
    out->next = stage->next;
    out->frame = stage->frame;
    return out;
}

Host::Host() : state(std::make_unique<State>()) {}
Host::~Host() {
    stop();
}

std::vector<AudioDevice> Host::devices() {
    std::vector<AudioDevice> items{{L"システム既定の出力", L""}};
    Apartment com(COINIT_APARTMENTTHREADED);
    auto list = enumerator();
    ComPtr<IMMDeviceCollection> devices;
    check(list->EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE, &devices), "オーディオ出力の列挙");
    UINT count{};
    check(devices->GetCount(&count), "IMMDeviceCollection");
    for (UINT i = 0; i < count; ++i) {
        ComPtr<IMMDevice> d;
        ComPtr<IPropertyStore> properties;
        LPWSTR id = nullptr;
        if (FAILED(devices->Item(i, &d)) || FAILED(d->OpenPropertyStore(STGM_READ, &properties)) ||
            FAILED(d->GetId(&id)))
            continue;
        std::unique_ptr<wchar_t, decltype(&CoTaskMemFree)> owner(id, CoTaskMemFree);
        PROPVARIANT name{};
        if (SUCCEEDED(properties->GetValue(PKEY_Device_FriendlyName, &name)) && name.vt == VT_LPWSTR)
            items.push_back({name.pwszVal, id});
        PropVariantClear(&name);
    }
    return items;
}

std::vector<std::wstring> Host::midiInputs() {
    std::vector<std::wstring> names;
    auto count = midiInGetNumDevs();
    for (UINT i = 0; i < count; ++i) {
        MIDIINCAPSW caps{};
        names.emplace_back(midiInGetDevCapsW(i, &caps, sizeof(caps)) == MMSYSERR_NOERROR ? caps.szPname
                                                                                         : L"利用できない入力");
    }
    return names;
}

void Host::midiInput(int index) {
    cancelPickup();
    auto& s = *state;
    if (s.midiHandle) {
        midiInStop(s.midiHandle);
        midiInReset(s.midiHandle);
        midiInClose(s.midiHandle);
        s.midiHandle = nullptr;
        if (!s.midi.send({Release, Midi, 0, ticks()})) s.dropped();
    }
    if (index < 0) return;
    auto status = midiInOpen(&s.midiHandle, static_cast<UINT>(index), reinterpret_cast<DWORD_PTR>(&midiProc),
                             reinterpret_cast<DWORD_PTR>(this), CALLBACK_FUNCTION);
    if (status == MMSYSERR_NOERROR) {
        status = midiInStart(s.midiHandle);
        if (status == MMSYSERR_NOERROR) return;
        midiInClose(s.midiHandle);
    }
    s.midiHandle = nullptr;
    throw std::runtime_error("MIDI 入力を開けません (" + std::to_string(status) + ")");
}

void Host::preserveMidiTiming(bool enabled) noexcept {
    state->preserveTiming.store(enabled, std::memory_order_relaxed);
}
void Host::useMidiRelease(bool enabled) noexcept {
    state->midiRelease.store(enabled, std::memory_order_relaxed);
}

void Host::start(const std::wstring& id, bool lowLatency, bool mute) {
    stop();
    auto& s = *state;
    ResetEvent(s.quit.handle);
    s.lastError.clear();
    s.request = {};
    s.frozen = false;
    s.take = s.ended = 0;
    s.transition = {};
    s.overflow = s.active = false;
    s.seen = s.silentSignal = s.inputSamples = s.inputCount = 0;
    s.midiOffsets = s.midiSamples = 0;
    s.midiOffsetMs = 0;
    s.count = s.gaps = s.late = s.drops = s.empty = s.nonFinite = s.limited = s.total = 0;
    s.queued = 0;
    s.inputSum = s.cursor = s.load = s.maxLoad = s.average = s.waitMs = s.maxWait = 0;
    s.peak = s.left = s.right = 0;
    s.clearKeys();
    s.song = nullptr;
    s.ui.clear();
    s.midi.clear();
    s.transport.clear();
    std::promise<void> started;
    auto result = started.get_future();
    s.worker = std::thread([&s, id, lowLatency, mute, signal = std::move(started)]() mutable {
        try {
            s.run(signal, id, lowLatency, mute);
        } catch (const std::exception& e) {
            s.lastError = e.what();
            if (!s.alive) signal.set_exception(std::current_exception());
        }
        s.alive = false;
        s.active = false;
    });
    result.get();
}

void Host::stop() {
    midiInput(-1);
    auto& s = *state;
    if (s.worker.joinable()) {
        SetEvent(s.quit.handle);
        s.worker.join();
    }
    if (s.loading) {
        s.loading->result.wait();
        s.loading.reset();
    }
    s.notice = Pickup::Idle;
    s.interrupted = 0;
    s.exchange.reset();
    s.instrument.reset();
    s.observation.disconnect();
    s.song = nullptr;
    s.snapshots.clear();
    s.clearKeys();
}

bool Host::running() const {
    return state->alive;
}
std::string Host::error() const {
    return running() ? std::string() : state->lastError;
}
HostStats Host::stats() const {
    auto& s = *state;
    HostStats out = s.info;
    out.callbacks = s.count;
    out.overruns = s.late;
    out.gaps = s.gaps;
    out.drops = s.drops;
    out.empty = s.empty;
    out.queuedMs = s.queued;
    out.nonFinite = s.nonFinite;
    out.limited = s.limited;
    out.frames = s.total;
    out.inputs = s.inputCount;
    out.load = s.load;
    out.maxLoad = s.maxLoad;
    out.averageLoad = s.average;
    out.inputMs = s.waitMs;
    out.maxInputMs = s.maxWait;
    out.midiOffsetMs = s.midiOffsetMs;
    out.currentSignal = s.request.playing && s.silentSignal.load(std::memory_order_acquire) == s.request.generation;
    out.peak = s.peak;
    out.left = s.left;
    out.right = s.right;
    if (!running() || !s.observation.read(out.mechanism, out, out.contacts, out.unisons)) s.readKeys(out);
    out.pendingTransport = out.transport != s.request.generation;
    return out;
}
void Host::observe(bool enabled) noexcept {
    state->observation.enable(enabled);
}
void Host::watchContact(int midi) noexcept {
    state->watch.store(midi >= 21 && midi <= 108 ? midi : 0, std::memory_order_relaxed);
}
void Host::watchUnison(int midi) noexcept {
    state->observation.watchUnison(midi);
}
void Host::note(int pitch, int velocity, int releaseVelocity) {
    if (pitch >= 21 && pitch <= 108 && velocity > 0) state->cancelPickup(Pickup::Interrupted);
    if (pitch < 21 || pitch > 108) return;
    Message msg{Note, pitch, std::clamp(velocity, 0, 127), ticks()};
    if (!msg.b && releaseVelocity > 0 && releaseVelocity <= 127)
        msg.off = static_cast<std::uint8_t>(releaseVelocity);
    state->send(msg);
}
void Host::cc(int number, int value) {
    if (value > 0 && (number == 64 || number == 66 || number == 67)) state->cancelPickup(Pickup::Interrupted);
    state->send({Pedal, number, std::clamp(value, 0, 127), ticks()});
}
void Host::params(Params params) {
    cancelPickup();
    state->send({SetParams, 0, 0, 0, params});
}
void Host::receiveMidi(std::uint32_t message) noexcept {
    int op = message & 0xf0, a = (message >> 8) & 127, b = (message >> 16) & 127;
    Message msg;
    if (op == 0x80 || op == 0x90)
        msg = {Note, a, op == 0x80 ? 0 : b, ticks()};
    else if (op == 0xb0 && (a == 64 || a == 66 || a == 67))
        msg = {Pedal, a, b, ticks()};
    else if (op == 0xb0 && (a == 120 || a == 123))
        msg = {Release, Midi, 0, ticks()};
    else if (op == 0xb0 && a == 121)
        msg = {ResetPedals, 0, 0, ticks()};
    else
        return;
    msg.channel = static_cast<int>(message & 15);
    if (op == 0x80 && state->midiRelease.load(std::memory_order_relaxed))
        msg.off = static_cast<std::uint8_t>(b);
    if (msg.b && (msg.action == Pedal || (msg.action == Note && a >= 21 && a <= 108)))
        state->midiAttacks.fetch_add(1, std::memory_order_relaxed);
    if (!state->midi.send(msg)) state->dropped();
}
void Host::panic() {
    if (running()) state->command({Panic});
}
void Host::play(const Score& score, double offset) {
    state->command({Begin, preparePlayback(score, offset)});
}
void Host::playSnapshot(std::shared_ptr<const Score> score, double offset) {
    if (!score) throw std::invalid_argument("Missing playback score");
    const auto start = preparePlayback(*score, offset);
    state->submit(std::move(score), start);
}
void Host::startPickup(std::shared_ptr<const Score> score, double offset, Params settings) {
    if (!score) throw std::invalid_argument("Missing playback score");
    auto& s = *state;
    auto job = std::make_unique<State::PickupJob>();
    job->input = s.midiAttacks.load(std::memory_order_relaxed);
    job->drops = s.drops;
    job->invalid = s.nonFinite;
    job->target = preparePlayback(*score, offset);
    job->score = std::move(score);
    job->rate = s.info.rate;
    job->settings = settings;
    job->observer = s.observation.token();
    if (!s.alive || s.request.playing || s.request.paused)
        s.command({Halt});
    else
        s.cancelPickup();
    s.notice = Pickup::Idle;
    if (s.loading)
        s.replacement = std::move(job);
    else
        s.launch(std::move(job));
}
bool Host::preparing() const noexcept {
    return state->preparing();
}
bool Host::pickupInterrupted() const noexcept {
    const auto& s = *state;
    return s.request.take && (s.request.playing || s.request.paused) && s.interrupted == s.request.take;
}
void Host::cancelPickup() noexcept {
    state->cancelPickup();
}
Pickup Host::pollPickup() {
    auto& s = *state;
    if (s.exchange && s.seen.load(std::memory_order_acquire) >= s.sent) {
        s.exchange.reset();
        if (s.request.take == s.sent && !s.preparing() && pickupInterrupted()) s.notice = Pickup::Interrupted;
    }
    if (s.preparing()) {
        auto& job = s.replacement ? *s.replacement : *s.loading;
        if (!s.alive || s.drops != job.drops || s.nonFinite != job.invalid)
            s.cancelPickup();
        else if (s.midiAttacks.load(std::memory_order_relaxed) != job.input)
            s.cancelPickup(Pickup::Interrupted);
    }
    if (s.loading && !s.exchange &&
        s.loading->result.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
        auto job = std::move(s.loading);
        if (!job->cancelled.load(std::memory_order_relaxed)) {
            auto ready = job->result.get();
            s.submit(std::move(job->score), job->target, ready.get());
            s.sent = s.request.generation;
            s.exchange = std::move(ready);
            return Pickup::Started;
        }
        if (s.replacement) s.launch(std::move(s.replacement));
    }
    if (s.notice != Pickup::Idle) return std::exchange(s.notice, Pickup::Idle);
    return s.preparing() ? Pickup::Preparing : Pickup::Idle;
}
void Host::pause() {
    auto& s = *state;
    if (!playing()) return;
    PlaybackStart start{s.request.score};
    start.offset = std::min(position(), start.score->duration + 4.);
    s.command({Pause, start});
}
bool Host::paused() const {
    return running() && state->request.paused && state->ended != state->request.take;
}
void Host::resume() {
    if (!paused()) return;
    // Precompute a fallback on the control thread in case a live input,
    // pending seek or recovery prevented the callback retaining the state.
    const auto& score = *state->request.score;
    state->command({Resume, preparePlayback(score, std::min(position(), score.duration + 4.))});
}
void Host::halt() {
    if (running()) state->command({Halt});
}
bool Host::playing() const {
    if (!running()) return false;
    if (state->ended == state->request.take) return false;
    if (state->seen != state->request.generation) return state->request.playing;
    return state->active;
}
double Host::position() const {
    if (!running() || state->ended == state->request.take) return state->cursor;
    return state->request.position(state->seen, state->cursor);
}
} // namespace piano
