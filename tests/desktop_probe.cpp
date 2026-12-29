// Non-shipping Windows evidence helper. Like --check-playback this opens
// a real WASAPI stream. Every packet is flagged silent.
#include "desktop/instrument.h"
#include <wincodec.h>
#include <psapi.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

namespace {
using namespace piano;
using namespace piano::desktop;
using Microsoft::WRL::ComPtr;
using Clock = std::chrono::steady_clock;

void check(HRESULT result) {
    if (FAILED(result)) throw std::runtime_error("Windows graphics or image encoding failure");
}

void writeImage(const std::filesystem::path& path, int w, int h, const ViewState& ui, const Frame& frame) {
    if (path.extension() != L".png" || std::filesystem::exists(path))
        throw std::runtime_error("Expected a new .png path");
    ComPtr<IWICImagingFactory> factory;
    check(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&factory)));
    ComPtr<IWICBitmap> bitmap;
    check(factory->CreateBitmap(w, h, GUID_WICPixelFormat32bppPBGRA, WICBitmapCacheOnLoad, &bitmap));
    PianoView::drawStill(*bitmap.Get(), ui, frame);
    ComPtr<IWICStream> output;
    check(factory->CreateStream(&output));
    check(output->InitializeFromFilename(path.c_str(), GENERIC_WRITE));
    ComPtr<IWICBitmapEncoder> encoder;
    check(factory->CreateEncoder(GUID_ContainerFormatPng, nullptr, &encoder));
    check(encoder->Initialize(output.Get(), WICBitmapEncoderNoCache));
    ComPtr<IWICBitmapFrameEncode> image;
    check(encoder->CreateNewFrame(&image, nullptr));
    check(image->Initialize(nullptr));
    check(image->WriteSource(bitmap.Get(), nullptr));
    check(image->Commit());
    check(encoder->Commit());
}

double threadMs() {
    FILETIME created{}, ended{}, kernel{}, user{};
    if (!GetThreadTimes(GetCurrentThread(), &created, &ended, &kernel, &user))
        throw std::runtime_error("Thread timing failed");
    auto ms = [](FILETIME t) { return (t.dwHighDateTime * 4294967296. + t.dwLowDateTime) * .0001; };
    return ms(kernel) + ms(user);
}

using namespace std::chrono_literals;
using Seconds = std::chrono::duration<double>;
constexpr int fps = 30;

// A private timer does not change system-wide timer resolution.
class Timer {
    std::unique_ptr<void, decltype(&CloseHandle)> handle{
        CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS),
        CloseHandle};

  public:
    void wait(Seconds delay) {
        if (delay.count() <= 0) return;
        LARGE_INTEGER due;
        due.QuadPart = -std::max(1LL, std::llround(delay.count() * 1e7));
        if (!handle || !SetWaitableTimer(handle.get(), &due, 0, nullptr, nullptr, FALSE))
            std::this_thread::sleep_for(delay);
        else if (WaitForSingleObject(handle.get(), INFINITE) != WAIT_OBJECT_0)
            throw std::runtime_error("Frame timer failed");
    }
};

struct Cue {
    int frame, key, slow;
    std::string view;
};

struct Options {
    double from{}, length{};
    double entrance{};
    bool pickup{};
    bool force{}, history{}, guide{}, sections{};
    int unison{};
    double ago{-1.};
    int pin{}, w = 1680, h = 1000;
    std::filesystem::path output;
    std::wstring mode;
    std::vector<Cue> views;
};

// View changes are at video frames. Never seek or reset audio at a cut.
std::vector<Cue> readViews(const std::filesystem::path& path, int frames) {
    std::ifstream input(path);
    std::vector<Cue> result;
    std::string line, extra;
    while (std::getline(input, line)) {
        if (line.empty() || line.front() == '#') continue;
        std::istringstream fields(line);
        Cue c{};
        if (!(fields >> c.frame >> c.view >> c.key >> c.slow) || fields >> extra ||
            (result.empty() ? c.frame != 0 : c.frame <= result.back().frame) || c.frame >= frames ||
            (c.view != "board" && c.view != "force" && c.view != "history") ||
            (c.key && (c.key < 21 || c.key > 108)) || (c.slow != 0 && c.slow != 1))
            throw std::runtime_error("Invalid view cue");
        result.push_back(c);
    }
    if (!input.eof() || result.empty()) throw std::runtime_error("Cannot read view sequence");
    return result;
}

struct Sample {
    HostStats stats{};
    double position{};
};

class Playback {
    Host host;
    Timer timer;
    Clock::time_point progress;
    double lastPosition = -1;
    Sample lo, hi;
    HostStats previous{};
    Layout cueLayout;
    const double entrance;
    const bool pickup;
    std::uint64_t idleFrames{};

    void preparePickup() {
        host.startPickup(editor.snapshot(), entrance, ui.settings);
        const auto deadline = Clock::now() + 10s;
        while (Clock::now() < deadline) {
            auto status = host.pollPickup();
            if (status == Pickup::Started) return; // Submitted, not yet observed.
            if (status != Pickup::Preparing) throw std::runtime_error("Pickup cancelled or interrupted");
            timer.wait(1ms);
        }
        host.cancelPickup();
        throw std::runtime_error("Pickup preparation timed out");
    }

    bool observed(const Sample& s) {
        const auto& stats = s.stats;
        const auto observedFrame = stats.mechanism.frame;
        const auto frame = [&](double t) { return std::uint64_t(std::llround(t * stats.rate)); };
        if (entrance == 0)
            return observedFrame == stats.frames && stats.frames != hi.stats.frames &&
                   stats.frames >= frame(s.position);
        if (stats.pendingTransport || s.position <= entrance || !observedFrame ||
            observedFrame == hi.stats.mechanism.frame)
            return false;
        // A prepared piano starts its own clock at the beginning of the
        // simulated interval. The device may have run idle while it loaded.
        if (pickup) return observedFrame == frame(s.position) - frame(std::max(0., entrance - 4.));
        // An immediate start retains the device clock. The cursor can move
        // ahead of publication, but the number of idle frames cannot shrink.
        const auto elapsed = frame(s.position) - frame(entrance);
        if (observedFrame != stats.frames || observedFrame < elapsed + idleFrames) return false;
        idleFrames = observedFrame - elapsed;
        return true;
    }

  public:
    ViewState ui;
    ScoreEditor editor;
    int cuts{};
    Playback(const std::filesystem::path& file, const Options& opt)
        : entrance(opt.entrance), pickup(opt.pickup), editor(loadScore(file)) {
        ui.interior = opt.mode != L"--bench-roll";
        ui.forcePanel = opt.force;
        ui.historyPanel = opt.history;
        ui.unisonPanel = opt.unison != 0;
        if (opt.unison) ui.partial = opt.unison - 1;
        ui.source = file;
        ui.tour.cues = guideFor(*editor.score());
        if (opt.guide) {
            if (ui.tour.cues.empty()) throw std::runtime_error("This performance has no guide");
            ui.tour.enabled = true;
        }
        if (opt.sections) {
            if (editor.sections().empty()) throw std::runtime_error("No section marks");
            ui.picker.open(editor.sectionAt(opt.from), int(editor.sections().size()));
        }
        if (opt.pin) {
            ui.focusKey = opt.pin;
            ui.follow = false;
        }
        double finish = editor.score()->duration + 4.;
        if (!(opt.from >= 0 && opt.from < finish && opt.from + opt.length <= finish) ||
            (opt.mode == L"--concert" && opt.from != 0))
            throw std::runtime_error("Invalid range or nonzero concert start");
    }
    void start() {
        host.start({}, true, true);
        host.observe(ui.interior);
        if (entrance > 0) {
            ui.tour.restart(entrance);
            if (followGuide(cueLayout, ui, entrance)) ++cuts;
            if (!pickup) idleFrames = host.stats().frames;
        }
        if (ui.forcePanel) host.watchContact(ui.focusKey);
        host.watchUnison(ui.unisonKey());
        if (pickup)
            preparePickup();
        else
            host.playSnapshot(editor.snapshot(), entrance);
        progress = Clock::now();
    }
    void stop() { host.stop(); }
    void show(const Cue& cue) {
        ui.historyPanel = cue.view == "history";
        ui.forcePanel = cue.view == "force";
        ui.slowAction = cue.slow != 0;
        ui.follow = !cue.key;
        if (cue.key) ui.focusKey = cue.key;
        ui.reference.trace.midi = 0;
        host.watchContact(ui.forcePanel ? ui.focusKey : 0);
    }
    bool playing() const { return host.playing(); }
    Sample sample() {
        Sample s{host.stats(), host.position()};
        if (!host.running() || s.stats.nonFinite) throw std::runtime_error("Playback error");
        if (s.position < lastPosition) throw std::runtime_error("Transport moved backwards");
        if (s.position > lastPosition) progress = Clock::now();
        if (Clock::now() - progress > 2s) throw std::runtime_error("Transport stalled");
        lastPosition = s.position;
        return s;
    }
    void apply(const Sample& s) {
        if (followGuide(cueLayout, ui, s.position)) {
            ++cuts;
            if (!ui.forcePanel) host.watchContact(0);
            host.watchUnison(ui.unisonKey());
        }
        if (ui.interior) observeMotion(ui, s.stats, previous, true);
        if (ui.unisonPanel) host.watchUnison(ui.focusKey);
        if (ui.forcePanel) {
            host.watchContact(ui.focusKey);
            const auto* t = s.stats.contact(ui.focusKey);
            if (ui.tour.enabled)
                collectBlow(ui, s.stats, s.position);
            else if (!ui.reference.trace.midi && t && t->complete && t->count) {
                const auto& course = s.stats.mechanism.courses[ui.focusKey - 21];
                ui.reference = {*t, course.speed, course.attackSoft};
            }
        }
        previous = s.stats;
    }
    Sample at(double target, bool nearest) {
        const auto deadline = Clock::now() + 2s;
        while (hi.position < target || !hi.stats.frames || hi.position <= 0) {
            // Keep both neighbours of the target. If the callback was
            // publishing while we read, wait for a complete observation.
            timer.wait(1ms);
            if (entrance > 0 && Clock::now() >= deadline)
                throw std::runtime_error("No matching observation after start");
            double before = host.position();
            Sample next = sample();
            if (pickup && host.pickupInterrupted()) throw std::runtime_error("Pickup interrupted");
            if (!host.playing()) throw std::runtime_error("Score ended before the requested position");
            if (next.position != before || next.position <= hi.position) continue;
            if (ui.interior && !observed(next)) continue;
            lo = hi;
            hi = next;
        }
        const auto& s = nearest && lo.position > 0 && target - lo.position < hi.position - target ? lo : hi;
        apply(s);
        return s;
    }
    void approach(double target) {
        if (entrance > 0) {
            // Follow from the first published block, never the simulated lead-in.
            for (int i = 0; entrance + double(i) / fps < target; ++i)
                at(entrance + double(i) / fps, false);
            return;
        }
        for (int i = int(std::floor(target * fps)); i > 0; --i)
            at(target - double(i) / fps, true);
    }
};

void reportEntrance(const Options& opt, const Sample& s) {
    const auto& stats = s.stats;
    std::cout << std::setprecision(10) << "start=" << (opt.pickup ? "pickup" : "immediate")
              << " start_s=" << opt.entrance << " target_s=" << opt.from << " position_s=" << s.position
              << " engine_frame=" << stats.mechanism.frame << " rate=" << stats.rate
              << " cc64=" << stats.sustain << " cc66=" << stats.sostenuto << " cc67=" << stats.soft;
    auto keys = [&](const char* name, bool CourseMotion::*flag) {
        int count = 0;
        std::cout << ' ' << name << "_midi=";
        for (int midi = 21; midi <= 108; ++midi) {
            if (!(stats.mechanism.courses[midi - 21].*flag)) continue;
            if (count++) std::cout << ',';
            std::cout << midi;
        }
        if (!count) std::cout << "none";
        std::cout << ' ' << name << '=' << count;
    };
    keys("latched", &CourseMotion::latched);
    keys("held", &CourseMotion::held);
    std::cout << " drops=" << stats.drops << " nonfinite=" << stats.nonFinite
              << " overruns=" << stats.overruns << " gaps=" << stats.gaps << " empty=" << stats.empty << '\n';
}

void capture(Playback& play, const Options& opt) {
    bool sequence = opt.mode == L"--frames";
    if (sequence && !std::filesystem::create_directory(opt.output))
        throw std::runtime_error("Expected a new frame directory");
    struct Exposure {
        Sample sample;
        ViewState ui;
    };
    std::vector<Exposure> frames;
    int count = sequence ? int(std::lround(opt.length * fps)) : 1;
    frames.reserve(count);
    play.start();
    play.approach(opt.from);
    // Save pre-roll once. Storing a complete ring per exposure multiplies
    // memory by the number of video frames. Rebuild it from the observed
    // clock and the recorded launch data when painting offline.
    auto history = std::exchange(play.ui.history, MotionHistory{});
    auto trail = std::exchange(play.ui.trail, UnisonTrail{});
    double peak = 0, sum = 0;
    int duplicate = 0;
    long long firstOffset{}, drift{};
    size_t cue = 0;
    for (int i = 0; i < count; ++i) {
        if (cue < opt.views.size() && opt.views[cue].frame == i) play.show(opt.views[cue++]);
        double target = opt.from + double(i) / fps;
        Sample s = play.at(target, sequence);
        if (s.stats.drops) throw std::runtime_error("Dropped input while capturing");
        if (i && s.position == frames.back().sample.position) ++duplicate;
        // A fixed pre-roll is normal. Changing offsets can indicate the cursor
        // and mechanism were published on opposite sides of a block boundary.
        auto offset = std::int64_t(s.stats.mechanism.frame) - std::llround(s.position * s.stats.rate);
        if (!i) firstOffset = offset;
        drift = std::max(drift, std::abs(offset - firstOffset));
        double error = std::abs(s.position - target);
        peak = std::max(error, peak);
        sum += error;
        play.ui.history.clear();
        play.ui.trail.clear();
        frames.push_back({s, play.ui});
    }
    play.stop();
    const auto& first = frames.front().sample;
    const auto& course = first.stats.mechanism.courses[frames.front().ui.focusKey - 21];
    std::cout << "position=" << first.position << " focus=" << frames.front().ui.focusKey
              << " elapsed=" << course.elapsed << " impact=" << course.impact << " speed=" << course.speed
              << " vibration=" << course.vibration << " sympathetic=" << course.sympathetic
              << " lift=" << course.lift << " sustain=" << first.stats.sustain << " soft=" << first.stats.soft
              << '\n';
    if (opt.entrance > 0) reportEntrance(opt, first);
    if (frames.front().ui.unisonPanel) {
        const auto* u = first.stats.unison(frames.front().ui.focusKey);
        const int mode = frames.front().ui.partial;
        Interference m(u, mode);
        std::cout << "partial=" << (mode + 1) << " wires=" << m.wires << " sum=" << m.total
                  << " combined=" << m.combined << " prehistory=" << trail.size() << '\n';
    }
    std::ofstream csv;
    if (sequence) {
        std::cout << "frames=" << count << " fps=" << fps << " last=" << frames.back().sample.position
                  << " mean_abs_ms=" << sum * 1000 / count << " max_abs_ms=" << peak * 1000
                  << " max_abs_frames=" << peak * fps << " duplicates=" << duplicate
                  << " offset_drift_samples=" << drift << std::endl;
        if (drift) throw std::runtime_error("Inconsistent transport and engine clocks");
        csv.exceptions(std::ios::badbit | std::ios::failbit);
        csv.open(opt.output / L"timing.csv");
        csv << "frame,target_s,position_s,error_ms,engine_frame,rate,focus\n"
            << std::fixed << std::setprecision(8);
    }
    for (int i = 0; i < count; ++i) {
        auto& [s, ui] = frames[i];
        if (const int key = ui.unisonKey()) {
            if (s.stats.measured(key))
                trail.record(key, s.stats.mechanism, s.stats.rate, s.stats.unison(key));
            ui.trail = std::move(trail);
        } else trail.clear();
        if (opt.history || opt.guide || !opt.views.empty()) {
            history.record(s.stats.mechanism, ui.launch, s.stats.rate);
            if (opt.ago >= 0 && i == 0) {
                history.pin(history.end(), float(1 - opt.ago / 2));
                if (!history.pinned()) throw std::runtime_error("No history to review");
                std::cout << "review_s=" << history.secondsBack(history.selected()) << '\n';
            }
            if (history.pinned()) ui.focusKey = frames.front().ui.focusKey;
            ui.history = std::move(history);
        }
        auto path = opt.output;
        if (sequence) {
            wchar_t name[32];
            swprintf_s(name, L"%06d.png", i);
            path /= name;
        }
        writeImage(path, opt.w, opt.h, ui, {play.editor, s.stats, true, true, false, s.position, {}});
        if (ui.unisonKey()) trail = std::move(ui.trail);
        if (opt.history || opt.guide || !opt.views.empty()) history = std::move(ui.history);
        if (sequence) {
            double target = opt.from + double(i) / fps;
            csv << i << ',' << target << ',' << s.position << ',' << (s.position - target) * 1000 << ','
                << s.stats.mechanism.frame << ',' << s.stats.rate << ',' << ui.focusKey << '\n';
        }
    }
    if (sequence) csv.close();
}

PROCESS_MEMORY_COUNTERS memory() {
    PROCESS_MEMORY_COUNTERS info{};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), &info, sizeof(info)))
        throw std::runtime_error("Cannot read process working set");
    return info;
}

void benchmark(Playback& play, const Options& opt) {
    bool concert = opt.mode == L"--concert";
    std::unique_ptr<HWND__, decltype(&DestroyWindow)> window(
        CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"Atelier probe", WS_POPUP, 0, 0, opt.w, opt.h, nullptr,
                        nullptr, GetModuleHandleW(nullptr), nullptr),
        DestroyWindow);
    if (!window) throw std::runtime_error("Cannot create hidden window");
    PianoView view;
    Layout layout;
    auto draw = [&](const Sample& s) {
        play.apply(s);
        view.draw(window.get(), layout, play.ui, {play.editor, s.stats, true, true, false, s.position, {}});
    };
    double finish = play.editor.score()->duration + 4.;
    std::vector<double> elapsed;
    elapsed.reserve(concert ? size_t(finish * fps + 30) : 90);
    std::vector<double> intervals;
    intervals.reserve(elapsed.capacity());
    const wchar_t* caption = nullptr;
    int messages = 0;
    Timer timer;
    if (concert) {
        // Build graphics resources before commanding the first attack.
        HostStats idle;
        view.draw(window.get(), layout, play.ui, {play.editor, idle, false, false, false, 0, {}});
    }
    play.start();
    if (!concert) {
        play.approach(opt.from);
        play.at(opt.from, false);
        for (int i = 0; i < 5; ++i)
            draw(play.sample());
    }
    const auto before = play.sample();
    const auto initialMemory = memory();
    const auto cpu = threadMs();
    const auto begin = Clock::now();
    auto deadline = begin;
    const auto period = std::chrono::duration_cast<Clock::duration>(Seconds(1. / fps));
    int stalls = 0;
    auto last = begin;
    do {
        const auto start = Clock::now();
        auto s = play.sample();
        if (!play.playing()) {
            if (!concert) throw std::runtime_error("Choose an earlier position");
            break;
        }
        // Only count intervals between two paints, excluding initial setup
        // and the final update which notices playback has stopped.
        if (!elapsed.empty()) {
            if (start - last > 250ms) ++stalls;
            intervals.push_back(std::chrono::duration<double, std::milli>(start - last).count());
        }
        last = start;
        draw(s);
        elapsed.push_back(std::chrono::duration<double, std::milli>(Clock::now() - start).count());
        const auto* next = play.ui.tour.caption(s.position);
        if (next && next != caption) ++messages;
        caption = next;
        // Pace from one deadline rather than accumulating sleep jitter.
        deadline += period;
        auto now = Clock::now();
        if (deadline + period < now) deadline = now;
        timer.wait(deadline - now);
    } while (concert || elapsed.size() < 90);
    auto end = play.sample();
    double wall = Seconds(Clock::now() - begin).count();
    double cpuMs = threadMs() - cpu;
    auto finalMemory = memory();
    play.stop();
    const auto& a = before.stats;
    const auto& b = end.stats;
    if (elapsed.empty() || b.frames <= a.frames || (concert && end.position + .001 < finish))
        throw std::runtime_error("Playback stopped before completion");
    std::sort(elapsed.begin(), elapsed.end());
    std::sort(intervals.begin(), intervals.end());
    double average = (b.averageLoad * b.frames - a.averageLoad * a.frames) / (b.frames - a.frames);
    std::cout << (opt.guide ? (concert ? "concert-guide" : "bench-guide")
                  : opt.sections ? "sections"
                  : play.ui.historyPanel ? (concert ? "concert-history" : "bench-history")
                  : play.ui.unisonPanel ? (concert ? "concert-unison" : "bench-unison")
                  : play.ui.forcePanel ? (concert ? "concert-force" : "bench-force")
                  : concert          ? "concert"
                  : play.ui.interior ? "bench"
                                     : "bench-roll")
              << " " << opt.w << "x" << opt.h << " "
              << "samples=" << elapsed.size() << " cuts=" << play.cuts << " captions=" << messages
              << " start_s=" << before.position << " end_s=" << end.position
              << " wall_s=" << wall << " ui_cpu_ms=" << cpuMs / elapsed.size()
              << " wall_p50_ms=" << elapsed[elapsed.size() / 2]
              << " wall_p95_ms=" << elapsed[elapsed.size() * 95 / 100] << " max_ms=" << elapsed.back()
              << " intervals=" << intervals.size()
              << " interval_p50_ms=" << (intervals.empty() ? 0. : intervals[intervals.size() / 2])
              << " interval_p95_ms=" << (intervals.empty() ? 0. : intervals[intervals.size() * 95 / 100])
              << " interval_max_ms=" << (intervals.empty() ? 0. : intervals.back())
              << " stalls=" << stalls << " audio_load_pct=" << 100 * average
              << " audio_overruns=" << b.overruns - a.overruns << " gaps=" << b.gaps - a.gaps
              << " empty=" << b.empty - a.empty << " drops=" << b.drops - a.drops
              << " working_set_start_mib=" << initialMemory.WorkingSetSize / 1048576.
              << " working_set_end_mib=" << finalMemory.WorkingSetSize / 1048576.
              << " peak_working_set_mib=" << finalMemory.PeakWorkingSetSize / 1048576. << std::endl;
    if (b.drops != a.drops) throw std::runtime_error("Input dropped");
}

void probe(int argc, wchar_t** args) {
    Options opt;
    opt.force = argc >= 4 && std::wstring_view(args[3]) == L"--force";
    std::wstring option = argc >= 4 ? args[3] : L"";
    opt.pickup = option.starts_with(L"--pickup=");
    const bool entrance = opt.pickup || option.starts_with(L"--immediate=");
    opt.guide = option == L"--guide" || entrance;
    opt.sections = option == L"--sections";
    if (option == L"--unison") opt.unison = 1;
    if (option.starts_with(L"--unison=")) {
        if (option.size() != 10 || option[9] < L'1' || option[9] > L'4')
            throw std::runtime_error("Expected --unison=1 through --unison=4");
        opt.unison = option[9] - L'0';
    }
    opt.history = option == L"--history" || option.starts_with(L"--history=");
    if (option.starts_with(L"--history=")) {
        size_t length = 0;
        opt.ago = std::stod(option.substr(10), &length);
        if (length != option.size() - 10 || !(opt.ago >= 0 && opt.ago <= 2 && opt.ago <= std::stod(args[2])))
            throw std::runtime_error("Expected 0..2 seconds of available history");
    }
    const bool views = option.starts_with(L"--views=");
    int mode = (opt.force || opt.history || opt.guide || opt.sections || opt.unison || views) ? 4 : 3;
    if (argc > mode) opt.mode = args[mode];
    bool frames = opt.mode == L"--frames";
    int base = mode + (frames ? 3 : 1);
    if ((views && !frames) || ((opt.force || opt.history || opt.guide || opt.sections || opt.unison) &&
                               opt.mode == L"--bench-roll") ||
        (opt.ago >= 0 && (opt.mode == L"--bench" || opt.mode == L"--concert")) ||
        (argc != base && argc != base + 1 && argc != base + 3))
        throw std::runtime_error("desktop_probe SCORE SECONDS [--force|--history[=AGE]|--unison[=MODE]|--guide|--sections|--views=FILE] NEW.png|--bench|--bench-roll|--concert|"
                                 "--frames NEW_DIRECTORY LENGTH [MIDI_OR_0 [WIDTH HEIGHT]]\n"
                                 "desktop_probe SCORE SECONDS --pickup=START|--immediate=START NEW.png [0 [WIDTH HEIGHT]]");
    size_t used{};
    opt.from = std::stod(args[2], &used);
    opt.output = args[frames ? mode + 1 : mode];
    if (entrance) {
        if (frames || opt.output.extension() != L".png" || used != std::wstring_view(args[2]).size())
            throw std::runtime_error("Expected a still image time and new .png path");
        const auto value = option.substr(option.find(L'=') + 1);
        opt.entrance = std::stod(value, &used);
        if (used != value.size() || !(opt.entrance > 0 && opt.entrance <= opt.from))
            throw std::runtime_error("Expected 0 < START <= SECONDS");
    }
    if (frames) {
        opt.length = std::stod(args[mode + 2]);
        if (!(opt.length >= 1. / fps && opt.length <= 3604.))
            throw std::runtime_error("Invalid capture length");
        if (views) opt.views = readViews(option.substr(8), int(std::lround(opt.length * fps)));
    }
    if (argc > base) opt.pin = std::stoi(args[base]);
    if (argc == base + 3) {
        opt.w = std::stoi(args[base + 1]);
        opt.h = std::stoi(args[base + 2]);
    }
    if ((opt.pin && (views || opt.guide || opt.sections || opt.pin < 21 || opt.pin > 108)) ||
        opt.w < 600 || opt.h < 400 || opt.w > 4096 ||
        opt.h > 4096)
        throw std::runtime_error("Invalid MIDI key or dimensions");
    Playback play(args[1], opt);
    if (opt.mode == L"--bench" || opt.mode == L"--bench-roll" || opt.mode == L"--concert")
        benchmark(play, opt);
    else {
        if (!frames && (opt.output.extension() != L".png" || std::filesystem::exists(opt.output)))
            throw std::runtime_error("Expected a new .png path");
        capture(play, opt);
    }
}
} // namespace

int wmain(int argc, wchar_t** args) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return 1;
    int code = 0;
    try {
        probe(argc, args);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        code = 1;
    }
    CoUninitialize();
    return code;
}
