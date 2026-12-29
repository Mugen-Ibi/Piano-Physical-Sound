// Non-shipping Windows evidence helper. Like --check-playback this opens
// a real WASAPI stream. Every packet is flagged silent.
#include "desktop/instrument.h"
#include <wincodec.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <thread>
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

void probe(int argc, wchar_t** args) {
    using namespace std::chrono_literals;
    if (argc != 4 && argc != 5 && argc != 7)
        throw std::runtime_error("desktop_probe SCORE SECONDS NEW.png|--bench [MIDI_OR_0 [WIDTH HEIGHT]]");
    ViewState ui;
    ui.interior = true;
    ui.source = args[1];
    ScoreEditor editor(loadScore(ui.source));
    double from = std::stod(args[2]);
    bool bench = std::wstring(args[3]) == L"--bench";
    int pin = argc >= 5 ? std::stoi(args[4]) : 0;
    int w = argc == 7 ? std::stoi(args[5]) : 1680;
    int h = argc == 7 ? std::stoi(args[6]) : 1000;
    if (!(from >= 0 && from < editor.score()->duration) || (pin && (pin < 21 || pin > 108)) || w < 600 ||
        h < 400 || w > 4096 || h > 4096)
        throw std::runtime_error("Invalid playback time, MIDI key, or dimensions");
    if (pin) {
        ui.focusKey = pin;
        ui.follow = false;
    }
    Host host;
    host.start({}, true, true);
    host.observe(true);
    host.play(*editor.score());
    HostStats stats{};
    auto read = [&] {
        auto previous = stats;
        stats = host.stats();
        if (!host.running() || stats.nonFinite || stats.drops) throw std::runtime_error("Playback error");
        observeMotion(ui, stats, previous, true);
    };
    const auto timeout = Clock::now() + std::chrono::duration<double>(from + 5);
    do {
        std::this_thread::sleep_for(host.position() + .05 < from ? 30ms : 1ms);
        read();
        if (Clock::now() > timeout) throw std::runtime_error("Playback timeout");
    } while (!stats.mechanism.frame || host.position() < from);
    if (!bench) {
        const double position = host.position();
        const auto& course = stats.mechanism.courses[ui.focusKey - 21];
        std::cout << "position=" << position << " focus=" << ui.focusKey << " elapsed=" << course.elapsed
                  << " impact=" << course.impact << " speed=" << course.speed << " lift=" << course.lift
                  << " sustain=" << stats.sustain << " soft=" << stats.soft << '\n';
        host.stop();
        writeImage(args[3], w, h, ui, {editor, stats, true, true, false, position, {}});
        return;
    }
    HWND window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"Atelier probe", WS_POPUP, 0, 0, w, h,
                                  nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!window) throw std::runtime_error("Cannot create hidden window");
    PianoView view;
    Layout layout;
    auto draw = [&] {
        read();
        if (!host.playing()) throw std::runtime_error("Choose an earlier position");
        view.draw(window, layout, ui, {editor, stats, true, true, false, host.position(), {}});
    };
    for (int i = 0; i < 5; ++i)
        draw();
    auto before = stats.overruns;
    std::vector<double> elapsed;
    constexpr int samples = 90;
    elapsed.reserve(samples);
    const auto cpu = threadMs();
    for (int i = 0; i < samples; ++i) {
        auto start = Clock::now();
        draw();
        elapsed.push_back(std::chrono::duration<double, std::milli>(Clock::now() - start).count());
        std::this_thread::sleep_until(start + 33ms);
    }
    const auto cost = (threadMs() - cpu) / samples;
    DestroyWindow(window);
    std::sort(elapsed.begin(), elapsed.end());
    std::cout << w << "x" << h << " samples=" << samples << " ui_cpu_ms=" << cost
              << " wall_p50_ms=" << elapsed[45] << " wall_p95_ms=" << elapsed[85]
              << " max_ms=" << elapsed.back() << " audio_overruns=" << stats.overruns - before
              << " drops=" << stats.drops << '\n';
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
