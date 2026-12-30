#include "view.h"
#include "instrument.h"
#include "windows/host.h"
#include <dwrite.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace piano::desktop {
using Microsoft::WRL::ComPtr;
using namespace D2D1;
using std::wstring;
using Color = unsigned;
constexpr Color background = 0x101518, panel = 0x181f22, raised = 0x232d31, hover = 0x2d393d, stroke = 0x344044,
                ink = 0xf3f0e8, mute = 0xaab7b8, gold = 0xefc58b, mint = 0x87d9bd, sky = 0x8acbff;
constexpr auto center = DWRITE_TEXT_ALIGNMENT_CENTER, endText = DWRITE_TEXT_ALIGNMENT_TRAILING;

wstring wide(const std::string& text) {
    int n = MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), nullptr, 0);
    wstring result(n, L' ');
    if (n) MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), result.data(), n);
    return result;
}
wstring fixed(double value, int precision) {
    wchar_t text[64];
    swprintf_s(text, L"%.*f", precision, value);
    return text;
}
wstring timer(double sec) {
    wchar_t text[32];
    swprintf_s(text, L"%02d:%02d", int(sec) / 60, int(sec) % 60);
    return text;
}
wstring pitch(int n) {
    constexpr const wchar_t* names[] = {L"C",  L"C♯", L"D",  L"D♯", L"E",  L"F",
                                        L"F♯", L"G",  L"G♯", L"A",  L"A♯", L"B"};
    return names[n % 12] + std::to_wstring(n / 12 - 1);
}
void checked(HRESULT hr) {
    if (hr == D2DERR_RECREATE_TARGET) throw RecreateTarget{};
    if (FAILED(hr)) throw std::runtime_error("Direct2D の初期化に失敗しました");
}

struct PianoView::Canvas {
    Instrument instrument;
    ComPtr<ID2D1Factory> graphics;
    ComPtr<IDWriteFactory> fonts;
    ComPtr<ID2D1HwndRenderTarget> window;
    ComPtr<ID2D1RenderTarget> rt;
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
                                                     HwndRenderTargetProperties(wnd, SizeU(w, h)), &window));
            rt = window;
        } else if (rt->GetPixelSize().width != w || rt->GetPixelSize().height != h) {
            checked(window->Resize(SizeU(w, h)));
        }
        beginScene(scale);
    }
    void beginScene(float scale) {
        if (!brush) {
            checked(rt->CreateSolidColorBrush(ColorF(0), &brush));
            rt->SetDpi(96, 96);
            rt->SetTextAntialiasMode(D2D1_TEXT_ANTIALIAS_MODE_CLEARTYPE);
        }
        rt->BeginDraw();
        rt->SetTransform(Matrix3x2F::Scale(scale, scale));
        rt->Clear(ColorF(background));
    }
    void discardTarget() {
        instrument = {};
        brush.Reset();
        rt.Reset();
        window.Reset();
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

// A scene is a short-lived, read-only view of the controller state. Only
// rendering resources and hit targets are updated while painting.
struct PianoView::Scene {
    Canvas& canvas;
    Layout& layout;
    const ViewState& ui;
    const Frame& frame;

    bool hoverAt(Control id) {
        auto target = layout.targets.find(id);
        return target != layout.targets.end() &&
               (ui.dragging == id || (ui.dragging == None && inside(target->second, ui.mx, ui.my)));
    }
    void button(Control id, Box b, const wstring& label, bool on = false, bool enabled = true, int style = 1,
                int px = 14) {
        if (enabled) layout.targets[id] = b;
        bool hot = enabled && hoverAt(id);
        canvas.fill(b, on ? (hot ? 0xffdfad : gold) : hot ? hover : raised, 6, enabled ? 1.f : .5f);
        canvas.text(b, label, px, !enabled ? 0x768080 : on ? background : ink, center, style);
    }
    void chooser(Control id, Box b, const wstring& label, const wstring& selected) {
        layout.targets[id] = b;
        canvas.fill(b, hoverAt(id) ? hover : raised, 6);
        canvas.text(RectF(b.left + 13, b.top, b.left + 64, b.bottom), label, 13, mute,
                    DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        canvas.text(RectF(b.left + 60, b.top, b.right - 32, b.bottom), selected, 14, ink,
                    DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        canvas.text(RectF(b.right - 26, b.top, b.right - 8, b.bottom), L"\uE70D", 12, mute, center, 4);
    }
    void header() {
        for (int i = 0; i < 7; ++i) {
            float x = margin + i * 4.5f, y = 20.f + i * i * .55f;
            canvas.line(x, y, x, 55, gold, 2.5f);
        }
        canvas.text(xywh(78, 0, 144, bar), L"Atelier", 31, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 2);
        canvas.line(196, 25, 196, 51, stroke);
        bool guided = !ui.tour.cues.empty() && !ui.editing;
        if (guided)
            button(Guide, xywh(343, 18, 127, 40),
                   ui.tour.enabled ? L"ガイド中  F9" : L"見どころ  F9", ui.tour.enabled);
        else
            canvas.text(xywh(215, 0, 135, bar), L"PHYSICAL  PIANO", 14, mute, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        button(Inside, xywh(guided ? 215.f : 356.f, 18, 114, 40),
               ui.interior ? (frame.editor.score() ? L"ピアノロール" : L"演奏画面") : L"内部を見る  F4");
        float right = layout.width - margin;
        canvas.dot(right - 664, 38, 4, frame.running ? mint : 0xf58b79);
        canvas.text(xywh(right - 650, 0, 115, bar),
                    frame.running ? fixed(frame.stats.rate / 1000., frame.stats.rate % 1000 ? 1 : 0) + L" kHz"
                                  : L"出力停止",
                    14, ink);
        chooser(Output, xywh(right - 553, 17, 270, 42), L"出力", ui.deviceName);
        chooser(Input, xywh(right - 272, 17, 220, 42), L"MIDI", ui.midiName);
        button(Setup, xywh(right - 42, 17, 42, 42), L"\uE713", false, true, 4, 18);
        canvas.line(0, bar, layout.width, bar, stroke);
    }

    void meter(float x, float y, float value) {
        float t = std::clamp((20 * std::log10(std::max(1.e-4f, value)) + 48) / 48, 0.f, 1.f);
        for (int i = 0; i < 30; ++i)
            canvas.fill(xywh(x + 5 * i, y, 3, 6), i < t * 30 ? i < 24   ? mint
                                                               : i < 29 ? gold
                                                                        : 0xff8871
                                                             : stroke);
    }
    float normalized(Control id) const {
        if (id == Gain) return ui.settings.gain * .5f;
        if (id == Bright) return ui.settings.brightness - .5f;
        if (id == Dynamics) return (ui.settings.dynamics - .6f) / .8f;
        if (id == Res) return ui.settings.resonance * .5f;
        if (id == Room) return ui.settings.room * .5f;
        return (ui.velocity - 1) / 126.f;
    }
    void slider(Control id, float x, float y, float w) {
        float pos = normalized(id);
        const float pad = id == Dynamics ? 7.f : 0.f;
        Box rect = xywh(x - pad, y - 13, w + 2 * pad, 26);
        layout.targets[id] = rect;
        canvas.line(x, y, x + w, y, stroke, 3);
        canvas.line(x, y, x + w * pos, y, gold, 3);
        canvas.line(x + w * .5f, y + 5, x + w * .5f, y + 8, mute);
        canvas.dot(x + w * pos, y, hoverAt(id) ? 7.f : 5.f, gold);
    }
    void controls() {
        canvas.fill(RectF(layout.divider, bar + 1, layout.width, layout.rack), panel);
        float x = layout.divider + 26, w = sidebar - 26 - margin;
        canvas.text(xywh(x, bar + 8, 120, 30), L"音色設定", 17, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        layout.targets[Reset] = xywh(layout.width - margin - 100, bar + 8, 100, 30);
        canvas.text(layout.targets[Reset], L"リセット", 13, hoverAt(Reset) ? gold : mute, endText);
        constexpr const wchar_t* labels[] = {L"音量", L"明るさ", L"強弱幅", L"共鳴", L"残響"};
        const float row = (layout.rack - bar - 49) / std::size(labels);
        for (int i = 0; i < int(std::size(labels)); ++i) {
            float y = bar + 44 + i * row;
            Control id = Control(Gain + i);
            canvas.text(xywh(x, y, 130, 18), labels[i], 14, ink);
            float amount = id == Bright     ? ui.settings.brightness
                           : id == Dynamics ? ui.settings.dynamics
                                            : normalized(id) * 2;
            canvas.text(xywh(x + w - 76, y, 76, 18), fixed(amount * 100, 0) + L"%", 14, gold, endText, 3);
            slider(id, x, y + std::min(34.f, row * .70f), w);
        }
    }

    // Perspective sketch of the string fan. Each canvas.line group responds to a key.
    void strings() {
        const float x0 = layout.divider * .32f, w = layout.divider - x0, y0 = bar, h = layout.rack - bar;
        auto pt = [&](float t, float u) {
            float arch = .56f + .28f * std::cos(3.14f * t) + .15f * std::sin(6.28f * t);
            float x = .06f + .92f * t + u * (.34f - .24f * t);
            float y = 1.18f - .19f * t - u * (.18f + 1.06f * arch);
            return Point2F(x0 + x * w, y0 + y * h);
        };
        canvas.rt->PushAxisAlignedClip(RectF(x0, bar + 1, layout.divider, layout.rack),
                                       D2D1_ANTIALIAS_MODE_PER_PRIMITIVE);
        for (int i = 0; i < 88; ++i) {
            float t = i / 87.f, light = ui.glow[i + 21], alpha = .1f + .65f * t;
            for (int j = 0; j < (i < 13 ? 1 : i < 28 ? 2 : 3); ++j) {
                float a = t + j * .0022f;
                auto p = pt(a, 0), q = pt(a, 1);
                canvas.line(p.x, p.y, q.x, q.y, gold, i < 13 ? 2.2f : .75f, alpha * .65f);
                if (light > .01f) canvas.line(p.x, p.y, q.x, q.y, gold, 2, light);
                canvas.dot(q.x, q.y, 1.6f, gold, alpha);
            }
        }
        for (float u : {1.03f, 1.045f, .94f, .2f}) {
            auto p = pt(0, u);
            for (int j = 1; j <= 96; ++j) {
                auto q = pt(j / 96.f, u);
                canvas.line(p.x, p.y, q.x, q.y, gold, u == 1.03f ? 3.f : 1.f, .13f + .28f * j / 96);
                p = q;
            }
        }
        for (float t : {.15f, .32f, .55f, .82f}) {
            auto p = pt(t, 0), q = pt(t, 1.035f);
            canvas.line(p.x, p.y, q.x, q.y, background, 9);
            canvas.line(p.x, p.y, q.x, q.y, gold, 5, .26f);
        }
        canvas.rt->PopAxisAlignedClip();
    }

    void rollNotes(Box b, double current, double start, double finish) {
        const auto [bottomNote, topNote] = rollRange(frame.editor);
        const float x = b.left, y = b.top, w = b.right - x, h = b.bottom - y;
        const float range = float(topNote - bottomNote + 1);
        const double duration = finish - start;
        const bool inRange = start <= current && current <= finish;
        const float played = inRange ? w * float((current - start) / duration) : 0;
        canvas.fill(b, panel, 5);
        for (int i = 1; i < 16; ++i)
            canvas.line(x + w * i / 16, y, x + w * i / 16, y + h, stroke, 1, i % 4 ? .38f : .8f);
        for (int i = bottomNote; i <= topNote; ++i) {
            if (i % 12 == 0)
                canvas.line(x, y + h * (1 - (i - bottomNote + .5f) / range), x + w,
                            y + h * (1 - (i - bottomNote + .5f) / range), stroke);
        }
        canvas.fill(xywh(x, y, played, h), mint, 0, .04f);
        for (const auto& n : frame.editor.notes()) {
            if (n.start >= finish) break;
            if (n.start + n.length < start) continue;
            float px = x + float((std::max(n.start, start) - start) / duration) * w;
            float py = y + h * (1 - (n.key - bottomNote + .5f) / range);
            float end = x + float((std::min(n.start + n.length, finish) - start) / duration) * w;
            float len = std::clamp(end - px, 1.7f, w);
            bool playing = inRange && n.start <= current && n.start + n.length >= current && frame.playing;
            canvas.fill(xywh(px, py - 1.5f, len, 3.0f),
                        playing           ? ink
                        : px < x + played ? mint
                                          : gold,
                        1, playing ? 1.f : (ui.editing ? .18f : .38f) + n.velocity * .0048f);
        }
        if (inRange) {
            canvas.line(x + played, y, x + played, y + h, ink, 1.6f);
            canvas.dot(x + played, y, 4, ink);
        }
    }
    void drawRoll(double current) {
        const auto [bottomNote, topNote] = rollRange(frame.editor);
        float x = margin, y = bar + (ui.editing ? 62 : 78), w = layout.divider - 2 * margin;
        float h = ui.editing ? (layout.rack - y - 12) * .32f : layout.rack - y - 26;
        float range = float(topNote - bottomNote + 1), duration = float(frame.editor.score()->duration + 4.);
        Box b = xywh(x, y, w, h);
        layout.targets[ui.editing ? Overview : Timeline] = b;
        rollNotes(b, current, 0, frame.editor.score()->duration + 4.);
        if (ui.editing) {
            const auto& note = frame.editor.notes()[ui.noteIndex];
            float px = x + w * float(note.start) / duration;
            float py = y + h * (1 - (note.key - bottomNote + .5f) / range);
            canvas.dot(px, py, 6, background);
            canvas.dot(px, py, 4, gold);
        }
        if (inside(b, ui.mx, ui.my) && ui.dragging == None) {
            canvas.line(ui.mx, y, ui.mx, y + h, ink, 1, .5f);
            float tx = std::clamp(ui.mx - 30, x, x + w - 60);
            canvas.fill(xywh(tx, y + 7, 60, 24), background, 4);
            canvas.text(xywh(tx, y + 7, 60, 24), timer((ui.mx - x) * duration / w), 14, ink, center, 3);
        }
    }

    void velocityLane() {
        const auto& roll = frame.editor.notes();
        layout.reveal(ui.noteIndex, int(roll.size()));
        Box b = layout.targets.at(Overview);
        b.top = b.bottom + 10;
        b.bottom = layout.rack - 12;
        layout.targets[Lane] = b;
        canvas.fill(b, panel, 5);
        const float step = (b.right - b.left) / layout.capacity();
        float y = b.top + 28, baseline = b.bottom - 27;
        for (float ratio : {.25f, .5f, .75f})
            canvas.line(b.left, y + (baseline - y) * ratio, b.right, y + (baseline - y) * ratio, stroke, 1,
                        .6f);
        // Deliberately one column per attack, not per timestamp. Even a chord
        // occupying one pixel in the overview can be edited voice by voice.
        for (int i = layout.firstVisible;
             i < std::min(int(roll.size()), layout.firstVisible + layout.capacity()); ++i) {
            const auto& n = roll[i];
            float x = b.left + step * (i - layout.firstVisible);
            bool picked = i == ui.noteIndex;
            bool hot = ui.dragging == None && inside(b, ui.mx, ui.my) && layout.columnAt(b, ui.mx) == i;
            int v = picked ? selectedValue() : n.velocity;
            if (picked || hot)
                canvas.fill(xywh(x + 2, b.top, step - 4, b.bottom - b.top), picked ? 0x3b342b : hover, 5);
            Color color = picked ? gold : hot ? ink : mint;
            canvas.text(xywh(x, b.top, step, 25), std::to_wstring(v), 15, picked ? gold : ink, center, 3);
            canvas.text(xywh(x, baseline, step, 27), pitch(n.key), 14, picked ? gold : mute, center, 1);
            float px = x + step * .5f, level = baseline - 3 - (baseline - y - 3) * v / 127.f;
            canvas.fill(RectF(px - 6, level, px + 6, baseline), color, 3, picked ? 1.f : .72f);
            if (i > layout.firstVisible && n.start == roll[i - 1].start)
                canvas.line(x - step * .5f, b.bottom - 3, px, b.bottom - 3, mint, 2);
            if (v != n.saved) canvas.dot(x + step - 7, b.top + 12, 2.2f, gold);
        }
    }
    void inspector() {
        const auto& roll = frame.editor.notes();
        const auto& n = roll[ui.noteIndex];
        const float x = layout.divider + 26, w = sidebar - 26 - margin;
        const int v = selectedValue();
        const float y = bar + 13;
        canvas.fill(RectF(layout.divider, bar + 1, layout.width, layout.rack), panel);
        button(PreviousNote, xywh(x, y, 36, 35), L"\uE76B", false, ui.noteIndex > 0, 4);
        button(NextNote, xywh(x + w - 36, y, 36, 35), L"\uE76C", false, ui.noteIndex + 1 < int(roll.size()), 4);
        canvas.text(xywh(x + 40, y, w - 80, 35), pitch(n.key), 25, ink, center, 1);
        canvas.text(xywh(x, y + 39, w, 24),
                    std::to_wstring(ui.noteIndex + 1) + L" / " + std::to_wstring(roll.size()) + L"     " +
                        fixed(n.start, 3) + L" s",
                    14, mute, center, 3);
        canvas.line(x, y + 70, x + w, y + 70, stroke);
        float mid = (y + 70 + layout.rack - 64) * .5f;
        canvas.text(xywh(x, mid - 38, 150, 32), L"ベロシティ", 15, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        auto field = layout.targets[NoteValue] = xywh(x + w - 68, mid - 38, 68, 32);
        canvas.fill(field, ui.numberEntry ? gold : hoverAt(NoteValue) ? hover : background, 5);
        canvas.text(field, ui.numberEntry ? ui.digits + L"|" : std::to_wstring(v), 19,
                    ui.numberEntry ? background : gold, center, 3);
        float cy = mid + 12, mark = x + w * (v - 1) / 126.f;
        layout.targets[NoteSlider] = xywh(x, cy - 12, w, 28);
        canvas.line(x, cy, x + w, cy, stroke, 4);
        canvas.line(x, cy, mark, cy, gold, 4);
        canvas.dot(mark, cy, hoverAt(NoteSlider) ? 7.f : 5.f, gold);
        canvas.text(xywh(x, cy + 6, 62, 23), L"1   pp", 13, mute, DWRITE_TEXT_ALIGNMENT_LEADING, 3);
        canvas.text(xywh(x + w - 62, cy + 6, 62, 23), L"ff   127", 13, mute, endText, 3);
        button(Preview, xywh(x, layout.rack - 54, 85, 38), L"試聴", ui.previewKey >= 0, frame.running);
        button(PlaySelection, xywh(x + 95, layout.rack - 54, w - 95, 38), L"ここから再生", false,
               frame.running);
    }
    void boardLegend(const Mechanism& mechanism) {
        // Label the empty space above the treble bend.
        Box a = layout.grand();
        float k = (a.right - a.left) / 560, sy = (a.bottom - a.top) / 300;
        float right = a.right - 20 * k, top = a.top + 12 * sy;
        const auto* score = frame.editor.score();
        auto title = score ? (score->title.empty() ? ui.source.stem().wstring() : wide(score->title))
                           : L"Concert Grand";
        // The full title and subtitle remain available on the roll.
        if (auto mark = title.find(L" • "); mark != wstring::npos) title.resize(mark);
        if (frame.editor.dirty()) title = L"* " + title;
        canvas.text(xywh(right - 242 * k, top, 242 * k, 32), title, score ? 16 : 23, ink, endText, 2);
        const unsigned held = capturedDampers(mechanism);
        const bool sostenuto = held || mechanism.sostenuto >= .5f;
        const auto hint = !sostenuto ? wstring(L"弦をクリックして固定")
                           : held ? L"中央ペダルで " + std::to_wstring(held) + L" 鍵を保持"
                                  : wstring(L"中央ペダル　保持なし");
        canvas.text(xywh(right - 180 * k, top + 34, 180 * k, 22), hint, 13, held ? 0xfa9960 : mute, endText);
        auto legend = [&](float at, const wchar_t* name, Color c) {
            canvas.dot(right - at, top + 72, 3, c);
            canvas.text(xywh(right - at + 10, top + 60, 68, 24), name, 13, c);
        };
        legend(ui.showResonance ? 178.f : 128.f, L"主弦", mint);
        if (ui.showResonance) legend(128, L"共鳴", sky);
        legend(76, L"中央ペダル", 0xfa9960);
    }

    void unisonPlot() {
        const auto& s = frame.stats;
        const auto* u = s.unison(ui.focusKey);
        const auto& key = s.mechanism.courses[ui.focusKey - 21];
        const int mode = ui.partial;
        const Interference wave(u, mode);
        const Box a = layout.grand();
        const float left = a.left + 11, right = a.right - 11, top = a.top + 5;
        const float h = a.bottom - top - 4, w = right - left;
        const float plot = left + w * .385f, span = right - plot;
        canvas.text(xywh(left, top, 116, 31), L"弦の重なり", 21, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        canvas.text(xywh(left + 121, top, 78, 31), pitch(ui.focusKey), 19, gold, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        constexpr const wchar_t* tabs[] = {L"基音", L"第2部分音", L"第3部分音", L"第4部分音"};
        for (int i = 0; i < 4; ++i)
            button(Control(FirstMode + i), xywh(right - (4 - i)*82 + 5, top + 1, 77, 29), tabs[i],
                   mode == i, true, 1, 13);
        canvas.line(left, top + 40, right, top + 40, stroke);
        constexpr Color colors[] = {0xffba7f, 0x8ccfff, 0xdbabff};
        const float cx = left + (plot - left - 20)*.5f, cy = top + (h - 10)*.5f;
        const float radius = std::min((h - 135)*.49f, (plot - left - 43)*.5f);
        // Rotate away the carrier. Concentric reference rings show half
        // and full radius, with the longest wire vector filling the dial.
        canvas.dot(cx, cy, radius, 0x151f23);
        for (float r : {radius * .5f, radius})
            canvas.rt->DrawEllipse(Ellipse(Point2F(cx, cy), r, r), canvas.paint(0x3d4e54), 1.f);
        for (int i = 0; i < 24; ++i) {
            const float phase = i * 3.14159265f / 12;
            const float x = std::cos(phase), y = std::sin(phase);
            const float r = radius - (i % 6 ? 4.f : 8.f);
            canvas.line(cx + radius*x, cy + radius*y, cx + r*x, cy + r*y, mute, 1, i % 6 ? .4f : .84f);
        }
        canvas.line(cx - radius, cy, cx + radius, cy, stroke);
        canvas.line(cx, cy - radius, cx, cy + radius, stroke);
        auto speed = [](float value) -> wstring {
            if (value > 0 && value < .0005f) return L"<0.001 m/s";
            return fixed(value, 3) + L" m/s";
        };
        auto wireRow = [&](int j, float value, float y) {
            const float width = span - 218;
            canvas.dot(plot + 5, y + 11, 3.5f, colors[j]);
            canvas.text(xywh(plot + 15, y, 50, 22), L"弦 " + std::to_wstring(j + 1), 14, ink);
            float x = plot + 59;
            canvas.line(x, y + 11, x + width, y + 11, raised, 4);
            if (wave.active())
                canvas.line(x, y + 11, x + width*value/wave.largest, y + 11, colors[j], 4);
            canvas.text(xywh(right - 156, y, 92, 22),
                        wave.active() ? speed(value) : L"–", 14, ink, endText, 3);
            if (value < Interference::threshold) return;
            int angle = int(std::round(wave.angle[j] * 57.29578f));
            canvas.text(xywh(right - 62, y, 62, 22), (angle > 0 ? L"+" : L"") + std::to_wstring(angle) + L"°",
                        14, colors[j], endText, 3);
            float r = radius * value / wave.largest;
            float xx = cx + r * std::cos(wave.angle[j]), yy = cy - r * std::sin(wave.angle[j]);
            // Nested endpoints keep coincident, nearly in-phase wires visible.
            canvas.line(cx, cy, xx, yy, colors[j], 3.5f - j, .93f);
            canvas.dot(xx, yy, 6.f - j*1.6f, colors[j]);
        };
        for (int j = 0; j < key.wires; ++j)
            wireRow(j, wave.magnitude[j], top + 48 + (3 - key.wires)*13.f + j*26.f);
        canvas.dot(cx, cy, 3.5f, ink);
        auto label = wave.active() ? L"弦 " + std::to_wstring(wave.reference + 1) + L" を基準にした位相"
                                   : wstring(L"弦の相対位相");
        canvas.text(xywh(left, cy + radius + 9, plot - left - 20, 24), label, 13, mute, center);
        canvas.text(xywh(left, cy + radius + 34, plot - left - 20, 24),
                    wave.active() ? (key.wires > 1 ? L"合成  " + speed(wave.combined) : wstring(L"単弦"))
                                  : wstring(L"–"),
                    16, mint, center, 1);

        const float y = top + 128, base = top + h - 26, height = base - y - 46;
        canvas.line(plot, y + 12, plot + 16, y + 12, mute, 1.5f);
        canvas.text(xywh(plot + 23, y, 80, 24), L"振幅の和", 13, mute);
        canvas.line(plot + 101, y + 12, plot + 117, y + 12, mint, 2.5f);
        canvas.text(xywh(plot + 124, y, 55, 24), L"合成", 13, mint);
        if (wave.active() && wave.wires > 1)
            canvas.text(xywh(plot + 180, y, span - 180, 24),
                        L"合成 / 和   " + fixed(100*wave.combined/wave.total, 0) + L"%", 14, ink, endText, 1);
        const auto& trail = ui.trail;
        const int count = !s.pendingTransport && trail.current(ui.focusKey, s.mechanism, s.rate) ? trail.size() : 0;
        float peak = 0;
        for (int i = 0; i < count; ++i)
            peak = std::max(peak, trail.at(i).total[mode]);
        for (int sec = 0; sec <= UnisonTrail::seconds; ++sec) {
            const float x = right - span * sec / UnisonTrail::seconds;
            canvas.line(x, base - height, x, base, stroke, 1, .75f);
            canvas.text(xywh(x - (sec == 0 ? 50.f : sec == UnisonTrail::seconds ? 0.f : 25.f), base + 1, 50, 23),
                        sec == 0 ? L"現在" : L"−" + std::to_wstring(sec) + L" 秒", 12, mute,
                        sec == 0 ? endText : sec == UnisonTrail::seconds ? DWRITE_TEXT_ALIGNMENT_LEADING : center);
        }
        for (int i = 0; i <= 2; ++i)
            canvas.line(plot, base - height*i/2, right, base - height*i/2, stroke, 1, i ? .55f : 1.f);
        if (peak >= Interference::threshold) {
            canvas.text(xywh(plot, y + 24, span, 20), L"上端  " + speed(peak), 12, mute);
            float x0 = 0, total0 = 0, mixed0 = 0;
            for (int i = 0; i < count; ++i) {
                float x = right - float(trail.age(i)) * span / UnisonTrail::seconds;
                float total = base - height*trail.at(i).total[mode] / peak;
                float mixed = base - height*trail.at(i).combined[mode] / peak;
                if (i && trail.age(i-1) - trail.age(i) < .125) {
                    canvas.line(x0, total0, x, total, mute, 1.35f);
                    canvas.line(x0, mixed0, x, mixed, mint, 2.1f);
                }
                x0 = x; total0 = total; mixed0 = mixed;
            }
            canvas.dot(x0, mixed0, 3, mint);
        } else {
            const auto* hint = !frame.running ? L"出力を選んでください"
                               : key.observedModes && mode >= key.observedModes ? L"この鍵では計算していない部分音です"
                               : !s.measured(ui.focusKey) ? L"観測データを待っています"
                               : key.elapsed < 0 ? L"鍵を押したまま弦の変化を観察できます"
                                                 : L"主弦の振動を待っています";
            canvas.fill(xywh(plot, base - height/2 - 17, span, 34), background, 0, .93f);
            canvas.text(xywh(plot, base - height/2 - 17, span, 34), hint, 14, mute, center);
        }
    }

    void contactPlot() {
        const auto* live = frame.stats.contact(ui.focusKey);
        const auto& key = frame.stats.mechanism.courses[ui.focusKey - 21];
        const auto& reference = ui.tour.enabled ? ui.tour.first : ui.reference;
        const auto* held = reference.trace.midi ? &reference.trace : nullptr;
        const bool ready = live && live->complete && live->count;
        if (ready) layout.painted = {*live, key.speed, key.attackSoft};
        const Box a = layout.grand();
        const float left = a.left + 11, right = a.right - 11, top = a.top + 5;
        canvas.text(xywh(left, top, 84, 31), L"打弦力", 21, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        auto caption = [&](float x, int midi, float speed, Color color) {
            canvas.dot(x + 4, top + 16, 3.5f, color);
            auto label = pitch(midi);
            if (speed > 0) label += L"  " + fixed(speed, 2) + L" m/s";
            canvas.text(xywh(x + 15, top, 131, 31), label, 14, color, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        };
        caption(left + 88, ui.focusKey, live ? key.speed : 0, mint);
        if (held) caption(left + 239, held->midi, reference.speed, gold);
        button(KeepBlow, xywh(right - 109, top + 1, 109, 30),
               ui.tour.enabled ? L"手動で比較" : held ? L"基準を消す" : L"基準に残す",
               false, ui.tour.enabled || held || ready, 1, 13);

        auto waiting = !frame.running ? L"オーディオの出力を選んでください"
                       : live && live->complete && !live->count ? L"弦に触れずにハンマーが戻りました"
                       : live && !live->count ? L"弦に近づいています"
                       : ui.follow ? L"鍵を弾くと、弦に伝わる力が見えます"
                                   : pitch(ui.focusKey) + L" を弾いてください";
        if ((!live || !live->count) && !held) {
            const float mid = (a.top + a.bottom) * .5f;
            canvas.text(xywh(left, mid - 24, right - left, 32), waiting, 18, ink, center, 1);
            canvas.text(xywh(left, mid + 14, right - left, 26),
                        L"一打を基準に残すと、次の打鍵を重ねて比べられます", 14, mute, center);
            return;
        }

        ContactScale scale(live, held);
        const Box grid = RectF(left + 51, top + 64, right - 24, a.bottom - 93);
        const float w = grid.right - grid.left, h = grid.bottom - grid.top;
        const bool reading = ui.dragging == None && inside(grid, ui.mx, ui.my);
        const float pos = (ui.mx - grid.left) / w;
        const float guide = grid.top - 25;
        canvas.text(xywh(left, guide, 39, 20), L"N", 13, mute, endText, 1);
        canvas.text(xywh(grid.right - 4, grid.bottom + 3, 28, 20), L"ms", 13, mute, endText, 1);
        auto tickLabel = [](float value) {
            auto s = fixed(value, 3);
            while (s.back() == L'0') s.pop_back();
            if (s.back() == L'.') s.pop_back();
            return s;
        };
        for (int i = 0; i <= 4; ++i) {
            const float x = grid.left + i * w * .25f, y = grid.bottom - i * h * .25f;
            canvas.line(grid.left, y, grid.right, y, stroke, 1, i ? .66f : 1.f);
            canvas.line(x, grid.top, x, grid.bottom, stroke, 1, i ? .45f : 1.f);
            canvas.text(xywh(left - 5, y - 10, 44, 20), tickLabel(scale.newtons * i / 4), 13, mute, endText, 3);
            canvas.text(xywh(x - 23, grid.bottom + 3, 46, 20), tickLabel(scale.ms * i / 4), 13, mute, center, 3);
        }
        if (reading) canvas.line(ui.mx, grid.top, ui.mx, grid.bottom, ink, 1, .72f);
        auto drawTrace = [&](const HammerTrace* t, Color color, bool reference) {
            if (!t || !t->count) return;
            auto point = [&](int n) {
                return Point2F(grid.left + w * (n * 1000.f / (t->rate * scale.ms)),
                               grid.bottom - h * (t->force[n] / scale.newtons));
            };
            // The optional area uses implicit closure for the fill only. Do
            // not draw a closing stroke that could look like another sample.
            ComPtr<ID2D1PathGeometry> curve;
            ComPtr<ID2D1GeometrySink> sink;
            checked(canvas.graphics->CreatePathGeometry(&curve));
            checked(curve->Open(&sink));
            auto first = point(0);
            sink->BeginFigure(Point2F(grid.left, grid.bottom), D2D1_FIGURE_BEGIN_FILLED);
            sink->SetSegmentFlags(D2D1_PATH_SEGMENT_FORCE_UNSTROKED);
            sink->AddLine(first);
            sink->SetSegmentFlags(D2D1_PATH_SEGMENT_FORCE_ROUND_LINE_JOIN);
            auto last = first;
            for (int i = 1; i < t->count && i * 1000 <= scale.ms * t->rate; ++i) {
                last = point(i);
                sink->AddLine(last);
            }
            sink->SetSegmentFlags(D2D1_PATH_SEGMENT_FORCE_UNSTROKED);
            sink->AddLine(Point2F(last.x, grid.bottom));
            sink->EndFigure(D2D1_FIGURE_END_OPEN);
            checked(sink->Close());
            canvas.rt->FillGeometry(curve.Get(), canvas.paint(color, reference ? .065f : .12f));
            canvas.rt->DrawGeometry(curve.Get(), canvas.paint(color, reference ? .85f : 1.f), reference ? 1.6f : 2.f);
            if (int i = ContactScale::peakSample(*t); i >= 0) {
                const auto peak = point(i);
                canvas.dot(peak.x, peak.y, 5, color, .25f);
                canvas.dot(peak.x, peak.y, 2.5f, color);
            }
            if (reading) {
                const int i = scale.sample(*t, pos);
                wstring number = L"記録範囲外";
                if (i >= 0) {
                    const auto p = point(i);
                    canvas.dot(p.x, p.y, 4, color);
                    canvas.dot(p.x, p.y, 2, background);
                    number = fixed(i * 1000. / t->rate, 3) + L" ms   " + fixed(t->force[i], 3) + L" N";
                }
                canvas.text(xywh(grid.left + (reference ? w * .5f : 0), guide, w * .5f, 20),
                            number, 14, color, reference ? endText : DWRITE_TEXT_ALIGNMENT_LEADING, 1);
            }
        };
        drawTrace(held, gold, true);
        drawTrace(live, mint, false);
        if (!reading) {
            wstring hint = !live || !live->count ? waiting : !live->complete ? L"記録中"
                                                  : L"音源の計算値　最初の接触が 0 ms";
            if ((live && live->truncated) || (held && held->truncated))
                hint = L"波形は先頭 8 ms まで　数値は範囲外の力を含みます";
            canvas.text(xywh(grid.left, guide, w, 20), hint, 13, mute);
        }

        const float column = (right - left) / 4;
        auto metric = [&](int i, const wchar_t* name, auto format) {
            float x = left + column * i, base = a.bottom - 66;
            if (i) canvas.line(x, base + 4, x, a.bottom - 8, stroke);
            canvas.text(xywh(x, base, column, 18), name, 13, mute, center);
            auto number = [&](const HammerTrace* t) { return t && t->count ? format(*t) : L"–"; };
            canvas.text(xywh(x, base + 18, column, held ? 22.f : 33.f), number(live),
                        held ? 16 : 18, mint, center, 1);
            if (held) canvas.text(xywh(x, base + 40, column, 20), number(held), 14, gold, center, 1);
        };
        metric(0, L"最大の力", [](const HammerTrace& t) { return fixed(t.peak, 2) + L" N"; });
        metric(1, L"最大になる時刻", [](const HammerTrace& t) {
            int i = ContactScale::peakSample(t);
            return i < 0 ? L"8 ms 以降" : fixed(i * 1000. / t.rate, 2) + L" ms";
        });
        metric(2, L"接触の合計", [](const HammerTrace& t) { return fixed(t.duration * 1000, 2) + L" ms"; });
        metric(3, L"力積", [](const HammerTrace& t) { return fixed(t.impulse * 1000, 2) + L" mN·s"; });
    }

    void motionPlot() {
        const auto& history = ui.history;
        const auto a = layout.grand();
        const float left = a.left + 11, right = a.right - 11, top = a.top + 5;
        const float x0 = left + 84, x1 = right - 6, y0 = top + 47, y1 = a.bottom - 53;
        const float row = (y1 - y0) / 4;
        const bool pinned = history.pinned();
        const int index = ui.focusKey - 21, last = history.last();
        canvas.text(xywh(left, top, 132, 31), L"動きの履歴", 21, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        button(HoldMotion, xywh(right - 109, top + 1, 109, 30), pinned ? L"現在に戻る" : L"表示を止める",
               pinned, last >= 0, 1, 13);
        if (last < 0) {
            canvas.text(xywh(left, y0, right - left, y1 - y0),
                        frame.running ? L"鍵を弾くと、直近 2 秒の動きを記録します" : L"出力を選んでください",
                        16, mute, center);
            return;
        }
        auto timeX = [&](int i) { return x1 - float(history.secondsBack(i)) * .5f * (x1 - x0); };
        const auto& sample = history.at(history.selected());
        const auto& m = sample.mechanism;
        const auto& c = m.courses[index];
        const bool open = c.undamped;
        layout.historyEnd = history.end();
        layout.targets[MotionPlot] = RectF(x0, y0, x1, y1);
        float cursor = timeX(history.selected());
        canvas.dot(left + 138, top + 16, 3.5f, pinned ? gold : mint);
        wstring stamp = pinned ? L"記録  −" + fixed(history.secondsBack(history.selected()), 3) + L" 秒"
                               : L"現在";
        canvas.text(xywh(left + 150, top, 148, 31), pitch(ui.focusKey) + L"    " + stamp,
                    15, pinned ? gold : mint, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        constexpr Color seat = 0xcab5ff;
        if (!open && c.released >= 0) {
            wstring label = c.seatDelay < 0 ? L"全閉前" : L"全閉まで " + fixed(c.seatDelay * 1000, 1) + L" ms";
            if (c.seatDelay >= 1) label = L"全閉まで " + fixed(c.seatDelay, 2) + L" 秒";
            canvas.text(xywh(left + 300, top, right - 419 - left, 31), label, 13, seat, endText, 1);
        }
        canvas.fill(RectF(x0, y0, x1, y1), 0x131b20, 3);
        for (int i = 0; i <= 8; ++i) {
            float x = x0 + (x1 - x0) * i / 8;
            canvas.line(x, y0, x, y1, stroke, 1, i % 2 ? .35f : .8f);
            if (!(i % 2)) {
                float edge = i == 8 ? x - 46 : x - 23;
                canvas.text(xywh(edge, y1 + 2, 46, 18), i < 8 ? L"−" + fixed(2 - i * .25, 1) : L"0 秒",
                            12, mute, i < 8 ? center : endText, 1);
            }
        }
        constexpr Color colors[] = {ink, gold, mint, 0xc2afed};
        const wchar_t* labels[] = {L"鍵盤", L"ハンマー", L"弦の振幅", L"ダンパー"};
        const wstring details[] = {keyStateText(c), ui.slowAction ? L"スロー" : L"打弦同期", L"拡大表示",
                                   open ? L"なし" : fixed(c.lift * 100, 0) + L" %"};
        for (int j = 0; j < 4; ++j) {
            float y = y0 + (j + .5f) * row;
            canvas.text(xywh(left, y - 18, 71, 18), labels[j], 13, colors[j], endText, 1);
            canvas.text(xywh(left, y, 71, 17), details[j], 12, mute, endText);
            canvas.line(x0, y + row * .5f, x1, y + row * .5f, stroke);
        }
        auto points = [&](int n) {
            const auto& snapshot = history.at(n);
            const auto& k = snapshot.mechanism.courses[index];
            const auto action = pose(k, snapshot.launch[index], ui.slowAction);
            return std::array<float, 5>{k.held ? 1.f : 0.f, action.hammer, k.vibration, k.lift, k.sympathetic};
        };
        auto level = [&](int j, float v) {
            return y0 + ((j == 4 ? 2 : j) + 1) * row - 6 - (row - 12) * std::clamp(v, 0.f, 1.f);
        };
        int first = last;
        while (first && history.secondsBack(first - 1) <= 2.) --first;
        // The orange fiducial comes from the engine, never from the slow
        // hammer animation. Missing observations don't invent new blows.
        constexpr Color hit = 0xff9573;
        for (int n = first; n <= last; ++n) {
            double age = history.impactBack(n, index);
            if (age < 0 || age > 2.) continue;
            float x = x1 - float(age) * .5f * (x1 - x0);
            canvas.line(x, y0 - 3, x, y1, hit, 1.3f, .75f);
            canvas.dot(x, y0 - 3, 3.3f, hit);
        }
        // Join adjacent samples as one path per lane. Drawing individual
        // anti-aliased segments leaves a visible seam at every sample.
        std::array<ComPtr<ID2D1PathGeometry>, 5> curves;
        std::array<ComPtr<ID2D1GeometrySink>, 5> pens;
        bool active[5]{};
        for (int j = 0; j < 5; ++j) {
            checked(canvas.graphics->CreatePathGeometry(&curves[j]));
            checked(curves[j]->Open(&pens[j]));
        }
        auto prev = points(first);
        float from = timeX(first);
        for (int n = first + 1; n <= last; ++n) {
            float x = timeX(n);
            auto next = points(n);
            // A stall or a paused device is not a smooth trajectory.
            bool gap = history.gapBefore(n);
            const auto& before = history.at(n - 1).mechanism;
            const auto& now = history.at(n).mechanism;
            auto held = history.pressed(n, index);
            float down = from + held.begin * (x - from);
            float up = from + held.end * (x - from);
            const double seated = history.seatedBack(n, index);
            const float rest = std::clamp(x1 - float(seated) * .5f * (x1 - x0), from, x);
            for (int j = 0; j < 5; ++j) {
                auto& pen = pens[j];
                if (gap || (open && j == 3) ||
                    (j == 4 && (!ui.showResonance || std::max(prev[j], next[j]) < .03f))) {
                    if (active[j]) pen->EndFigure(D2D1_FIGURE_END_OPEN);
                    active[j] = false;
                    continue;
                }
                float y = level(j, prev[j]);
                if (!active[j]) pen->BeginFigure(Point2F(from, y), D2D1_FIGURE_BEGIN_HOLLOW);
                active[j] = true;
                if (j == 0) {
                    if (held.priorEnd >= 0) {
                        const float off = from + held.priorEnd * (x - from);
                        if (off > from) canvas.fill(RectF(from, level(0, 1), off, level(0, 0)), mint, 0, .17f);
                        pen->AddLine(Point2F(off, level(0, 1)));
                        pen->AddLine(Point2F(off, level(0, 0)));
                    }
                    if (up > down) canvas.fill(RectF(down, level(0, 1), up, level(0, 0)), mint, 0, .17f);
                    if ((!prev[j] || held.priorEnd >= 0) && (next[j] || up > down)) {
                        pen->AddLine(Point2F(down, level(0, 0)));
                        pen->AddLine(Point2F(down, level(0, 1)));
                    }
                    if (!next[j] && ((prev[j] && held.priorEnd < 0) || up > down)) {
                        pen->AddLine(Point2F(up, level(0, 1)));
                        pen->AddLine(Point2F(up, level(0, 0)));
                    }
                } else if (j == 3 && seated >= 0) {
                    // Even a new attack or pedal lift before this paint
                    // cannot erase the preceding closure.
                    const auto& t = now.courses[index].landing;
                    if (before.courses[index].held && t.off > before.frame) {
                        const float off = x1 - float(history.releaseBack(n, index)) * .5f * (x1 - x0);
                        pen->AddLine(Point2F(std::clamp(off, from, rest), y));
                    }
                    pen->AddLine(Point2F(rest, level(3, 0)));
                    if (next[j] > 0 && before.rail == 0 && now.rail == 0) {
                        const float age = now.courses[index].elapsed;
                        const float attack = x - age * .5f * (x1 - x0);
                        if (age >= 0 && attack > rest) pen->AddLine(Point2F(attack, level(3, 0)));
                    }
                } else if (j == 3 && before.courses[index].held && up > from && next[j] < prev[j]) {
                    pen->AddLine(Point2F(up, y));
                } else if (!prev[j] && next[j] > 0 && down > from &&
                           (j == 1 || (j == 3 && before.rail == 0 && now.rail == 0))) {
                    // A resting hammer and key-driven damper cannot rise
                    // before the note-on that occurred between paints.
                    pen->AddLine(Point2F(down, y));
                } else if (j == 2 && !prev[j] && next[j] > 0) {
                    double hitAgo = history.impactBack(n, index);
                    // Do not start a quiet wire moving before first contact.
                    if (hitAgo >= 0)
                        pen->AddLine(Point2F(std::clamp(x1 - float(hitAgo) * .5f * (x1 - x0), from, x), y));
                }
                pen->AddLine(Point2F(x, level(j, next[j])));
            }
            prev = next;
            from = x;
        }
        for (int j = 0; j < 5; ++j) {
            if (active[j]) pens[j]->EndFigure(D2D1_FIGURE_END_OPEN);
            checked(pens[j]->Close());
            canvas.rt->DrawGeometry(curves[j].Get(), canvas.paint(j == 4 ? sky : colors[j]), j == 4 ? 1.5f : 1.9f);
        }
        canvas.line(cursor, y0 - 5, cursor, y1, pinned ? gold : ink, 1, .8f);
        // Bracket measures key-up to first full seating, even if the raised
        // pedal held it up first. No second marker after a pedal-only lift.
        if (!open)
            for (int n = std::max(1, first); n <= last; ++n) {
                const auto close = history.seatedBack(n, index);
                if (close < 0 || close > 2.) continue;
                const float end = x1 - float(close) * .5f * (x1 - x0);
                const float start = x1 - float(history.releaseBack(n, index)) * .5f * (x1 - x0);
                const float base = level(3, 0);
                if (start >= std::max(x0, timeX(first))) {
                    canvas.line(start, base - 8, start, base + 3, seat, 1.4f);
                    canvas.line(start, base + 3, end, base + 3, seat, 2);
                }
                canvas.dot(end, base, 3.4f, seat);
            }
        auto current = points(history.selected());
        for (int j = 0; j < 4; ++j)
            if (!open || j != 3) canvas.dot(cursor, level(j, current[j]), 3.1f, colors[j]);
        if (!pinned && hoverAt(MotionPlot))
            canvas.line(ui.mx, y0, ui.mx, y1, ink, 1, .55f);
        auto depth = [](float v) { return fixed(v * 100, 0) + L"%"; };
        canvas.line(x0 - 68, y1 + 30, x0 - 68, y1 + 42, hit, 1.5f);
        canvas.dot(x0 - 68, y1 + 30, 3.3f, hit);
        canvas.text(xywh(x0 - 60, y1 + 23, 64, 24), L"打弦時刻", 13, hit, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        canvas.text(xywh(x0, y1 + 23, x1 - x0, 24),
                    L"ソフト  " + depth(m.soft) + L"　　 ソステヌート  " + depth(m.sostenuto) +
                        L"　　 サステイン  " + depth(m.sustain),
                    13, mute, center, 1);
    }
    void interior() {
        const auto* past = ui.history.pinned() ? &ui.history.at(ui.history.selected()) : nullptr;
        const auto& m = past ? past->mechanism : frame.stats.mechanism;
        const auto& key = m.courses[ui.focusKey - 21];
        auto action = pose(key, (past ? past->launch : ui.launch)[ui.focusKey - 21], ui.slowAction);
        bool grand = ui.boardVisible();
        if (grand) layout.mapCourses(m, ui);
        int hot = grand && ui.dragging == None ? layout.courseAt(ui.mx, ui.my) : -1;
        float divide = layout.stacked() ? 0.f : layout.width * .49f;
        float start = layout.stacked() ? (layout.rack + bar) * .5f : bar;
        float x = divide + 18;
        float w = layout.width - x - 22;
        float h = std::min(layout.rack - start - 86, w * .49f);
        w = std::min(w, h * 2.9f);
        x += (layout.width - x - 22 - w) * .5f;
        float y = (start + layout.rack - h) * .5f + 1;
        Box area = xywh(x, y, w, h);
        canvas.fill(RectF(divide, start + 1, layout.width, layout.rack), 0x161d20);
        if (layout.stacked())
            canvas.line(0, start, layout.width, start, stroke);
        else
            canvas.line(divide, bar + 1, divide, layout.rack, stroke);
        canvas.instrument.draw(*canvas.rt.Get(), layout, ui, m, frame.stats.rate, area, hot);
        if (ui.forcePanel) contactPlot();
        else if (ui.historyPanel) motionPlot();
        else if (ui.unisonPanel) unisonPlot();
        else boardLegend(m);

        float row = y - 37;
        button(LowerKey, xywh(x, row, 31, 30), L"\uE76B", false, ui.focusKey > 21, 4, 12);
        canvas.text(xywh(x + 32, row, 60, 30), pitch(ui.focusKey), 21, gold, center, 1);
        button(HigherKey, xywh(x + 93, row, 31, 30), L"\uE76C", false, ui.focusKey < 108, 4, 12);
        button(Follow, xywh(x + 135, row, 84, 30), past ? L"履歴表示" : ui.follow ? L"自動追従" : L"固定中",
               ui.follow && !past, !past, 1, 13);
        canvas.text(xywh(x + 225, row, 82, 30), keyStateText(key),
                    14, key.held ? gold : mute, center, 1);
        canvas.text(xywh(x + 313, row, w - 315, 30),
                    L"初速  " + (key.elapsed >= 0 ? fixed(key.speed, 2) : L"–") + L" m/s     " +
                        (key.undamped ? L"ダンパーなし" : L"開度  " + fixed(key.lift * 100, 0) + L"%"),
                    14, ink, endText);
        auto label = [&](float u, float v, float width, const std::wstring& text, Color color = mute) {
            canvas.text(xywh(x + u * w / 550, y + v * h / 218, width * w / 550, 22), text, 13, color, center,
                        1);
        };
        label(14, 6, 131, L"正面　弦 " + std::to_wstring(key.wires) + L" 本");
        const bool passive = ui.showResonance && key.sympathetic > .04f && action.phase != Phase::Rising;
        const bool direct = key.vibration > .065f && action.phase != Phase::Rising;
        label(175, 19, 50, passive && !direct ? L"共鳴" : L"弦", direct ? mint : passive ? sky : mute);
        constexpr const wchar_t* phases[] = {L"待機", L"上昇", L"打弦", L"反発", L"保持", L"復帰"};
        label(236, 5, 105, wstring(L"ハンマー  ") + phases[int(action.phase)],
              action.phase == Phase::Rest ? mute : gold);
        canvas.line(x + w * .627f, y + h * .08f, x + w * .68f, y + h * .08f, stroke);
        canvas.line(x + w * .68f, y + h * .08f, x + w * .69f, y + h * .19f, stroke);
        canvas.dot(x + w * .69f, y + h * .19f, 1.8f, mute);
        if (key.undamped)
            label(436, 66, 112, L"自然減衰");
        else
            label(465, 66, 85, L"ダンパー", key.latched ? 0xfa9960 : mute);
        if (key.latched)
            label(154, 65, 166, L"中央ペダルで保持", 0xfa9960);
        else if (ui.tour.enabled && !ui.follow) {
            if (ui.showResonance && passive && !direct && key.elapsed < 0)
                label(154, 65, 166, L"打たずに共鳴", sky);
            else if (key.undamped && !key.held && direct)
                label(154, 65, 166, L"離鍵後も振動", mint);
            else if (!key.undamped && m.rail > .12f && !key.held)
                label(154, 65, 166, m.rail < .8f ? L"右ペダルで一部開放" : L"右ペダルで開放", mint);
        }
        bool shifted = hammerShift(key, action.phase, m.soft).position > .01f;
        label(16, 135, 125, shifted ? L"右へシフト" : L"鍵盤", shifted ? mint : mute);
        float bottom = y + h + 1;
        button(SlowAction, xywh(x, bottom + 4, 108, 29),
               ui.slowAction ? L"断面のみスロー" : L"断面  打弦同期", ui.slowAction, true, 1, 13);
        button(ForcePanel, xywh(x + 115, bottom + 4, 86, 29),
               ui.forcePanel ? L"全体図  F6" : L"打弦力  F6", false, true, 1, 13);
        auto resonance = layout.targets[ResonanceView] = xywh(x + 208, bottom + 4, 83, 29);
        canvas.fill(resonance, hoverAt(ResonanceView) ? hover : ui.showResonance ? 0x203749 : raised, 6);
        canvas.dot(x + 220, bottom + 18.5f, 3, ui.showResonance ? sky : mute);
        canvas.text(xywh(x + 225, bottom + 4, 61, 29), L"共鳴  F7", 13, ui.showResonance ? sky : mute, center, 1);
        button(HistoryPanel, xywh(x + 298, bottom + 4, 81, 29),
               ui.historyPanel ? L"全体図  F8" : L"履歴  F8", ui.historyPanel, true, 1, 13);
        button(UnisonPanel, xywh(x + 386, bottom + 4, 91, 29),
               ui.unisonPanel ? L"全体図  F11" : L"うなり  F11", ui.unisonPanel, true, 1, 13);
        canvas.text(xywh(x + 481, bottom, w - 481, 38),
                    w < 586 ? L"振動拡大" : L"模式図・振動拡大", 12, mute, endText);
    }
    void sections(double current) {
        const auto& marks = frame.editor.sections();
        const auto& picker = ui.picker;
        int count = int(marks.size()), here = frame.editor.sectionAt(current);
        int page = picker.page(layout), pages = picker.pageCount(layout, count);
        const float edge = layout.width - margin;
        canvas.text(xywh(margin, bar, 107, 54), L"曲の構成", 21, ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        canvas.text(RectF(margin + 115, bar, edge - 550, bar + 54),
                    displayLabel(frame.editor.score()->title), 16, mute);
        canvas.text(RectF(edge - 540, bar, edge - 310, bar + 54),
                    L"Shift + Enter　余韻を含めて再生", 14, gold, endText, 1);
        if (pages > 1) {
            button(PriorPage, xywh(edge - 292, bar + 11, 40, 32), L"\uE76B", false, page > 0, 4);
            canvas.text(xywh(edge - 252, bar + 11, 86, 32),
                        std::to_wstring(page + 1) + L" / " + std::to_wstring(pages), 15, ink, center, 3);
            button(NextPage, xywh(edge - 166, bar + 11, 40, 32), L"\uE76C", false, page + 1 < pages, 4);
        }
        button(CloseSections, xywh(edge - 110, bar + 11, 110, 32), L"閉じる   Tab");
        layout.targets[SectionItem] = RectF(margin, bar + 54, edge, layout.rack - 12);
        const int over = picker.hit(layout, count, ui.mx, ui.my);
        for (int i = picker.first(layout); i < picker.limit(layout, count); ++i) {
            auto b = picker.item(layout, i);
            bool chosen = picker.cursor() == i;
            canvas.fill(b, i == over ? hover : chosen ? 0x37342d : raised, 5);
            if (chosen) canvas.line(b.left + 2, b.top + 6, b.left + 2, b.bottom - 6, gold, 3);
            if (i == here) canvas.dot(b.left + 14, (b.top + b.bottom) * .5f, 3.5f, mint);
            canvas.text(RectF(b.left + 24, b.top, b.left + 87, b.bottom), timer(marks[i].seconds), 15,
                        i == here ? mint : mute, DWRITE_TEXT_ALIGNMENT_LEADING, 3);
            canvas.text(RectF(b.left + 91, b.top, b.right - 12, b.bottom), displayLabel(marks[i].label),
                        15, chosen ? gold : ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        }
        // Use spare rows on a short final page for a close look at the phrase.
        const float bottom = picker.item(layout, picker.limit(layout, count) - 1).bottom;
        if (layout.rack - bottom >= 119) {
            const auto& selected = marks[over >= 0 ? over : picker.cursor()];
            const int next = frame.editor.sectionAt(selected.seconds) + 1;
            double until = next < count ? marks[next].seconds : frame.editor.score()->duration + 4.;
            canvas.text(RectF(margin, bottom + 5, edge - 210, bottom + 42), displayLabel(selected.label),
                        16, gold, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
            canvas.text(RectF(edge - 200, bottom + 5, edge, bottom + 42),
                        timer(selected.seconds) + L"  –  " + timer(until), 15, mute, endText, 3);
            rollNotes(RectF(margin, bottom + 43, edge, layout.rack - 12), current, selected.seconds, until);
        }
    }
    void stage(double current) {
        if (ui.picker.visible()) {
            sections(current);
            return;
        }
        if (ui.interior) {
            interior();
            return;
        }
        const auto* score = frame.editor.score();
        if (score) {
            auto label = score->title.empty() ? ui.source.stem().wstring() : wide(score->title);
            if (frame.editor.dirty()) label = L"* " + label;
            float edge = layout.divider - margin, y = bar + (ui.editing ? 13 : 21);
            canvas.text(xywh(margin, y - 5, edge - margin - 448, 46), label, ui.editing ? 20 : 24, ink,
                        DWRITE_TEXT_ALIGNMENT_LEADING, 2);
            if (ui.editing) {
                button(Undo, xywh(edge - 434, y, 84, 36), L"元に戻す", false, frame.editor.canUndo());
                button(Redo, xywh(edge - 342, y, 84, 36), L"やり直す", false, frame.editor.canRedo());
                button(SaveScore, xywh(edge - 248, y, 122, 36),
                       canSavePiano(*score) ? L"楽譜を別名保存" : L"MIDI を別名保存", false, !frame.saving);
            } else {
                canvas.text(xywh(edge - 438, y, 292, 36),
                            std::to_wstring(frame.editor.notes().size()) + L" 音   /   譜面 " +
                                timer(score->duration) + L"  +  余韻 4 秒",
                            14, mute, endText);
            }
            button(EditMode, xywh(edge - 116, y, 116, 36), ui.editing ? L"編集を終了" : L"強弱を編集",
                   ui.editing, !frame.editor.notes().empty());
            drawRoll(current);
            if (ui.editing) {
                velocityLane();
                inspector();
                return;
            }
        } else {
            strings();
            float mid = (bar + layout.rack) * .5f;
            canvas.text(xywh(42, mid - 93, 420, 26), L"A C O U S T I C    /    8 8   K E Y S", 13, gold,
                        DWRITE_TEXT_ALIGNMENT_LEADING, 1);
            canvas.text(xywh(40, mid - 59, 480, 72), L"Concert Grand", 51, ink, DWRITE_TEXT_ALIGNMENT_LEADING,
                        2);
            canvas.text(xywh(42, mid + 30, 540, 28), L"鍵盤をクリックするか、PC キーボードで演奏できます。", 15,
                        ink);
            canvas.text(xywh(42, mid + 62, 525, 28), L"楽曲を再生するには .piano または MIDI をここにドロップ",
                        14, mute);
        }
        controls();
    }
    void transport(double pos) {
        const auto* score = frame.editor.score();
        float y = layout.rack + 14;
        canvas.fill(xywh(0, layout.rack, layout.width, 72), panel);
        canvas.line(0, layout.rack, layout.width, layout.rack, stroke);
        button(Open, xywh(margin, y, 136, 44), L"楽曲を開く", !score, !frame.saving);
        button(Rewind, xywh(181, y, 44, 44), L"\uE892", false, !!score, 4, 16);
        if (frame.preparing)
            button(Play, xywh(234, y, 58, 44), L"中止", true);
        else
            button(Play, xywh(234, y, 58, 44), frame.playing ? L"\uE769" : L"\uE768", !!score,
                   score && frame.running, 4, 17);
        const auto& marks = frame.editor.sections();
        const bool markers = !marks.empty() && !ui.editing;
        auto progress = layout.progress(markers);
        if (markers) {
            const int i = frame.editor.sectionAt(pos);
            const float right = progress.right, top = layout.rack + 7;
            button(PriorSection, xywh(477, top, 38, 32), L"\uE76B", false,
                   i > 0 && marks[i].seconds > marks.front().seconds, 4, 13);
            chooser(Sections, xywh(522, top, right - 567, 32), L"構成",
                    i < 0 ? L"曲の構成を見る" : displayLabel(marks[i].label));
            button(NextSection, xywh(right - 38, top, 38, 32), L"\uE76C", false,
                   i + 1 < int(marks.size()), 4, 13);
        }
        canvas.text(xywh(300, markers ? layout.rack + 1 : y, 170, 44),
                    timer(pos) + L" / " + timer(score ? score->duration + 4 : 0), 16,
                    score ? ink : mute, center, 3);
        float x = progress.left, w = progress.right - x, cy = (progress.top + progress.bottom) * .5f;
        canvas.line(x, cy, x + w, cy, stroke, 4);
        if (score) {
            float mark = x + w * float(pos / (score->duration + 4));
            canvas.line(x, cy, mark, cy, gold, 4);
            if (markers && marks.size() <= 128)
                for (const auto& section : marks) {
                    float at = x + w * float(section.seconds / (score->duration + 4));
                    canvas.line(at, cy - 5, at, cy + 5, at <= mark ? gold : mute, 1);
                }
            canvas.dot(mark, cy, 5, gold);
        }
        button(Midi, xywh(layout.width - margin - 241, y, 115, 44), L"MIDI 保存", false,
               score && !frame.saving);
        button(Wav, xywh(layout.width - margin - 115, y, 115, 44), L"WAV 保存", false, score && !frame.saving);
        canvas.line(0, layout.rack + 72, layout.width, layout.rack + 72, stroke);
    }
    void pedalControl(Control id, float x, float y, float w, const wchar_t* label, int value, int latch) {
        Control depth = id == Sustain ? SustainDepth : id == Soft ? SoftDepth : None;
        layout.targets[id] = xywh(x, y, w, depth == None ? 46.f : 26.f);
        if (depth != None) layout.targets[depth] = xywh(x, y + 26, w, 20);
        bool hot = hoverAt(id) || (depth != None && hoverAt(depth));
        canvas.fill(xywh(x, y, w, 46), hot ? hover : raised, 6);
        float inset = ui.interior ? 18.f : 0.f;
        if (ui.interior) canvas.instrument.pedal(*canvas.rt.Get(), x + 14, y + 15, value / 127.f);
        canvas.text(xywh(x + 11 + inset, y + 2, w - 50 - inset, 24), label, ui.interior ? 13 : 14,
                    latch ? gold : ink, DWRITE_TEXT_ALIGNMENT_LEADING, 1);
        canvas.text(xywh(x + w - 42, y + 2, 31, 24), std::to_wstring(value), 15, value ? mint : mute, endText,
                    3);
        // The meter shows the combined live CC. The handle is the local setting only.
        float a = x + 12, length = w - 24, cy = y + (ui.interior ? 38 : 34);
        canvas.line(a, cy, a + length, cy, stroke, 4);
        if (value) canvas.line(a, cy, a + length * value / 127.f, cy, mint, 4);
        if (depth != None) {
            canvas.line(a + length * .5f, cy - 4, a + length * .5f, cy + 4, mute);
            canvas.dot(a + length * latch / 127.f, cy, hoverAt(depth) ? 6.f : 4.f, gold);
        } else {
            canvas.dot(a + length * .5f, cy, 3.5f, value >= 64 ? mint : mute);
        }
    }
    void instrumentStrip() {
        float y = layout.rack + 83;
        button(Down, xywh(margin, y + 7, 32, 32), L"−", false, ui.octave > 1, 1, 19);
        canvas.text(xywh(64, y + 1, 62, 20), L"基準音", 13, mute, center);
        canvas.text(xywh(64, y + 21, 62, 23), L"C" + std::to_wstring(ui.octave), 16, ink, center, 3);
        button(Up, xywh(126, y + 7, 32, 32), L"+", false, ui.octave < 6, 1, 18);
        canvas.text(xywh(184, y + 1, 84, 22), L"ベロシティ", 14, mute);
        canvas.text(xywh(268, y + 1, 38, 22), std::to_wstring(ui.velocity), 15, gold, endText, 3);
        slider(Velocity, 184, y + 34, 122);
        canvas.text(xywh(330, y + 1, 94, 22), L"直近の打鍵", 13, mute, center);
        canvas.text(xywh(330, y + 22, 94, 22),
                    frame.stats.lastVelocity
                        ? pitch(frame.stats.lastPitch) + L"  " + std::to_wstring(frame.stats.lastVelocity)
                        : L"–",
                    16, mint, center, 3);
        float extra = (layout.width - 1180) / 3;
        pedalControl(Soft, 444, y, 122 + extra, L"ソフト", frame.stats.soft, ui.pedals.softLatch);
        pedalControl(Sostenuto, 578 + extra, y, 135 + extra, L"ソステヌート", frame.stats.sostenuto,
                     ui.pedals.sostenutoLatch);
        pedalControl(Sustain, 725 + 2 * extra, y, 135 + extra, L"サステイン", frame.stats.sustain,
                     ui.pedals.damperLatch);
        button(Silence, xywh(layout.width - 300, y + 7, 84, 32), L"全音停止");
        y += 7;
        float x = layout.width - margin - 150;
        canvas.text(xywh(x - 20, y, 18, 16), L"L", 11, mute);
        canvas.text(xywh(x - 20, y + 16, 18, 16), L"R", 11, mute);
        meter(x, y + 5, frame.stats.left);
        meter(x, y + 21, frame.stats.right);
    }
    void keyboardView() {
        canvas.fill(RectF(margin - 2, layout.keyboard - 5, layout.width - margin + 2, layout.keyboard + 2),
                    0x743b3b);
        int hot = layout.hitKey(ui.mx, ui.my);
        for (bool black : {false, true}) {
            for (int k = 21; k <= 108; ++k) {
                if (accidental(k) != black) continue;
                Box b = layout.keys[k];
                bool down = frame.stats.keys[k] != 0;
                const bool latched = ui.interior && frame.stats.mechanism.courses[k - 21].latched;
                float depth = down ? 1.f : 0.f;
                if (ui.interior && !down) {
                    const auto& course = frame.stats.mechanism.courses[k - 21];
                    if (course.released >= 0)
                        depth = 1 - std::min(1.f, course.released / (.06f + course.returnDelay));
                }
                if (black) {
                    canvas.fill(RectF(b.left - 1, b.top, b.right + 3, b.bottom + 4), 0x000000, 2, .34f);
                    canvas.fill(b, down ? 0x866443 : 0x090c10, 2);
                    b.left += 1.4f;
                    b.right -= 1.4f;
                    b.bottom -= 7.f - 4.f * depth;
                    canvas.fill(b, down ? 0xd6995f : k == hot ? 0x495155 : 0x21272b, 1.5f);
                    canvas.line(b.left, b.bottom - 1, b.right, b.bottom - 1, down ? gold : 0x51565a);
                } else {
                    b.left += .5f;
                    b.right -= .5f;
                    canvas.fill(b, down ? 0xae7a40 : 0xa7a39b, 2);
                    b.bottom -= 5.f - 3.5f * depth;
                    canvas.fill(b, down ? gold : k == hot ? 0xfff9e9 : 0xefece4, 2);
                    canvas.fill(RectF(b.left, b.top, b.right, b.top + 7), background, 0, .1f);
                    if (latched)
                        canvas.fill(RectF(b.left, b.bottom - 20, b.right, b.bottom), 0xfa9960, 1.5f);
                    if (k % 12 == 0 || latched)
                        canvas.text(RectF(b.left, b.bottom - (latched ? 20 : 24), b.right, b.bottom),
                                    pitch(k), 11, latched ? 0x3b210d : 0x655b50, center, 1);
                }
                if (latched) {
                    const float mid = (b.left + b.right) * .5f;
                    canvas.fill(xywh(mid - 4, b.top + 1, 8, 6), 0x622d15, 1.4f);
                    canvas.fill(xywh(mid - 3, b.top + 2, 6, 4), 0xfa9960, .8f);
                    if (black)
                        canvas.fill(RectF(b.left, b.bottom - 5, b.right, b.bottom), 0xfa9960, 1);
                }
                int pos = k - (ui.octave + 1) * 12;
                if (pos >= 0 && pos < int(std::size(bindings))) {
                    float y = b.bottom - (black ? 25 : ui.interior ? 44 : 48);
                    canvas.text(RectF(b.left - 1, y, b.right + 1, y + 20), wstring(1, cap[pos]),
                                black ? 11 : 13, black ? ink : 0x49433d, center, 1);
                }
            }
        }
        if (ui.interior) {
            const auto& b = layout.keys[ui.focusKey];
            focusMark(*canvas.rt.Get(), *canvas.brush.Get(), (b.left + b.right) * .5f, b.top + 11, 3.35f);
        }
    }
    void footer() {
        wstring status;
        Color c = mute;
        if (frame.preparing) {
            status = ui.picker.visible() ? L"余韻を準備中　「中止」で取り消し"
                                         : L"余韻を準備中　Enter で中止";
            if (frame.saving)
                status += L"　　書き出し中　" + ui.destination.filename().wstring();
            else if (ui.noticeUntil > GetTickCount64())
                status += L"　　" + ui.notice;
            c = gold;
        } else if (frame.saving) {
            status = L"書き出し中    " + ui.destination.filename().wstring();
            c = gold;
        } else if (ui.noticeUntil > GetTickCount64()) {
            status = ui.notice;
            c = mint;
        } else if (!frame.running) {
            status = L"オーディオ停止中。出力を選び直してください。  " + wide(frame.error);
            c = 0xf58b79;
        } else if (frame.stats.nonFinite) {
            status = L"演算異常を検出し、音源をリセットしました。";
            c = 0xf58b79;
        } else if (frame.stats.drops) {
            status = L"入力が集中したため全音を停止しました。";
            c = gold;
        } else if (ui.slowRelease) {
            status = L"N　ゆっくり離鍵　　このまま PC の鍵やマウスを離すと、鍵盤がゆっくり戻ります";
            c = mint;
        } else if (ui.picker.visible()) {
            status = L"矢印で選択　Enter またはクリックで移動　Shift + クリックで余韻を含めて再生　緑の点は再生位置";
            if (ui.picker.pageCount(layout, int(frame.editor.sections().size())) > 1)
                status += L"　Page Up / Down でページ移動";
        } else if (frame.editor.score() && !ui.numberEntry && ui.dragging == None &&
                   (hoverAt(Timeline) ||
                    inside(layout.progress(!frame.editor.sections().empty() && !ui.editing), ui.mx, ui.my))) {
            status = L"クリックで移動　Shift + クリックで直前の余韻を含めて再生";
        } else if (hoverAt(Midi) || hoverAt(Wav)) {
            status = hoverAt(Wav) ? L"楽曲を現在の音色で WAV に書き出します。手弾きは含まれません。"
                                  : L"楽曲の演奏データを MIDI に書き出します。手弾きは含まれません。";
        } else if (hoverAt(PlaySelection) && !ui.numberEntry) {
            status = L"選んだ音から再生　Shift + クリックで直前の余韻も聴けます";
        } else if (hoverAt(Play) && !frame.playing && !ui.numberEntry) {
            status = frame.paused ? L"Enter で一時停止した瞬間から再開"
                                  : L"Enter で再生　Shift + Enter または Shift + クリックで直前の余韻も聴けます";
        } else if (const auto* caption = ui.tour.caption(frame.position)) {
            c = gold;
            status = L"ガイド　";
            if (!frame.playing) status += L"Enter で再生　";
            status += caption;
        } else if (hoverAt(Guide)) {
            status = L"F9 で見どころに合わせて内部を表示　Enter で再生　鍵盤の右クリックで手動に戻る";
        } else if (hoverAt(Sections) || hoverAt(PriorSection) || hoverAt(NextSection)) {
            status = L"Tab で曲の構成を開く　Page Up / Down で前後の区間へ　再生中はそのまま続きます";
        } else if (hoverAt(Inside)) {
            status = L"F4  で内部表示を切り替え　鍵盤を右クリックするとその音を固定できます";
        } else if (hoverAt(Sustain) || hoverAt(SustainDepth) || hoverAt(Soft) || hoverAt(SoftDepth)) {
            status = L"名前で保持・解除　下のバーで深さを調整　金の点は手動設定、緑は演奏中の値";
        } else if (hoverAt(Sostenuto)) {
            status = L"ソステヌート　クリックまたは V で、その瞬間に押している音だけを保持";
        } else if (hoverAt(Velocity)) {
            status = L"PC・マウス　↑ ↓ で微調整　1〜9 で強弱　Shift でアクセント　N を押したまま離すとゆっくり離鍵";
        } else if (ui.interior) {
            int key = ui.boardVisible() ? layout.courseAt(ui.mx, ui.my) : -1;
            if (key >= 0)
                status = pitch(key) + L"　クリックで断面を固定　← → で半音ずつ移動";
            else if (hoverAt(Follow) && !ui.history.pinned())
                status = ui.follow ? L"演奏中の音を自動で表示　クリックで今の鍵に固定"
                                   : L"クリックで打鍵の自動追従を再開";
            else if (hoverAt(SlowAction))
                status = L"F5 で断面の速さを切り替え　音と打弦力の記録は変わりません　離鍵値 1〜63 では鍵がゆっくり戻ります";
            else if (hoverAt(ForcePanel))
                status = L"F6  で全体図と打弦力を切り替え　鍵盤を右クリックするとその音を固定できます";
            else if (hoverAt(ResonanceView))
                status = L"F7  で青い共鳴の表示を切り替え　ペダルを踏んで弾くと、周りの弦にも振動が伝わります";
            else if (hoverAt(HistoryPanel))
                status = L"F8  で直近 2 秒の動きを見る　記録は内部表示を開いている間だけです";
            else if (hoverAt(UnisonPanel))
                status = L"F11  で弦の重なりを表示　中央のドを長く弾き、同じ鍵の 3 本の弦を比べます";
            else if (ui.unisonPanel && !hoverAt(Keys))
                status = L"響板に垂直な主弦の振動　向きがずれると合成は振幅の和より小さくなります　スローは断面のみ";
            else if (ui.historyPanel)
                status = ui.history.pinned() ? L"履歴を表示中　ドラッグで移動　ホイールで 1 コマずつ　音と下の鍵盤は現在の演奏"
                                             : L"ドラッグして断面を確認　紫の目盛りは離鍵からダンパーの全閉まで　弦の青は共鳴";
            else if (hoverAt(KeepBlow))
                status = ui.reference.trace.midi ? L"保存していた基準の波形を消します"
                                                 : L"この一打を基準に残します　次の打鍵と同じ目盛りで比較できます";
            else if (hoverAt(Keys) || hoverAt(LowerKey) || hoverAt(HigherKey))
                status = L"左クリックで演奏　右クリックで断面を固定　← → で半音ずつ移動";
            else if (ui.forcePanel) {
                status = L"波形にマウスを合わせて各点を確認";
                if (const auto* t = frame.stats.contact(ui.focusKey); t && t->count)
                    status += L"　緑は指令から " + fixed(t->delay * 1000, 3) + L" ms で接触";
                if (ui.reference.trace.midi)
                    status += L"　金は基準の打鍵（ソフト " + fixed(ui.reference.shift * 100, 0) + L"%）";
            } else
                status = L"鍵盤を右クリックして固定　← → で移動　F4 で戻る　　C  ソフト　V  ソステヌート　B  "
                         L"ハーフ　Space  サステイン";
        } else if (!ui.editing && hoverAt(Dynamics)) {
            status =
                L"強弱幅　手弾き・曲の次の打鍵と WAV の音量・音色に反映　1 / 64 / 127 の響きと楽譜・MIDI の値は維持";
        } else if (!ui.editing && hoverAt(Room)) {
            status = L"残響　0% は室内反射なし、100% は近くで聴く響き。右に動かすとホールの余韻が広がります";
        } else if (ui.editing) {
            if (ui.numberEntry)
                status = L"1〜127 を入力    Enter で確定    Esc で取消";
            else if (hoverAt(NoteSlider) || hoverAt(NoteValue))
                status = L"選択音の強さ　数値をクリックして入力    ↑ ↓ で 1 ずつ変更    F3 で試聴";
            else if (hoverAt(Overview))
                status = L"曲全体の音をクリックして選択　下の列は 1 音ずつ表示します";
            else
                status = L"音を上下にドラッグ　← → 選択　↑ ↓ 強弱　F2 数値入力　F3 試聴　Ctrl + S 別名保存";
        } else {
            for (int k = 21; k <= 108; ++k) {
                if (!frame.stats.keys[k]) continue;
                if (status.empty()) status = L"押鍵中　";
                if (status.size() > 70) {
                    status += L"…";
                    break;
                }
                status += pitch(k) + L"   ";
            }
            if (!status.empty())
                c = gold;
            else
                status =
                    L"Z/X  オクターブ　 C  ソフト　 V  ソステヌート　 B  ハーフ　 Space  サステイン　 "
                    L"N  ゆっくり離鍵　 Enter  再生・一時停止　 Esc  全音停止";
        }
        canvas.text(RectF(margin, layout.bottom, layout.width - 380, layout.height), status, 13, c);
        if (frame.running) {
            wstring engine = std::to_wstring(frame.stats.period) + L" frames    /    " +
                             fixed(1.e3 * frame.stats.period / frame.stats.rate) + L" ms    /    DSP  " +
                             fixed(frame.stats.load * 100, 0) + L"%";
            canvas.text(RectF(layout.width - 380, layout.bottom, layout.width - margin, layout.height), engine,
                        14, frame.stats.load > .85 ? gold : mute, endText, 3);
        }
    }
    int selectedValue() const {
        return ui.dragging == Lane || ui.dragging == NoteSlider ? ui.dragValue
                                                                : frame.editor.notes()[ui.noteIndex].velocity;
    }

    void draw() {
        header();
        stage(frame.position);
        transport(frame.position);
        instrumentStrip();
        keyboardView();
        footer();
    }
};

PianoView::PianoView() : canvas(std::make_unique<Canvas>()) {
}
PianoView::~PianoView() = default;

void PianoView::draw(HWND wnd, Layout& layout, const ViewState& ui, const Frame& frame) {
    RECT area{};
    if (!GetClientRect(wnd, &area) || !layout.resize(area.right, area.bottom, ui.interior)) return;
    try {
        canvas->begin(wnd, area.right, area.bottom, layout.scale);
        Scene{*canvas, layout, ui, frame}.draw();
        if (SUCCEEDED(canvas->rt->EndDraw())) return;
    } catch (const RecreateTarget&) {
        // Let the next normal timer tick retry. Keep the editor, input
        // subscriptions and audio stream alive even during a GPU reset.
    }
    canvas->discardTarget();
    layout.painted.trace.midi = 0;
    layout.targets.clear();
}

void PianoView::drawStill(IWICBitmap& bitmap, const ViewState& ui, const Frame& frame) {
    UINT w{}, h{};
    checked(bitmap.GetSize(&w, &h));
    Layout geometry;
    if (!geometry.resize(w, h, ui.interior)) throw std::invalid_argument("Empty bitmap");
    Canvas still;
    checked(still.graphics->CreateWicBitmapRenderTarget(&bitmap, RenderTargetProperties(), &still.rt));
    still.beginScene(geometry.scale);
    Scene{still, geometry, ui, frame}.draw();
    checked(still.rt->EndDraw());
}
} // namespace piano::desktop
