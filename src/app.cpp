#include "host.h"
#include "render.h"
#include <windows.h>
#include <windowsx.h>
#include <commdlg.h>
#include <shellapi.h>
#include <d2d1.h>
#include <dwrite.h>
#include <wrl/client.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <future>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {
using namespace piano;
using Microsoft::WRL::ComPtr;
using namespace D2D1;
using std::wstring;
using Box = D2D1_RECT_F;
using Color = unsigned;
namespace fs = std::filesystem;
constexpr wchar_t title[] = L"Atelier   |   Piano Physical Sound";
constexpr Color background = 0x101518, panel = 0x181f22, raised = 0x232d31, hover = 0x2d393d, stroke = 0x344044,
                ink = 0xf3f0e8, mute = 0xaab7b8, gold = 0xefc58b, mint = 0x87d9bd;
constexpr int bindings[] = {'A', 'W', 'S', 'E', 'D', 'F', 'T', 'G',         'Y',
                            'H', 'U', 'J', 'K', 'O', 'L', 'P', VK_OEM_PLUS, VK_OEM_1};
constexpr wchar_t cap[] = L"AWSEDFTGYHUJKOLP;:";
constexpr auto center = DWRITE_TEXT_ALIGNMENT_CENTER, endText = DWRITE_TEXT_ALIGNMENT_TRAILING;
enum Control {
    None,
    Output,
    Input,
    Setup,
    Open,
    Rewind,
    Play,
    Timeline,
    Midi,
    Wav,
    Reset,
    Gain,
    Bright,
    Res,
    Room,
    Velocity,
    Down,
    Up,
    Soft,
    Sostenuto,
    Sustain,
    SoftDepth,
    SustainDepth,
    Silence,
    Keys
};
constexpr int margin = 32;
constexpr float bar = 76;
constexpr float sidebar = 300;

wstring wide(const std::string& text) {
    int n = MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), nullptr, 0);
    wstring result(n, L' ');
    if (n) MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), result.data(), n);
    return result;
}
wstring fixed(double value, int precision = 1) {
    wchar_t text[64];
    swprintf_s(text, L"%.*f", precision, value);
    return text;
}
wstring timer(double sec) {
    wchar_t text[32];
    swprintf_s(text, L"%02d:%02d", int(sec) / 60, int(sec) % 60);
    return text;
}
bool accidental(int n) {
    return (0x54a & (1 << (n % 12))) != 0;
}
wstring pitch(int n) {
    constexpr const wchar_t* names[] = {L"C",  L"C♯", L"D",  L"D♯", L"E",  L"F",
                                        L"F♯", L"G",  L"G♯", L"A",  L"A♯", L"B"};
    return names[n % 12] + std::to_wstring(n / 12 - 1);
}
bool inside(Box r, float x, float y) {
    return x >= r.left && x < r.right && y >= r.top && y < r.bottom;
}
Box xywh(float x, float y, float w, float h) {
    return RectF(x, y, x + w, y + h);
}
void checked(HRESULT hr) {
    if (FAILED(hr)) throw std::runtime_error("Direct2D の初期化に失敗しました");
}

struct Canvas {
    ComPtr<ID2D1Factory> graphics;
    ComPtr<IDWriteFactory> fonts;
    ComPtr<ID2D1HwndRenderTarget> rt;
    ComPtr<ID2D1SolidColorBrush> brush;
    std::map<int, ComPtr<IDWriteTextFormat>> formats;
    Canvas() {
        checked(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, graphics.GetAddressOf()));
        checked(DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED, __uuidof(IDWriteFactory),
                                    reinterpret_cast<IUnknown**>(fonts.GetAddressOf())));
    }
    void begin(HWND wnd, UINT w, UINT h, float scale) {
        if (!rt) {
            checked(graphics->CreateHwndRenderTarget(RenderTargetProperties(),
                                                     HwndRenderTargetProperties(wnd, SizeU(w, h)), &rt));
            checked(rt->CreateSolidColorBrush(ColorF(0), &brush));
            rt->SetDpi(96, 96);
            rt->SetTextAntialiasMode(D2D1_TEXT_ANTIALIAS_MODE_CLEARTYPE);
        } else if (rt->GetPixelSize().width != w || rt->GetPixelSize().height != h) {
            checked(rt->Resize(SizeU(w, h)));
        }
        rt->BeginDraw();
        rt->SetTransform(Matrix3x2F::Scale(scale, scale));
        rt->Clear(ColorF(background));
    }
    void finish() {
        if (FAILED(rt->EndDraw())) {
            brush.Reset();
            rt.Reset();
        }
    }
    ID2D1SolidColorBrush* paint(Color c, float alpha = 1) {
        brush->SetColor(ColorF(c, alpha));
        return brush.Get();
    }
    void fill(Box b, Color c, float r = 0, float alpha = 1) {
        if (r)
            rt->FillRoundedRectangle(RoundedRect(b, r, r), paint(c, alpha));
        else
            rt->FillRectangle(b, paint(c, alpha));
    }
    void line(float x, float y, float x2, float y2, Color c, float pen = 1, float alpha = 1) {
        rt->DrawLine(Point2F(x, y), Point2F(x2, y2), paint(c, alpha), pen);
    }
    void dot(float x, float y, float r, Color c, float alpha = 1) {
        rt->FillEllipse(Ellipse(Point2F(x, y), r, r), paint(c, alpha));
    }
    // DirectWrite performs Japanese fallback for the Latin display faces.
    void text(Box b, const wstring& s, int pixels = 14, Color c = ink,
              DWRITE_TEXT_ALIGNMENT a = DWRITE_TEXT_ALIGNMENT_LEADING, int style = 0) {
        if (s.empty() || b.right <= b.left) return;
        auto& face = formats[style * 100 + pixels];
        if (!face) {
            const wchar_t* family = style == 2   ? L"Georgia"
                                    : style == 3 ? L"Consolas"
                                    : style == 4 ? L"Segoe Fluent Icons"
                                                 : L"Yu Gothic UI";
            checked(fonts->CreateTextFormat(
                family, nullptr, style == 1 ? DWRITE_FONT_WEIGHT_SEMI_BOLD : DWRITE_FONT_WEIGHT_NORMAL,
                DWRITE_FONT_STYLE_NORMAL, DWRITE_FONT_STRETCH_NORMAL, float(pixels), L"ja-JP", &face));
            face->SetParagraphAlignment(DWRITE_PARAGRAPH_ALIGNMENT_CENTER);
            face->SetWordWrapping(DWRITE_WORD_WRAPPING_NO_WRAP);
            DWRITE_TRIMMING trim{DWRITE_TRIMMING_GRANULARITY_CHARACTER, 0, 0};
            ComPtr<IDWriteInlineObject> dots;
            fonts->CreateEllipsisTrimmingSign(face.Get(), &dots);
            face->SetTrimming(&trim, dots.Get());
        }
        face->SetTextAlignment(a);
        rt->DrawTextW(s.data(), UINT32(s.size()), face.Get(), b, paint(c), D2D1_DRAW_TEXT_OPTIONS_CLIP);
    }
};

struct NoteBar {
    float start, length;
    int key, velocity;
};

struct Window : Canvas {
    HWND wnd{};
    float width = 1180, height = 710, scale = 1, mx = -1, my = -1;
    float divider{}, rack{}, keyboard{}, bottom{};
    std::map<Control, Box> targets;
    std::array<Box, 128> keys{};
    std::array<bool, 128> pc{};
    std::array<float, 128> glow{};
    Control dragging{};
    int mouseNote = -1, octave = 4, velocity = 80;
    // Mouse settings persist until released. Held shortcuts temporarily override them.
    int damperLatch{}, softLatch{};
    bool sostenutoLatch{}, space{}, half{}, softKey{}, sostenutoKey{}, preferFast = true, wasPlaying{};
    int sentDamper{}, sentSoft{}, sentSostenuto{};
    double offset{};
    Params settings{};
    std::wstring deviceName = L"システム既定の出力", deviceId, midiName = L"未接続", notice;
    int midiIndex = -1;
    ULONGLONG noticeUntil{}, lastPaint{};
    std::future<void> job;
    fs::path source, destination;
    std::shared_ptr<Score> score;
    std::vector<NoteBar> roll;
    int bottomNote{}, topNote{};
    Host host; // destroyed and joined before score
    HostStats stats{};

    void alert(const std::exception& e) const {
        MessageBoxW(wnd, wide(e.what()).c_str(), title, MB_OK | MB_ICONERROR);
    }
    void say(const wstring& status) {
        notice = status;
        noticeUntil = GetTickCount64() + 4500;
    }
    bool hoverAt(Control id) { return dragging == id || (dragging == None && inside(targets.at(id), mx, my)); }
    void button(Control id, Box b, const wstring& label, bool on = false, bool enabled = true, int style = 1,
                int px = 14) {
        if (enabled) targets[id] = b;
        bool hot = enabled && hoverAt(id);
        fill(b, on ? (hot ? 0xffdfad : gold) : hot ? hover : raised, 6, enabled ? 1.f : .5f);
        text(b, label, px, !enabled ? 0x768080 : on ? background : ink, center, style);
    }
    void chooser(Control id, Box b, const wstring& label, const wstring& selected) {
        targets[id] = b;
        fill(b, hoverAt(id) ? hover : raised, 6);
        text(RectF(b.left + 13, b.top, b.left + 64, b.bottom), label, 13, mute, DWRITE_TEXT_ALIGNMENT_LEADING,
             1);
        text(RectF(b.left + 60, b.top, b.right - 32, b.bottom), selected, 14, ink,
             DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        text(RectF(b.right - 26, b.top, b.right - 8, b.bottom), L"\uE70D", 12, mute, center, 4);
    }
    void header() {
        for (int i = 0; i < 7; ++i) {
            float x = margin + i * 4.5f, y = 20.f + i * i * .55f;
            line(x, y, x, 55, gold, 2.5f);
        }
        text(xywh(78, 0, 144, bar), L"Atelier", 31, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 2);
        line(196, 25, 196, 51, stroke);
        text(xywh(215, 0, 175, bar), L"PHYSICAL  PIANO", 14, mute, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        float right = width - margin;
        dot(right - 664, 38, 4, host.running() ? mint : 0xf58b79);
        text(xywh(right - 650, 0, 115, bar),
             host.running() ? fixed(stats.rate / 1000., stats.rate % 1000 ? 1 : 0) + L" kHz" : L"出力停止", 14,
             ink);
        chooser(Output, xywh(right - 553, 17, 270, 42), L"出力", deviceName);
        chooser(Input, xywh(right - 272, 17, 220, 42), L"MIDI", midiName);
        button(Setup, xywh(right - 42, 17, 42, 42), L"\uE713", false, true, 4, 18);
        line(0, bar, width, bar, stroke);
    }

    void meter(float x, float y, float value) {
        float t = std::clamp((20 * std::log10(std::max(1.e-4f, value)) + 48) / 48, 0.f, 1.f);
        for (int i = 0; i < 30; ++i)
            fill(xywh(x + 5 * i, y, 3, 6), i < t * 30 ? i < 24 ? mint : i < 29 ? gold : 0xff8871 : stroke);
    }
    float normalized(Control id) const {
        if (id == Gain) return settings.gain * .5f;
        if (id == Bright) return settings.brightness - .5f;
        if (id == Res) return settings.resonance * .5f;
        if (id == Room) return settings.room * .5f;
        return (velocity - 1) / 126.f;
    }
    void slider(Control id, float x, float y, float w) {
        float pos = normalized(id);
        Box rect = xywh(x, y - 13, w, 26);
        targets[id] = rect;
        line(x, y, x + w, y, stroke, 3);
        line(x, y, x + w * pos, y, gold, 3);
        line(x + w * .5f, y + 5, x + w * .5f, y + 8, mute);
        dot(x + w * pos, y, hoverAt(id) ? 7.f : 5.f, gold);
    }
    void controls() {
        fill(RectF(divider, bar + 1, width, rack), panel);
        float x = divider + 26, w = sidebar - 26 - margin;
        text(xywh(x, bar + 15, 120, 32), L"音色設定", 17, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        targets[Reset] = xywh(width - margin - 100, bar + 15, 100, 32);
        text(targets[Reset], L"リセット", 13, hoverAt(Reset) ? gold : mute, endText);
        constexpr const wchar_t* labels[] = {L"音量", L"明るさ", L"共鳴", L"残響"};
        for (int i = 0; i < 4; ++i) {
            float y = bar + 55 + i * (rack - bar - 55) / 4;
            Control id = Control(Gain + i);
            text(xywh(x, y, 130, 22), labels[i], 14, ink);
            float amount = normalized(id);
            if (id == Bright) amount = .25f + .5f * amount;
            text(xywh(x + w - 76, y, 76, 22), fixed(amount * 200, 0) + L"%", 14, gold, endText, 3);
            slider(id, x, y + 34, w);
        }
    }

    // Perspective sketch of the string fan. Each line group responds to a key.
    void strings() {
        const float x0 = divider * .32f, w = divider - x0, y0 = bar, h = rack - bar;
        auto pt = [&](float t, float u) {
            float arch = .56f + .28f * std::cos(3.14f * t) + .15f * std::sin(6.28f * t);
            float x = .06f + .92f * t + u * (.34f - .24f * t);
            float y = 1.18f - .19f * t - u * (.18f + 1.06f * arch);
            return Point2F(x0 + x * w, y0 + y * h);
        };
        rt->PushAxisAlignedClip(RectF(x0, bar + 1, divider, rack), D2D1_ANTIALIAS_MODE_PER_PRIMITIVE);
        for (int i = 0; i < 88; ++i) {
            float t = i / 87.f, light = glow[i + 21], alpha = .1f + .65f * t;
            for (int j = 0; j < (i < 13 ? 1 : i < 28 ? 2 : 3); ++j) {
                float a = t + j * .0022f;
                auto p = pt(a, 0), q = pt(a, 1);
                line(p.x, p.y, q.x, q.y, gold, i < 13 ? 2.2f : .75f, alpha * .65f);
                if (light > .01f) line(p.x, p.y, q.x, q.y, gold, 2, light);
                dot(q.x, q.y, 1.6f, gold, alpha);
            }
        }
        for (float u : {1.03f, 1.045f, .94f, .2f}) {
            auto p = pt(0, u);
            for (int j = 1; j <= 96; ++j) {
                auto q = pt(j / 96.f, u);
                line(p.x, p.y, q.x, q.y, gold, u == 1.03f ? 3.f : 1.f, .13f + .28f * j / 96);
                p = q;
            }
        }
        for (float t : {.15f, .32f, .55f, .82f}) {
            auto p = pt(t, 0), q = pt(t, 1.035f);
            line(p.x, p.y, q.x, q.y, background, 9);
            line(p.x, p.y, q.x, q.y, gold, 5, .26f);
        }
        rt->PopAxisAlignedClip();
    }

    void drawRoll(double current) {
        float x = margin, y = bar + 78, w = divider - 2 * margin, h = rack - y - 26;
        float range = float(topNote - bottomNote + 1), duration = float(score->duration + 4.);
        float played = w * float(current) / duration;
        Box b = xywh(x, y, w, h);
        targets[Timeline] = b;
        fill(b, panel, 5);
        for (int i = 1; i < 16; ++i)
            line(x + w * i / 16, y, x + w * i / 16, y + h, stroke, 1, i % 4 ? .38f : .8f);
        for (int i = bottomNote; i <= topNote; ++i) {
            if (i % 12 == 0)
                line(x, y + h * (1 - (i - bottomNote + .5f) / range), x + w,
                     y + h * (1 - (i - bottomNote + .5f) / range), stroke);
        }
        fill(xywh(x, y, played, h), mint, 0, .04f);
        for (const auto& n : roll) {
            float px = x + n.start * w / duration, py = y + h * (1 - (n.key - bottomNote + .5f) / range);
            float len = std::max(1.7f, n.length * w / duration);
            bool playing = px <= x + played && px + len >= x + played && host.playing();
            fill(xywh(px, py - 1.5f, len, 3.0f),
                 playing           ? ink
                 : px < x + played ? mint
                                   : gold,
                 1, playing ? 1.f : .38f + n.velocity * .0048f);
        }
        line(x + played, y, x + played, y + h, ink, 1.6f);
        dot(x + played, y, 4, ink);
        if (inside(b, mx, my)) {
            line(mx, y, mx, y + h, ink, 1, .5f);
            float tx = std::clamp(mx - 30, x, x + w - 60);
            fill(xywh(tx, y + 7, 60, 24), background, 4);
            text(xywh(tx, y + 7, 60, 24), timer((mx - x) * duration / w), 14, ink, center, 3);
        }
    }

    void stage(double current) {
        if (score) {
            auto label = score->title.empty() ? source.stem().wstring() : wide(score->title);
            text(xywh(margin, bar + 13, divider - 360, 52), label, 26, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 2);
            text(xywh(divider - 305, bar + 13, 305 - margin, 52),
                 std::to_wstring(roll.size()) + L" 音   /   譜面 " + timer(score->duration) + L"  +  余韻 4 秒",
                 14, mute, endText);
            drawRoll(current);
        } else {
            strings();
            float mid = (bar + rack) * .5f;
            text(xywh(42, mid - 93, 420, 26), L"A C O U S T I C    /    8 8   K E Y S", 13, gold,
                 DWRITE_TEXT_ALIGNMENT_LEADING, 1);
            text(xywh(40, mid - 59, 480, 72), L"Concert Grand", 51, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 2);
            text(xywh(42, mid + 30, 540, 28), L"鍵盤をクリックするか、PC キーボードで演奏できます。", 15, ink);
            text(xywh(42, mid + 62, 525, 28), L"楽曲を再生するには .piano または MIDI をここにドロップ", 14,
                 mute);
        }
        controls();
    }
    void transport(double pos) {
        float y = rack + 14;
        fill(xywh(0, rack, width, 72), panel);
        line(0, rack, width, rack, stroke);
        button(Open, xywh(margin, y, 136, 44), L"楽曲を開く", !score);
        button(Rewind, xywh(181, y, 44, 44), L"\uE892", false, !!score, 4, 16);
        button(Play, xywh(234, y, 58, 44), host.playing() ? L"\uE769" : L"\uE768", !!score,
               score && host.running(), 4, 17);
        text(xywh(300, y, 170, 44), timer(pos) + L" / " + timer(score ? score->duration + 4 : 0), 16,
             score ? ink : mute, center, 3);
        float x = 477, w = width - margin - x - 264, cy = y + 22;
        line(x, cy, x + w, cy, stroke, 4);
        if (score) {
            float mark = x + w * float(pos / (score->duration + 4));
            line(x, cy, mark, cy, gold, 4);
            dot(mark, cy, 5, gold);
        }
        button(Midi, xywh(width - margin - 241, y, 115, 44), L"MIDI 保存", false, score && !job.valid());
        button(Wav, xywh(width - margin - 115, y, 115, 44), L"WAV 保存", false, score && !job.valid());
        line(0, rack + 72, width, rack + 72, stroke);
    }
    Box progress() const { return xywh(477, rack + 19, width - margin - 477 - 264, 34); }
    void pedalControl(Control id, float x, float y, float w, const wchar_t* label, int value, int latch) {
        Control depth = id == Sustain ? SustainDepth : id == Soft ? SoftDepth : None;
        targets[id] = xywh(x, y, w, depth == None ? 46.f : 26.f);
        if (depth != None) targets[depth] = xywh(x, y + 26, w, 20);
        bool hot = hoverAt(id) || (depth != None && hoverAt(depth));
        fill(xywh(x, y, w, 46), hot ? hover : raised, 6);
        text(xywh(x + 11, y + 2, w - 50, 24), label, 14, latch ? gold : ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        text(xywh(x + w - 42, y + 2, 31, 24), std::to_wstring(value), 15, value ? mint : mute, endText, 3);
        // The meter shows the combined live CC. The handle is the local setting only.
        float a = x + 12, length = w - 24, cy = y + 34;
        line(a, cy, a + length, cy, stroke, 4);
        if (value) line(a, cy, a + length * value / 127.f, cy, mint, 4);
        if (depth != None) {
            line(a + length * .5f, cy - 4, a + length * .5f, cy + 4, mute);
            dot(a + length * latch / 127.f, cy, hoverAt(depth) ? 6.f : 4.f, gold);
        } else {
            dot(a + length * .5f, cy, 3.5f, value >= 64 ? mint : mute);
        }
    }
    void instrumentStrip() {
        float y = rack + 83;
        button(Down, xywh(margin, y + 7, 32, 32), L"−", false, octave > 1, 1, 19);
        text(xywh(64, y + 1, 62, 20), L"基準音", 13, mute, center);
        text(xywh(64, y + 21, 62, 23), L"C" + std::to_wstring(octave), 16, ink, center, 3);
        button(Up, xywh(126, y + 7, 32, 32), L"+", false, octave < 6, 1, 18);
        text(xywh(184, y + 1, 84, 22), L"ベロシティ", 14, mute);
        text(xywh(268, y + 1, 38, 22), std::to_wstring(velocity), 15, gold, endText, 3);
        slider(Velocity, 184, y + 34, 122);
        text(xywh(330, y + 1, 94, 22), L"直近の打鍵", 13, mute, center);
        text(xywh(330, y + 22, 94, 22),
             stats.lastVelocity ? pitch(stats.lastPitch) + L"  " + std::to_wstring(stats.lastVelocity) : L"–",
             16, mint, center, 3);
        float extra = (width - 1180) / 3;
        pedalControl(Soft, 444, y, 122 + extra, L"ソフト", stats.soft, softLatch);
        pedalControl(Sostenuto, 578 + extra, y, 135 + extra, L"ソステヌート", stats.sostenuto, sostenutoLatch);
        pedalControl(Sustain, 725 + 2 * extra, y, 135 + extra, L"サステイン", stats.sustain, damperLatch);
        button(Silence, xywh(width - 300, y + 7, 84, 32), L"全音停止");
        y += 7;
        float x = width - margin - 150;
        text(xywh(x - 20, y, 18, 16), L"L", 11, mute);
        text(xywh(x - 20, y + 16, 18, 16), L"R", 11, mute);
        meter(x, y + 5, stats.left);
        meter(x, y + 21, stats.right);
    }
    void keyboardView() {
        float keyWidth = (width - 2 * margin) / 52, heightWhite = bottom - keyboard;
        targets[Keys] = RectF(margin, keyboard, width - margin, bottom);
        fill(RectF(margin - 2, keyboard - 5, width - margin + 2, keyboard + 2), 0x743b3b);
        int white = 0;
        for (int i = 21; i <= 108; ++i) {
            float x = margin + white * keyWidth;
            if (accidental(i))
                keys[i] = xywh(x - keyWidth * .313f, keyboard, keyWidth * .626f, heightWhite * .615f);
            else {
                keys[i] = xywh(x, keyboard, keyWidth, heightWhite);
                ++white;
            }
        }
        int hot = hitKey(mx, my);
        for (bool black : {false, true}) {
            for (int k = 21; k <= 108; ++k) {
                if (accidental(k) != black) continue;
                Box b = keys[k];
                bool down = stats.keys[k] != 0;
                if (black) {
                    fill(RectF(b.left - 1, b.top, b.right + 3, b.bottom + 4), 0x000000, 2, .34f);
                    fill(b, down ? 0x866443 : 0x090c10, 2);
                    b.left += 1.4f;
                    b.right -= 1.4f;
                    b.bottom -= down ? 3.f : 7.f;
                    fill(b, down ? 0xd6995f : k == hot ? 0x495155 : 0x21272b, 1.5f);
                    line(b.left, b.bottom - 1, b.right, b.bottom - 1, down ? gold : 0x51565a);
                } else {
                    b.left += .5f;
                    b.right -= .5f;
                    fill(b, down ? 0xae7a40 : 0xa7a39b, 2);
                    b.bottom -= down ? 1.5f : 5;
                    fill(b, down ? gold : k == hot ? 0xfff9e9 : 0xefece4, 2);
                    fill(RectF(b.left, b.top, b.right, b.top + 7), background, 0, .1f);
                    if (k % 12 == 0)
                        text(RectF(b.left, b.bottom - 24, b.right, b.bottom), pitch(k), 11, 0x655b50, center,
                             1);
                }
                int pos = k - (octave + 1) * 12;
                if (pos >= 0 && pos < int(std::size(bindings))) {
                    float y = b.bottom - (black ? 25 : 48);
                    text(RectF(b.left - 1, y, b.right + 1, y + 20), wstring(1, cap[pos]), black ? 11 : 13,
                         black ? ink : 0x49433d, center, 1);
                }
            }
        }
    }
    void footer() {
        wstring status;
        Color c = mute;
        if (job.valid()) {
            status = L"書き出し中    " + destination.filename().wstring();
            c = gold;
        } else if (noticeUntil > GetTickCount64()) {
            status = notice;
            c = mint;
        } else if (!host.running()) {
            status = L"オーディオ停止中。出力を選び直してください。  " + wide(host.error());
            c = 0xf58b79;
        } else if (stats.nonFinite) {
            status = L"演算異常を検出し、音源をリセットしました。";
            c = 0xf58b79;
        } else if (stats.drops) {
            status = L"入力が集中したため全音を停止しました。";
            c = gold;
        } else if (hoverAt(Sustain) || hoverAt(SustainDepth) || hoverAt(Soft) || hoverAt(SoftDepth)) {
            status = L"名前で保持・解除　下のバーで深さを調整　金の点は手動設定、緑は演奏中の値";
        } else if (hoverAt(Sostenuto)) {
            status = L"ソステヌート　クリックまたは V で、その瞬間に押している音だけを保持";
        } else if (hoverAt(Velocity)) {
            status = L"PC・マウスの基準ベロシティ　↑ ↓ で微調整　1〜9 で強弱を選択　Shift でアクセント";
        } else {
            for (int k = 21; k <= 108; ++k) {
                if (!stats.keys[k]) continue;
                if (status.empty()) status = L"押鍵中　";
                if (status.size() > 70) {
                    status += L"…";
                    break;
                }
                status += pitch(k) + L"   ";
            }
            if (!status.empty()) c = gold;
            else
                status = L"Z / X   オクターブ     C   ソフト     V   ソステヌート     B   ハーフ     Space   サステイン     "
                         L"Enter   再生・一時停止     Esc   全音停止";
        }
        text(RectF(margin, bottom, width - 380, height), status, 13, c);
        if (host.running()) {
            wstring engine = std::to_wstring(stats.period) + L" frames    /    " +
                             fixed(1.e3 * stats.period / stats.rate) + L" ms    /    DSP  " +
                             fixed(stats.load * 100, 0) + L"%";
            text(RectF(width - 380, bottom, width - margin, height), engine, 14, stats.load > .85 ? gold : mute,
                 endText, 3);
        }
    }
    void draw() {
        RECT area;
        GetClientRect(wnd, &area);
        if (area.right <= 0 || area.bottom <= 0) return;
        scale = std::min(area.right / 1180.f, area.bottom / 710.f);
        width = area.right / scale;
        height = area.bottom / scale;
        divider = width - sidebar;
        bottom = height - 48;
        keyboard = bottom - std::clamp(height * .29f, 200.f, 300.f);
        rack = keyboard - 145;
        begin(wnd, area.right, area.bottom, scale);
        targets.clear();
        double now = host.playing() ? host.position() : offset;
        header();
        stage(now);
        transport(now);
        instrumentStrip();
        keyboardView();
        footer();
        finish();
    }
    int hitKey(float x, float y) const {
        for (bool black : {true, false})
            for (int n = 21; n <= 108; ++n)
                if (accidental(n) == black && inside(keys[n], x, y)) return n;
        return -1;
    }
    Control hit() const {
        if (score && inside(progress(), mx, my)) return Timeline;
        for (auto& [id, rect] : targets)
            if (inside(rect, mx, my)) return id;
        return None;
    }
    void update() {
        if (job.valid() && job.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            job.get();
            say(L"保存しました    " + destination.wstring());
        }
        auto previous = stats;
        stats = host.stats();
        // The audio thread clears all sources on overflow or an invalid sample.
        // Discard cached mouse latches and held shortcuts in the same recovery.
        if (previous.drops != stats.drops || previous.nonFinite != stats.nonFinite) {
            endDrag();
            releaseLocal();
        }
        bool changed = previous.keys != stats.keys || previous.sustain != stats.sustain ||
                       previous.sostenuto != stats.sostenuto || previous.soft != stats.soft ||
                       previous.lastPitch != stats.lastPitch || previous.lastVelocity != stats.lastVelocity;
        for (int i = 21; i <= 108; ++i) {
            glow[i] = stats.keys[i] ? 1.f : glow[i] * .86f;
            if (!score && !stats.keys[i] && glow[i] > .01f) changed = true;
        }
        bool live = host.playing();
        if (!live && wasPlaying) offset = 0;
        if (live || wasPlaying || changed ||
            std::max({stats.left, stats.right, previous.left, previous.right}) > .003f ||
            GetTickCount64() - lastPaint > 400) {
            lastPaint = GetTickCount64();
            InvalidateRect(wnd, nullptr, FALSE);
        }
        wasPlaying = live;
    }

    void playPause() {
        if (!score) return;
        releasePedals();
        if (host.playing()) {
            offset = std::min(score->duration + 4., host.position());
            host.halt();
            wasPlaying = false;
        } else
            host.play(*score, offset);
    }
    int touch(int depth = 0) const {
        int accent = (GetKeyState(VK_SHIFT) & 0x8000) ? 12 : 0;
        return std::clamp(velocity + depth + accent, 1, 127);
    }
    void pianoKey(int key, bool down) {
        for (int i = 0; i < int(std::size(bindings)); ++i)
            if (key == bindings[i]) {
                int n = (octave + 1) * 12 + i;
                pc[n] = down;
                if (mouseNote != n) host.note(n, down ? touch() : 0);
            }
    }
    void sendPedals() {
        auto change = [&](int cc, int& previous, int amount) {
            if (previous == amount) return;
            host.cc(cc, amount);
            previous = amount;
        };
        change(64, sentDamper, space ? 127 : half ? 64 : damperLatch);
        change(66, sentSostenuto, sostenutoKey || sostenutoLatch ? 127 : 0);
        change(67, sentSoft, softKey ? 127 : softLatch);
    }
    void releasePedals() {
        if (dragging == SustainDepth || dragging == SoftDepth) endDrag();
        space = half = softKey = sostenutoKey = sostenutoLatch = false;
        damperLatch = softLatch = 0;
        sendPedals();
    }
    void releaseKeys() {
        if (mouseNote >= 0) host.note(mouseNote, 0);
        mouseNote = -1;
        for (int n = 21; n <= 108; ++n)
            if (pc[n]) {
                host.note(n, 0);
                pc[n] = false;
            }
    }
    void releaseLocal() {
        releaseKeys();
        releasePedals();
    }
    void shift(int delta) {
        releaseKeys();
        octave = std::clamp(octave + delta, 1, 6);
    }
    void panic() {
        endDrag();
        releaseLocal();
        wasPlaying = false;
        offset = 0;
        host.panic();
    }
    void connectMidi(int index, const wstring& selected) {
        midiIndex = -1;
        midiName = L"未接続";
        host.midiInput(index);
        midiIndex = index;
        midiName = selected;
    }
    void start() {
        releaseLocal();
        offset = 0;
        wasPlaying = false;
        host.start(deviceId, preferFast);
        stats = host.stats();
        host.params(settings);
        if (midiIndex >= 0) {
            auto names = Host::midiInputs();
            auto it = std::find(names.begin(), names.end(), midiName);
            if (it != names.end())
                connectMidi(int(it - names.begin()), *it);
            else
                connectMidi(-1, L"未接続");
        }
    }
    void load(const fs::path& path, bool autoplay = false) {
        auto next = std::make_shared<Score>(loadScore(path));
        releaseLocal();
        // The render thread borrows the score. Join before invalidating any pointers.
        if (score) host.stop();
        score = std::move(next);
        source = path;
        roll.clear();
        bottomNote = 60;
        topNote = 60;
        std::array<Event, 128> active{};
        for (const auto& e : score->events) {
            if (e.type == 1)
                active[e.a] = e;
            else if (e.type == 0 && active[e.a].b) {
                const auto& strike = active[e.a];
                bottomNote = std::min(bottomNote, e.a);
                topNote = std::max(topNote, e.a);
                roll.push_back({float(strike.seconds), float(e.seconds - strike.seconds), e.a, strike.b});
                active[e.a] = {};
            }
        }
        bottomNote -= 3;
        topNote += 3;
        if (!host.running()) start();
        if (autoplay) playPause();
    }
    void chooseFile(Control action) {
        bool open = action == Open, midi = action == Midi;
        if (!open && (!score || job.valid())) return;
        std::vector<wchar_t> name(32768);
        if (!open) {
            auto suggestion = source.stem().wstring() + (midi ? L"-export.mid" : L".wav");
            if (suggestion.size() < name.size()) std::copy(suggestion.begin(), suggestion.end(), name.begin());
        }
        OPENFILENAMEW dialog{};
        dialog.lStructSize = sizeof(dialog);
        dialog.hwndOwner = wnd;
        dialog.lpstrFilter = open   ? L"演奏データ (*.piano;*.mid;*.midi)\0*.piano;*.mid;*.midi\0"
                             : midi ? L"MIDI (*.mid)\0*.mid\0"
                                    : L"WAVE (*.wav)\0*.wav\0";
        dialog.lpstrFile = name.data();
        dialog.nMaxFile = DWORD(name.size());
        dialog.lpstrDefExt = open ? L"piano" : midi ? L"mid" : L"wav";
        dialog.Flags = OFN_EXPLORER | OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | OFN_HIDEREADONLY |
                       (open ? OFN_FILEMUSTEXIST : 0);
        dialog.lpstrTitle = open ? L"楽曲を開く" : L"別名で保存  （既存ファイルの上書き不可）";
        if (open) {
            if (GetOpenFileNameW(&dialog)) load(name.data());
        } else if (GetSaveFileNameW(&dialog)) {
            destination = name.data();
            if (fs::exists(destination))
                throw std::runtime_error("同名ファイルがあります。別名で保存してください。");
            job = std::async(std::launch::async, [s = score, p = settings, file = destination, midi] {
                if (midi)
                    saveMidi(*s, file);
                else
                    renderWav(*s, file, p);
            });
        }
    }
    int menu(Control id, const std::vector<wstring>& items, int selected) {
        HMENU popup = CreatePopupMenu();
        if (!popup) throw std::runtime_error("メニューを開けません");
        for (int i = 0; i < int(items.size()); ++i) {
            if (items[i].empty())
                AppendMenuW(popup, MF_SEPARATOR, 0, nullptr);
            else
                AppendMenuW(popup, MF_STRING | (i == selected ? MF_CHECKED : 0), i + 1, items[i].c_str());
        }
        auto b = targets.at(id);
        POINT p{LONG(b.right * scale), LONG((b.bottom + 4) * scale)};
        ClientToScreen(wnd, &p);
        int result = TrackPopupMenu(popup, TPM_RIGHTALIGN | TPM_RETURNCMD, p.x, p.y, 0, wnd, nullptr);
        DestroyMenu(popup);
        return result - 1;
    }
    void setup() {
        switch (menu(
            Setup,
            {L"低遅延を優先", L"標準バッファ", L"", L"出力を再接続", L"動作状況", L"キー操作", L"楽曲を閉じる"},
            preferFast ? 0 : 1)) {
        case 0:
            preferFast = true;
            start();
            break;
        case 1:
            preferFast = false;
            start();
            break;
        case 3:
            start();
            break;
        case 4: {
            const auto& s = stats;
            wstring status = L"WASAPI  •  " + deviceName + L"\n";
            status += s.lowLatency ? L"IAudioClient3" : L"標準";
            status += L"    " + std::to_wstring(s.rate) + L" Hz\n周期  " + std::to_wstring(s.period) +
                      L" frames     バッファ  " + std::to_wstring(s.buffer) + L" frames\n";
            status += L"平均処理負荷  " + fixed(s.averageLoad * 100) + L"%     最大  " +
                      fixed(s.maxLoad * 100) + L"%\n";
            status += L"処理時間超過  " + std::to_wstring(s.overruns) + L"     起床遅延  " +
                      std::to_wstring(s.gaps) + L"\n";
            status += L"出力待ち  " + fixed(s.queuedMs, 2) + L" ms     空バッファ  " +
                      std::to_wstring(s.empty) + L"\n";
            status += L"ピーク制御  " + fixed(100. * s.limited / std::max(1., double(s.frames)), 3) +
                      L"%     演算異常  " + std::to_wstring(s.nonFinite) + L"\n";
            status += L"入力待ち  " + fixed(s.inputMs, 2) + L" ms     入力欠落  " + std::to_wstring(s.drops) +
                      L"\n\n";
            status +=
                L"待ち時間はアプリ内の入力と WASAPI キューの各平均です。\n物理的な入出力の遅延は含みません。";
            MessageBoxW(wnd, status.c_str(), L"オーディオの動作状況", MB_OK);
            break;
        }
        case 5:
            MessageBoxW(wnd,
                        L"A W S E D F T G Y H U J K O L P …    演奏\nZ / X    オクターブ移動\n↑ / ↓    "
                        L"ベロシティ\n1 〜 9    強弱の選択　　Shift ＋ 打鍵    アクセント\n"
                        L"C    ソフト　　V    ソステヌート\nB    ハーフペダル　　Space    サステイン\n"
                        L"Enter    再生・一時停止\nHome    曲頭に戻る\nEsc    "
                        L"全音停止\nCtrl + O    楽曲を開く\nCtrl + M / Ctrl + W    MIDI / WAV "
                        L"保存\n\nペダル名で保持・解除、下のバーで深さを調整します。\n"
                        L"鍵盤の手前を押すほど強い音になります。\nピアノロールをクリックすると再生位置"
                        L"を移動します。",
                        L"キー操作", MB_OK);
            break;
        case 6:
            if (score) {
                host.stop();
                score.reset();
                roll.clear();
                source.clear();
                start();
            }
            break;
        }
    }
    void activate(Control id) {
        switch (id) {
        case Output: {
            auto devices = Host::devices();
            std::vector<wstring> names;
            int selected = -1;
            for (const auto& d : devices) {
                if (d.id == deviceId) selected = int(names.size());
                names.push_back(d.name);
            }
            int pos = menu(id, names, selected);
            if (pos >= 0) {
                deviceName = devices[pos].name;
                deviceId = devices[pos].id;
                start();
            }
            break;
        }
        case Input: {
            auto names = Host::midiInputs();
            names.insert(names.begin(), L"未接続");
            int pos = menu(id, names, midiIndex + 1);
            if (pos >= 0) connectMidi(pos - 1, names[pos]);
            break;
        }
        case Setup:
            setup();
            break;
        case Open:
        case Midi:
        case Wav:
            chooseFile(id);
            break;
        case Play:
            playPause();
            break;
        case Rewind:
            if (!score) break;
            releasePedals();
            offset = 0;
            if (host.playing()) host.play(*score);
            break;
        case Timeline: {
            if (!score) break;
            releasePedals();
            Box area = inside(progress(), mx, my) ? progress() : targets.at(Timeline);
            offset = std::clamp((mx - area.left) / (area.right - area.left), 0.f, 1.f) * (score->duration + 4.);
            if (host.playing()) host.play(*score, offset);
            break;
        }
        case Soft:
            softLatch = softLatch ? 0 : 127;
            sendPedals();
            break;
        case Sostenuto:
            sostenutoLatch = !sostenutoLatch;
            sendPedals();
            break;
        case Sustain:
            damperLatch = damperLatch ? 0 : 127;
            sendPedals();
            break;
        case Silence:
            panic();
            break;
        case Down:
            shift(-1);
            break;
        case Up:
            shift(1);
            break;
        case Reset:
            releasePedals();
            settings = {};
            host.params(settings);
            break;
        default:
            if ((id >= Gain && id <= Velocity) || id == SoftDepth || id == SustainDepth || id == Keys) {
                dragging = id;
                SetCapture(wnd);
                drag();
            }
        }
    }
    void drag() {
        if (dragging == Keys) {
            int n = hitKey(mx, my);
            if (n == mouseNote) return;
            if (mouseNote >= 0 && !pc[mouseNote]) host.note(mouseNote, 0);
            mouseNote = n;
            if (n >= 0) {
                float position = (my - keys[n].top) / (keys[n].bottom - keys[n].top);
                host.note(n, touch(int(std::lround((position - .5f) * 74))));
            }
        } else if (dragging == SoftDepth || dragging == SustainDepth) {
            Box b = targets.at(dragging);
            float t = std::clamp((mx - b.left - 12) / (b.right - b.left - 24), 0.f, 1.f);
            (dragging == SoftDepth ? softLatch : damperLatch) = int(t * 127 + .5f);
            sendPedals();
        } else if (dragging != None) {
            Box b = targets.at(dragging);
            float t = std::clamp((mx - b.left) / (b.right - b.left), 0.f, 1.f);
            if (dragging == Gain)
                settings.gain = t * 2;
            else if (dragging == Bright)
                settings.brightness = .5f + t;
            else if (dragging == Res)
                settings.resonance = t * 2;
            else if (dragging == Room)
                settings.room = t * 2;
            else if (dragging == Velocity) {
                velocity = 1 + int(t * 126 + .5f);
                return;
            }
            host.params(settings);
        }
    }
    void endDrag() {
        if (mouseNote >= 0 && !pc[mouseNote]) host.note(mouseNote, 0);
        mouseNote = -1;
        dragging = None;
        if (GetCapture() == wnd) ReleaseCapture();
    }
    void key(int code, bool down) {
        if (down && (GetKeyState(VK_CONTROL) & 0x8000)) {
            if (code == 'O')
                chooseFile(Open);
            else if (code == 'M')
                chooseFile(Midi);
            else if (code == 'W')
                chooseFile(Wav);
            return;
        }
        if (code == VK_SPACE || code == 'B' || code == 'V' || code == 'C') {
            if (code == VK_SPACE) space = down;
            if (code == 'B') half = down;
            if (code == 'V') sostenutoKey = down;
            if (code == 'C') softKey = down;
            sendPedals();
            return;
        }
        if (down) {
            if (code >= '1' && code <= '9') {
                constexpr int levels[] = {20, 32, 45, 60, 75, 88, 101, 114, 126};
                velocity = levels[code - '1'];
                return;
            }
            switch (code) {
            case VK_RETURN:
                playPause();
                return;
            case VK_HOME:
                activate(Rewind);
                return;
            case VK_ESCAPE:
                panic();
                return;
            case 'Z':
                shift(-1);
                return;
            case 'X':
                shift(1);
                return;
            case VK_UP:
                velocity = std::min(127, velocity + 5);
                return;
            case VK_DOWN:
                velocity = std::max(1, velocity - 5);
                return;
            }
        }
        pianoKey(code, down);
    }

    LRESULT handle(UINT message, WPARAM w, LPARAM l) {
        switch (message) {
        case WM_GETMINMAXINFO: {
            auto& size = reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize;
            size.x = 840;
            size.y = 530;
            return 0;
        }
        case WM_DPICHANGED: {
            auto& b = *reinterpret_cast<const RECT*>(l);
            SetWindowPos(wnd, nullptr, b.left, b.top, b.right - b.left, b.bottom - b.top,
                         SWP_NOZORDER | SWP_NOACTIVATE);
            return 0;
        }
        case WM_TIMER:
            update();
            return 0;
        case WM_ERASEBKGND:
            return TRUE;
        case WM_SIZE:
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_PAINT: {
            PAINTSTRUCT p;
            BeginPaint(wnd, &p);
            try {
                draw();
            } catch (...) {
                EndPaint(wnd, &p);
                DestroyWindow(wnd);
                throw;
            }
            EndPaint(wnd, &p);
            return 0;
        }
        case WM_DROPFILES: {
            HDROP h = reinterpret_cast<HDROP>(w);
            std::vector<wchar_t> path(32768);
            auto length = DragQueryFileW(h, 0, path.data(), UINT(path.size()));
            DragFinish(h);
            if (length) load(path.data());
            return 0;
        }
        case WM_MOUSEMOVE:
        case WM_LBUTTONDOWN:
            mx = GET_X_LPARAM(l) / scale;
            my = GET_Y_LPARAM(l) / scale;
            if (message == WM_LBUTTONDOWN)
                activate(hit());
            else {
                TRACKMOUSEEVENT tracking{sizeof(tracking), TME_LEAVE, wnd, 0};
                TrackMouseEvent(&tracking);
                if (dragging != None) drag();
                SetCursor(LoadCursorW(nullptr, hit() != None ? IDC_HAND : IDC_ARROW));
            }
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_MOUSELEAVE:
            if (dragging == None) mx = my = -1;
            return 0;
        case WM_LBUTTONUP:
        case WM_CAPTURECHANGED:
            endDrag();
            return 0;
        case WM_KEYDOWN:
            if (!(l & (1L << 30))) key(int(w), true);
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_KEYUP:
            key(int(w), false);
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_KILLFOCUS:
            endDrag();
            releaseLocal();
            return 0;
        case WM_CLOSE:
            if (job.valid()) {
                MessageBoxW(wnd, L"保存完了後に閉じられます。", title, MB_OK);
                return 0;
            }
            DestroyWindow(wnd);
            return 0;
        case WM_DESTROY:
            KillTimer(wnd, 1);
            PostQuitMessage(0);
            return 0;
        }
        return DefWindowProcW(wnd, message, w, l);
    }
    static LRESULT CALLBACK dispatch(HWND h, UINT message, WPARAM w, LPARAM l) {
        Window* self = reinterpret_cast<Window*>(GetWindowLongPtrW(h, GWLP_USERDATA));
        if (message == WM_NCCREATE) {
            self = static_cast<Window*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);
            self->wnd = h;
            SetWindowLongPtrW(h, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
        }
        if (!self) return DefWindowProcW(h, message, w, l);
        try {
            return self->handle(message, w, l);
        } catch (const std::exception& e) {
            self->alert(e);
            return 0;
        }
    }
    int run(HINSTANCE app, int show) {
        WNDCLASSW wc{};
        wc.lpfnWndProc = dispatch;
        wc.hInstance = app;
        wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        wc.hIcon = LoadIconW(nullptr, IDI_APPLICATION);
        wc.lpszClassName = L"AtelierPhysicalPiano";
        if (!RegisterClassW(&wc)) throw std::runtime_error("ウィンドウ登録に失敗しました");
        RECT work{};
        SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0);
        float dpi = GetDpiForSystem() / 96.f;
        int winWidth = std::min(int(width * dpi), int(work.right - work.left) * 95 / 100);
        int winHeight = std::min(int((height + 40) * dpi), int(work.bottom - work.top) * 95 / 100);
        if (!CreateWindowExW(WS_EX_ACCEPTFILES, wc.lpszClassName, title, WS_OVERLAPPEDWINDOW,
                             (work.left + work.right - winWidth) / 2, (work.top + work.bottom - winHeight) / 2,
                             winWidth, winHeight, nullptr, nullptr, app, this))
            throw std::runtime_error("ウィンドウを作成できません");
        try {
            start();
        } catch (const std::exception& e) {
            say(wide(e.what()));
        }
        ShowWindow(wnd, show);
        SetTimer(wnd, 1, 33, nullptr);
        int count{};
        LPWSTR* args = CommandLineToArgvW(GetCommandLineW(), &count);
        if (args) {
            bool play = count == 3 && wstring(args[1]) == L"--play";
            fs::path file = play ? args[2] : count == 2 ? args[1] : L"";
            LocalFree(args);
            if (!file.empty()) {
                try {
                    load(file, play);
                } catch (const std::exception& e) {
                    alert(e);
                }
            }
        }
        MSG msg{};
        while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        return int(msg.wParam);
    }
};
} // namespace

int WINAPI wWinMain(HINSTANCE app, HINSTANCE, PWSTR, int show) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    HRESULT com = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    int result = 1;
    try {
        Window main;
        result = main.run(app, show);
    } catch (const std::exception& e) {
        MessageBoxW(nullptr, wide(e.what()).c_str(), title, MB_ICONERROR);
    }
    if (SUCCEEDED(com)) CoUninitialize();
    return result;
}
