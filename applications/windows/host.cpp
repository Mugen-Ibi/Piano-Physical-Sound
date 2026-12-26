#include "windows/host.h"
#include <windows.h>
#include <avrt.h>
#include <audioclient.h>
#include <mmdeviceapi.h>
#include <mmsystem.h>
#include <functiondiscoverykeys_devpkey.h>
#include <wrl/client.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <future>
#include <stdexcept>
#include <thread>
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

template <class T, unsigned N = 512> struct Ring {
    std::atomic<unsigned> head{}, tail{};
    std::array<T, N> data{};
    bool send(const T& e) noexcept {
        auto h = head.load(std::memory_order_relaxed);
        if (h - tail.load(std::memory_order_acquire) >= N) return false;
        data[h % N] = e;
        head.store(h + 1, std::memory_order_release);
        return true;
    }
    bool read(T& e) noexcept {
        auto t = tail.load(std::memory_order_relaxed);
        if (t == head.load(std::memory_order_acquire)) return false;
        e = data[t % N];
        tail.store(t + 1, std::memory_order_release);
        return true;
    }
    void clear() { tail.store(head.load()); }
};

enum Source { Local, Midi, Song, Sources };
enum Action { Note, Pedal, Release, ResetPedals, SetParams, Begin, Halt, Panic };
struct Message {
    Action action{};
    int a{}, b{};
    u64 time{};
    Params params{};
};
struct Transport {
    Action action{};
    const Score* score{};
    u64 index{}, generation{};
    double offset{};
    std::array<std::uint8_t, 128> keys{}, cc{}, captured{}, attackSoft{};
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

struct Host::State {
    Signal quit;
    std::thread worker;
    HMIDIIN midiHandle{};
    std::atomic<bool> alive{}, overflow{}, active{};
    std::atomic<u64> seen{}, count{}, late{}, gaps{}, drops{}, inputCount{}, empty{}, nonFinite{}, limited{},
        total{};
    std::atomic<double> cursor{}, load{}, maxLoad{}, average{}, waitMs{}, maxWait{}, queued{};
    std::atomic<float> peak{}, left{}, right{};
    std::array<std::atomic<int>, 128> down{}, pedals{};
    std::atomic<int> lastStrike{}; // Publish pitch and velocity as a single coherent pair.
    std::string lastError;
    HostStats info{};
    Ring<Message> ui, midi;
    Ring<Transport, 32> transport;
    u64 generation{};
    bool requested{};
    // Control thread only. Never increment or release references in synthesis.
    std::vector<std::pair<u64, std::shared_ptr<const Score>>> snapshots;

    // Below here: audio thread only during playback.
    std::unique_ptr<Piano> instrument;
    const Score* song{};
    u64 next{}, frame{}, inputSamples{};
    double secondsPerTick{}, inputSum{};
    std::array<std::array<int, 128>, Sources> keys{}, controls{};

    void dropped() noexcept {
        ++drops;
        overflow = true;
    }
    void send(Message msg) {
        if (alive && !ui.send(msg)) dropped();
    }
    void command(Transport t) {
        if (!alive) throw std::runtime_error("オーディオ出力が停止しています");
        t.generation = generation + 1;
        if (!transport.send(t)) throw std::runtime_error("再生操作が混み合っています");
        generation = t.generation;
        requested = t.action == Begin;
    }

    void key(Source source, int n, int v) {
        if (n < 21 || n > 108) return;
        keys[source][n] = v;
        int held = std::max({keys[Local][n], keys[Midi][n], keys[Song][n]});
        down[n].store(held, std::memory_order_relaxed);
        if (v) {
            lastStrike.store(n * 128 + v, std::memory_order_relaxed);
            instrument->noteOn(n, v);
        } else if (!held)
            instrument->noteOff(n);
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
    void resetPedals(Source source) {
        for (int n : {64, 66, 67}) pedal(source, n, 0);
    }
    void release(Source source) {
        resetPedals(source);
        for (int n = 21; n <= 108; ++n)
            if (keys[source][n]) key(source, n, 0);
    }
    void clearKeys() {
        lastStrike.store(0, std::memory_order_relaxed);
        for (auto& k : down) k = 0;
        for (auto& c : pedals) c = 0;
        keys = {};
        controls = {};
    }
    void reset() {
        instrument->reset();
        clearKeys();
        song = nullptr;
        active = false;
    }

    void applyInputs() {
        Message m;
        for (auto source : {Local, Midi}) {
            auto& queue = source == Midi ? midi : ui;
            for (int budget = 512; budget && queue.read(m); --budget) {
                if (m.time) {
                    double ms = (ticks() - m.time) * secondsPerTick * 1e3;
                    maxWait = std::max(ms, maxWait.load());
                    inputSum += ms;
                    waitMs = inputSum / static_cast<double>(++inputSamples);
                    inputCount = inputSamples;
                }
                switch (m.action) {
                case Note:
                    key(source, m.a, m.b);
                    break;
                case Pedal:
                    pedal(source, m.a, m.b);
                    break;
                case Release:
                    release(static_cast<Source>(m.a));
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
        }
        Transport t;
        if (transport.read(t)) {
            bool panic = t.action == Panic;
            while (true) {
                Transport newer;
                if (!transport.read(newer)) break;
                panic |= newer.action == Panic;
                t = newer;
            }
            if (panic)
                reset();
            else
                release(Song);
            song = t.score;
            if (song) {
                frame = static_cast<u64>(std::llround(t.offset * info.rate));
                cursor = t.offset;
                next = t.index;
                pedal(Song, 64, t.cc[64]);
                // Una corda affects the strike only. Restore each key with the
                // depth it had at onset, including any live override now held.
                auto restore = [&](int n) {
                    pedal(Song, 67, t.attackSoft[n]);
                    key(Song, n, t.keys[n]);
                };
                // Rebuild the sostenuto edge before notes played after that edge.
                // Released notes are never re-attacked just to reconstruct a tail.
                for (int n = 21; n <= 108; ++n)
                    if (t.keys[n] && t.captured[n]) restore(n);
                pedal(Song, 66, t.cc[66]);
                for (int n = 21; n <= 108; ++n)
                    if (t.keys[n] && !t.captured[n]) restore(n);
                pedal(Song, 67, t.cc[67]);
            }
            active = song != nullptr;
            seen = t.generation;
        }
        if (overflow.exchange(false)) {
            midi.clear();
            ui.clear();
            reset();
        }
    }
    void synthesize(float* out, UINT32 frames) {
        applyInputs();
        while (frames) {
            UINT32 block = frames;
            if (song && next < song->events.size()) {
                const Event& e = song->events[next];
                auto when = static_cast<u64>(std::llround(e.seconds * info.rate));
                if (when <= frame) {
                    if (e.type == 2)
                        pedal(Song, e.a, e.b);
                    else
                        key(Song, e.a, e.type == 1 ? e.b : 0);
                    ++next;
                    continue;
                }
                block = static_cast<UINT32>(std::min<u64>(block, when - frame));
            }
            instrument->render(out, static_cast<int>(block));
            out += block * 2;
            frames -= block;
            if (song) frame += block;
        }
        if (song) {
            double time = static_cast<double>(frame) / info.rate;
            cursor = time;
            if (time >= song->duration + 4.) {
                release(Song);
                song = nullptr;
                active = false;
            }
        }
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
            synthesize(stereo.data(), frames);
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
    auto& s = *state;
    if (s.midiHandle) {
        midiInStop(s.midiHandle);
        midiInReset(s.midiHandle);
        midiInClose(s.midiHandle);
        s.midiHandle = nullptr;
        if (!s.midi.send({Release, Midi})) s.dropped();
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

void Host::start(const std::wstring& id, bool lowLatency, bool mute) {
    stop();
    auto& s = *state;
    ResetEvent(s.quit.handle);
    s.lastError.clear();
    s.requested = s.overflow = s.active = false;
    s.generation = s.seen = s.inputSamples = s.inputCount = 0;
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
    s.instrument.reset();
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
    out.peak = s.peak;
    out.left = s.left;
    out.right = s.right;
    for (int i = 21; i <= 108; ++i) out.keys[i] = s.down[i].load(std::memory_order_relaxed);
    out.sustain = s.pedals[64];
    out.sostenuto = s.pedals[66];
    out.soft = s.pedals[67];
    int strike = s.lastStrike.load(std::memory_order_relaxed);
    out.lastPitch = strike / 128;
    out.lastVelocity = strike % 128;
    return out;
}
void Host::note(int pitch, int velocity) {
    if (pitch >= 21 && pitch <= 108) state->send({Note, pitch, std::clamp(velocity, 0, 127), ticks()});
}
void Host::cc(int number, int value) {
    state->send({Pedal, number, std::clamp(value, 0, 127), ticks()});
}
void Host::params(Params params) {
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
        msg = {Release, Midi};
    else if (op == 0xb0 && a == 121)
        msg = {ResetPedals};
    else
        return;
    if (!state->midi.send(msg)) state->dropped();
}
void Host::panic() {
    if (running()) state->command({Panic});
}
void Host::play(const Score& score, double offset) {
    if (!std::isfinite(offset) || offset < 0 || offset > score.duration + 4.)
        throw std::runtime_error("再生位置が範囲外です");
    Transport command{Begin, &score};
    command.offset = offset;
    for (const auto& e : score.events) {
        if (e.seconds >= offset) break;
        ++command.index;
        if (e.a < 0 || e.a > 127) continue;
        if (e.type == 2) {
            if (e.a == 66) {
                if (e.b < 64)
                    command.captured = {};
                else if (command.cc[66] < 64)
                    command.captured = command.keys;
            }
            command.cc[e.a] = static_cast<std::uint8_t>(e.b);
        } else {
            if (e.type == 1) command.attackSoft[e.a] = command.cc[67];
            command.keys[e.a] = static_cast<std::uint8_t>(e.type == 1 ? e.b : 0);
        }
    }
    state->command(command);
}
void Host::playSnapshot(std::shared_ptr<const Score> score, double offset) {
    if (!score) throw std::invalid_argument("Missing playback score");
    auto& s = *state;
    // seen is published after the worker has stopped using the previous song.
    // Retain the acknowledged generation itself and every queued successor.
    const auto seen = s.seen.load(std::memory_order_acquire);
    std::erase_if(s.snapshots, [seen](const auto& item) { return item.first < seen; });
    s.snapshots.emplace_back(s.generation + 1, std::move(score));
    try {
        play(*s.snapshots.back().second, offset);
    } catch (...) {
        s.snapshots.pop_back();
        throw;
    }
}
void Host::halt() {
    if (running()) state->command({Halt});
}
bool Host::playing() const {
    if (!running()) return false;
    if (state->seen != state->generation) return state->requested;
    return state->active;
}
double Host::position() const {
    return state->cursor;
}
} // namespace piano
