#include "instrument.h"
#include "overhead.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace piano::desktop {
namespace {
using namespace D2D1;
using Microsoft::WRL::ComPtr;
using Point = D2D1_POINT_2F;
using Color = unsigned;
constexpr Color ebony = 0x101012, copper = 0xfa9960, maple = 0xe7b780, bone = 0xffefcf, mint = 0x87e9c9,
                light = 0xfde0a6, wine = 0x8c2730;

float unit(float value) {
    return std::clamp(value, 0.f, 1.f);
}

float smooth(float t) {
    t = unit(t);
    return t * t * (3 - 2 * t);
}

Point between(Point a, Point b, float k) {
    return {a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k};
}

void check(HRESULT hr) {
    if (hr == D2DERR_RECREATE_TARGET) throw RecreateTarget{};
    if (FAILED(hr)) throw std::runtime_error("内部図を描画できません");
}

// All geometry uses local coordinates. Save and restore transforms even
// when nesting the hammer, wippen and key inside the section drawing.
struct Transform {
    ID2D1RenderTarget& target;
    Matrix3x2F saved;
    Transform(ID2D1RenderTarget& t, Matrix3x2F m) : target(t) {
        target.GetTransform(&saved);
        target.SetTransform(m * saved);
    }
    ~Transform() { target.SetTransform(saved); }
};

struct Path {
    ComPtr<ID2D1PathGeometry> shape;
    ComPtr<ID2D1GeometrySink> sink;

    Path(ID2D1Factory& factory, Point start) {
        check(factory.CreatePathGeometry(&shape));
        check(shape->Open(&sink));
        sink->BeginFigure(start, D2D1_FIGURE_BEGIN_FILLED);
    }
    void line(float x, float y) { sink->AddLine({x, y}); }
    void curve(float x, float y, float u, float v, float a, float b) {
        sink->AddBezier(BezierSegment({x, y}, {u, v}, {a, b}));
    }
    void finish(bool closed = true) {
        sink->EndFigure(closed ? D2D1_FIGURE_END_CLOSED : D2D1_FIGURE_END_OPEN);
        check(sink->Close());
    }
};

struct Painter {
    ID2D1RenderTarget& target;
    ComPtr<ID2D1Factory> factory;
    ComPtr<ID2D1SolidColorBrush> solid;

    explicit Painter(ID2D1RenderTarget& rt) : target(rt) {
        target.GetFactory(&factory);
        check(target.CreateSolidColorBrush(ColorF(0), &solid));
    }
    ID2D1Brush* paint(Color color, float opacity = 1) {
        solid->SetColor(ColorF(color, opacity));
        return solid.Get();
    }
    ComPtr<ID2D1LinearGradientBrush> grain(Point a, Point b, std::initializer_list<Color> colors) {
        D2D1_GRADIENT_STOP stops[8]{};
        UINT n = 0;
        for (Color c : colors) {
            stops[n] = {float(n) / (colors.size() - 1), ColorF(c)};
            ++n;
        }
        ComPtr<ID2D1GradientStopCollection> collection;
        check(target.CreateGradientStopCollection(stops, n, &collection));
        ComPtr<ID2D1LinearGradientBrush> gradient;
        check(target.CreateLinearGradientBrush(LinearGradientBrushProperties(a, b), collection.Get(),
                                               &gradient));
        return gradient;
    }
    void box(float x, float y, float w, float h, Color c, float radius = 0, float opacity = 1) {
        target.FillRoundedRectangle(RoundedRect(xywh(x, y, w, h), radius, radius), paint(c, opacity));
    }
    void wash(float x, float y, float w, float h, std::initializer_list<Color> colors, float radius = 0) {
        auto brush = grain({x, y}, {x, y + h}, colors);
        target.FillRoundedRectangle(RoundedRect(xywh(x, y, w, h), radius, radius), brush.Get());
    }
    void stroke(Path& path, Color c, float width, float opacity = 1) {
        target.DrawGeometry(path.shape.Get(), paint(c, opacity), width);
    }
    void fill(Path& path, Point a, Point b, std::initializer_list<Color> colors) {
        auto brush = grain(a, b, colors);
        target.FillGeometry(path.shape.Get(), brush.Get());
    }
    void line(float x, float y, float u, float v, Color c, float width = 1, float opacity = 1) {
        target.DrawLine({x, y}, {u, v}, paint(c, opacity), width);
    }
    void oval(float x, float y, float rx, float ry, Color c, float opacity = 1) {
        target.FillEllipse(Ellipse({x, y}, rx, ry), paint(c, opacity));
    }
    void bolt(float x, float y, float r) {
        oval(x, y + r * .2f, r * 1.08f, r, 0x331e12, .9f);
        oval(x, y, r, r, 0x8d6540);
        oval(x - .15f * r, y - .28f * r, .8f * r, .74f * r, 0xffe1a1);
        oval(x, y, .57f * r, .57f * r, 0x704027);
        line(x - .45f * r, y + .2f * r, x + .45f * r, y - .2f * r, light, .17f * r);
    }
};

using overhead::boardH;
using overhead::boardW;
using overhead::course;
using overhead::damperHalfHeight;
using overhead::damperHalfWidth;
using overhead::hammerHalfWidth;
using overhead::hammerHeight;

void rim(Painter& p) {
    Path shape(*p.factory.Get(), {12, 282});
    shape.line(20, 60);
    shape.curve(20, 19, 53, 9, 110, 9);
    shape.curve(191, 9, 252, 24, 298, 73);
    shape.curve(381, 160, 446, 68, 529, 142);
    shape.curve(543, 155, 546, 175, 546, 196);
    shape.line(549, 282);
    shape.finish();
    for (float depth : {10.f, 7.f, 4.f, 1.f}) {
        Transform shift(p.target, Matrix3x2F::Translation(1, depth));
        p.stroke(shape, 0x020507, 13, .48f);
    }
    p.fill(shape, {60, 230}, {226, -14}, {0x2c1d18, 0xb77a41, 0xe3b570, 0xb7894c, 0x654329});
    p.stroke(shape, 0x030305, 13);
    p.stroke(shape, 0x60564c, 10);
    p.stroke(shape, 0x191518, 8);
    p.stroke(shape, 0x794625, 4);
    p.stroke(shape, 0xe6ba73, 1.6f);

    // Fine spruce grain. Bound it to the inside of the casting.
    ComPtr<ID2D1Layer> clip;
    check(p.target.CreateLayer(&clip));
    p.target.PushLayer(LayerParameters(InfiniteRect(), shape.shape.Get()), clip.Get());
    for (int j = 0; j < 450; ++j) {
        float x = j * 1.8f - 220;
        float a = .04f + .05f * std::abs(std::sin(j * 7.13f));
        p.line(x, 270, x + 218, 0, j % 3 ? 0xffe9a4 : 0x421604, j % 23 ? .8f : 2.3f, a);
    }
    p.target.PopLayer();

    Path arch(*p.factory.Get(), {24, 246});
    arch.line(32, 67);
    arch.curve(32, 20, 71, 21, 122, 21);
    arch.curve(185, 21, 248, 45, 285, 84);
    arch.curve(369, 168, 454, 86, 519, 151);
    arch.curve(535, 166, 532, 188, 535, 245);
    arch.finish(false);
    p.stroke(arch, 0x391e0e, 22, .7f);
    p.stroke(arch, 0xe8b76e, 17);
    auto metal = p.grain({85, 30}, {482, 188}, {0xb07b35, 0xf1ca80, 0xaa7339, 0xefd190, 0xb57f38});
    p.target.DrawGeometry(arch.shape.Get(), metal.Get(), 14);
    for (Point pt : {Point{49, 35},
                     {101, 22},
                     {177, 28},
                     {249, 54},
                     {313, 107},
                     {387, 124},
                     {461, 126},
                     {519, 152},
                     {532, 187},
                     {28, 174},
                     {31, 105}})
        p.bolt(pt.x, pt.y, 3.1f);
}

void strings(Painter& p, int start, int stop) {
    // One hitch marker per course. A separate ledge on the frame leaves
    // a visible length of wire behind the soundboard bridge.
    Point back = course(start).hitch();
    Path shelf(*p.factory.Get(), {back.x - 3.2f, back.y - 1.1f});
    for (int i = start; i < stop; ++i) {
        Point a = course(i).hitch();
        shelf.line(a.x, a.y);
    }
    back = course(stop - 1).hitch();
    shelf.line(back.x + 3.2f, back.y + 1);
    shelf.finish(false);
    p.stroke(shelf, 0x472813, 8, .85f);
    p.stroke(shelf, 0xffdb8e, 6.7f);
    p.stroke(shelf, 0xbb8746, 5.3f);
    Point tip = course(start).bridge;
    Path bridge(*p.factory.Get(), {tip.x - 4, tip.y - 1});
    for (int i = start; i < stop; ++i) {
        Point a = course(i).bridge;
        bridge.line(a.x, a.y);
    }
    tip = course(stop - 1).bridge;
    bridge.line(tip.x + 4, tip.y + .8f);
    bridge.finish(false);
    {
        Transform shift(p.target, Matrix3x2F::Translation(0, 4));
        p.stroke(bridge, 0x341709, 13, .76f);
    }
    p.stroke(bridge, 0x501f0a, 11);
    p.stroke(bridge, 0xc9884b, 8);
    p.stroke(bridge, 0x936032, 5);
    p.stroke(bridge, 0xd6a159, 3);

    for (int i = start; i < stop; ++i) {
        const auto& wire = course(i);
        auto a = wire.front, b = wire.bridge, c = wire.hitch();
        float thick = wire.thickness();
        for (int j = 0; j < wire.wires; ++j) {
            float offset = wire.offset(j);
            float x = a.x + offset, y = b.x + offset;
            float shadow = wire.wound ? 4.3f : 1;
            p.line(x + shadow, a.y + 1, y + shadow, b.y + 3, 0x241106, thick + 1, .48f);
            p.line(x, a.y, y, b.y, wire.wound ? 0x8f4324 : 0x4c3e32, thick + .6f);
            p.line(x - .25f, a.y, y - .25f, b.y, wire.wound ? 0xe0925d : 0xeee1c5, thick, .88f);
            p.line(x - .55f, a.y, y - .55f, b.y, wire.wound ? 0xffd1a1 : 0xffffff, thick * .34f, .85f);
            const auto end = wire.tail(j);
            p.line(y, b.y, end.x, end.y, 0xf1e0bb, .78f);
            p.oval(y, b.y, .67f, 1.3f, 0x35220d);
            p.oval(y - .16f, b.y - .38f, .4f, .63f, 0xd8c39d);
            const auto pin = wire.tuningPin(j);
            p.line(x, a.y, pin.x, pin.y, 0x514032, 1.2f);
            p.line(x - .22f, a.y, pin.x - .22f, pin.y, 0xffe9bd, .48f);
            p.oval(pin.x + .45f, pin.y + .5f, 1.68f, 1.81f, 0x613714);
            p.oval(pin.x, pin.y, 1.37f, 1.57f, 0x34383c);
            p.oval(pin.x - .28f, pin.y - .48f, .75f, .63f, 0xd9e1db);
        }
        p.oval(c.x, c.y, 1.5f, 1.3f, 0x54351b);
        p.oval(c.x - .28f, c.y - .44f, 1, .74f, light);
        p.line(a.x - 2.2f, a.y, a.x + 2.2f, a.y, 0x4b2b19, 2.4f);
        p.line(a.x - 1.94f, a.y - .44f, a.x + 1.94f, a.y - .44f, 0xf5c070, 1.05f);
    }
}

void casting(Painter& p, Point start, Point stop, float size) {
    float angle = std::atan2(stop.y - start.y, stop.x - start.x);
    float length = std::hypot(stop.x - start.x, stop.y - start.y);
    Transform beam(p.target,
                   Matrix3x2F::Rotation(angle * 57.29578f) * Matrix3x2F::Translation(start.x, start.y));
    Path rail(*p.factory.Get(), {0, -size * 1.45f});
    rail.curve(12, -size * .2f, length - 16, -size * .35f, length, -size * 1.2f);
    rail.line(length, size * 1.2f);
    rail.curve(length - 14, size * .48f, 11, size * .26f, 0, size * 1.45f);
    rail.finish();
    {
        Transform shadow(p.target, Matrix3x2F::Translation(-3, 3));
        p.target.FillGeometry(rail.shape.Get(), p.paint(0x2e1509, .59f));
    }
    p.stroke(rail, 0x8d501c, 2);
    p.fill(rail, {0, -size}, {0, size}, {0x8a4c1e, 0xd59c4d, 0xffdf96, 0xe0ab5b, 0x94612a});
    p.line(4, -size * .35f, length - 5, -size * .35f, 0xffeba7, 1.35f);
    p.bolt(3, 0, 3.7f);
    p.bolt(length - 4, 0, 3);
}

void soundboard(Painter& p) {
    rim(p);
    // Cast treble wing: raised lip, recessed apertures and angled light.
    Path wing(*p.factory.Get(), {392, 125});
    wing.curve(463, 111, 525, 131, 531, 182);
    wing.line(532, 214);
    wing.curve(478, 188, 422, 161, 392, 145);
    wing.finish();
    p.stroke(wing, 0x844e1d, 2);
    p.fill(wing, {423, 128}, {512, 187}, {0xdda85b, 0xf8cd7c, 0xcb934a, 0xb17a38});
    for (Point center : {Point{426, 138}, {465, 149}, {502, 166}}) {
        float x = center.x, y = center.y, r = x < 440 ? 9.f : 13.5f;
        p.oval(x, y, r + 2, r * .66f + 2, 0x8a4d19);
        p.oval(x, y + 1, r + 2, r * .66f + 1, 0xf8d58b);
        p.oval(x, y, r, r * .66f, 0x4f301d);
        p.oval(x, y + 1.2f, r - 1, r * .52f, 0x805233);
        p.oval(x, y + 2.2f, r - 1.3f, r * .39f, 0xb77a42);
    }
    // This part of the plate is under both planes, including the runs
    // from the forward bearings to each individual tuning pin.
    p.wash(16, 227, 528, 28, {0x5c3714, 0xe3bb68, 0x92581d, 0xc68637, 0x533219}, 3);
    p.box(19, 249, 523, 5, wine);
    strings(p, firstTriple - 21, 88);
}
void bassStrings(Painter& p) {
    strings(p, 0, firstTriple - 21);
}
void frontCasting(Painter& p) {
    for (const auto& rib : overhead::struts)
        casting(p, rib.start, rib.stop, rib.width);
    // The bass-to-tenor break carries a broad foot and the action rail
    // has narrower supports where the other plate struts land.
    Path foot(*p.factory.Get(), {132, 229});
    foot.curve(135, 235, 135, 245, 132, 253);
    foot.line(164, 253);
    foot.curve(162, 241, 158, 235, 146, 228);
    foot.finish();
    p.stroke(foot, 0x643516, 1.8f);
    p.fill(foot, {133, 239}, {163, 242}, {0x935620, 0xe9bd76, 0xf4ce84, 0xc2843d, 0x70411f});
    p.line(135, 249, 161, 249, 0xf6dc9e, 1);
    p.bolt(146, 241, 4.5f);
    p.wash(14, 253, 532, 27, {0x1b100e, 0x130d0c, 0x2b170e, 0x3d281d});
    p.wash(26, 256, 508, 6, {0x19130e, 0x64452f, 0xab7650, 0x342014});
    p.line(29, 263, 531, 263, 0xae6248, 1, .7f);
    for (float x : {148.f, 328.f, 417.f}) {
        float half = x < 200 ? 11.f : 4;
        p.box(x - half - 1, 253, half * 2 + 2, 28, 0x140d0a, 2);
        p.wash(x - half, 254, half * 2, 26, {0xa36838, 0x513317, 0x302418, 0x7f532b, 0x3f2719}, 2);
        p.line(x - half + .6f, 257, x - half + .6f, 278, 0xf2c88c, .9f);
        p.bolt(x, 258, 2.3f);
        p.bolt(x, 276, 2.3f);
    }
    p.wash(11, 280, 539, 8, {0x785242, 0x32170f, 0x1d1213, 0x544337});
    p.line(14, 282, 547, 282, 0xf3c481, .9f);
    for (float x : {13.f, 529.f}) {
        p.wash(x, 222, 17, 61, {0x31201a, 0x08080a, 0x352823, 0x0c0909}, 2);
        p.bolt(x + 8, 240, 3.1f);
    }
}

constexpr Color sky = 0x8acbff;
void bank(Painter& p, const Mechanism& mechanism, const ViewState& ui, float seconds, int hot, bool bass) {
    int split = firstTriple - 21;
    for (int i = bass ? 0 : split; i < (bass ? split : 88); ++i) {
        const auto& m = mechanism.courses[i];
        const auto& wire = course(i);
        const auto a = wire.front, b = wire.bridge;
        float vibration = unit(m.vibration);
        bool focus = i + 21 == ui.focusKey, hover = i + 21 == hot;

        // A narrow blue strand on the same course. Avoid a second halo on
        // a fresh blow, where the direct motion dominates the picture.
        if (ui.showResonance && m.sympathetic > .12f && vibration < .32f) {
            float glow = unit((m.sympathetic - .12f) * 1.75f) * (1 - smooth(vibration / .32f));
            float bow = 2.6f * glow * std::sin(seconds * (13 + i * .083f) + i);
            p.line(a.x, a.y, b.x, b.y, 0x082d52, 3.8f, .77f * glow);
            p.line(a.x, a.y, b.x, b.y, sky, 3.f, .36f * glow);
            Point prev = a;
            for (int j = 1; j <= 8; ++j) {
                float t = j * .125f;
                Point next = wire.at(t);
                next.x += 4 * t * (1 - t) * bow;
                p.line(prev.x, prev.y, next.x, next.y, sky, 1.55f, glow);
                prev = next;
            }
        }

        if (vibration > .002f || hover || focus) {
            Color tone = hover ? 0xffffff : vibration > .002f ? 0x86ffdf
                         : ui.showResonance && m.sympathetic > .12f ? sky : light;
            float glow = unit(2.6f * vibration);
            float strength = hover || focus ? 1.f : glow;
            p.line(a.x, a.y, b.x, b.y, 0x1b1411, 4.5f, .65f * strength);
            p.line(a.x, a.y, b.x, b.y, tone, 7, .26f * strength);
            p.line(a.x, a.y, b.x, b.y, tone, 1.6f, .77f * strength);
            if (vibration > .002f) {
                float bow = (3.5f * glow) * std::sin(seconds * (17 + i * .095f) + i);
                Point prev = a;
                for (int j = 1; j <= 16; ++j) {
                    float t = j / 16.f;
                    Point next = wire.at(t);
                    next.x += 4 * t * (1 - t) * bow;
                    p.line(prev.x, prev.y, next.x, next.y, tone, 1.8f, glow);
                    prev = next;
                }
            }
        }
    }
}

// One small texture contains each moving part in three states.
// Reuse its contours across 88 positions rather than tessellating
// hundreds of identical rounded rectangles on every repaint.
void movingParts(Painter& p) {
    for (int i = 0; i < 3; ++i) {
        float x = i * 10.f + 5;
        p.box(x - damperHalfWidth, 2, 2 * damperHalfWidth, 2 * damperHalfHeight, 0x150e0d, 1);
        p.box(x - 1.8f, 2.7f, 3.6f, 8, 0x402d21, .6f);
        p.line(x - 1.46f, 2.9f, x - 1.46f, 10, 0x9f8872, .55f);
        p.box(x - 1.82f, 10.6f, 3.64f, 2.1f, i == 2 ? copper : i == 1 ? mint : 0xd4b88f);
        x += 30;
        p.box(x - 2.2f, 2.3f, 5.2f, 13, 0, .7f, .5f);
        p.box(x - hammerHalfWidth, 1, 2 * hammerHalfWidth, hammerHeight, wine, 1);
        p.box(x - hammerHalfWidth, 1, 2 * hammerHalfWidth, 8, i == 1 ? 0xffb461 : 0xd5b18b, 1.2f);
        p.box(x - 2.02f, 1, 4.04f, 4, i == 2 ? mint : bone, 1.3f);
    }
}
void actionRail(Painter& p, ID2D1Bitmap* parts, const Layout& layout, const Mechanism& mechanism,
                const ViewState& ui, int hot) {
    auto drawPart = [&](int part, float x, float y) {
        p.target.DrawBitmap(parts, xywh(x - 5, y, 10, 17), 1, D2D1_BITMAP_INTERPOLATION_MODE_LINEAR,
                            xywh(part * 10.f, 0, 10, 17));
    };
    for (int i = 0; i < 88; ++i) {
        const auto& m = mechanism.courses[i];
        const auto& d = layout.dampers[i];
        bool focus = i + 21 == ui.focusKey, hover = i + 21 == hot;
        if (d.visible) {
            if (m.lift > .04f) p.line(d.x, d.y, d.x, d.rest + 2.5f, mint, 2.2f);
            drawPart(m.latched ? 2 : m.lift > .02f ? 1 : 0, d.x, d.y - (2 + damperHalfHeight));
        }
        const auto [x, y, contact] = layout.hammers[i];
        p.line(x, 279, x, y, 0xbe804c, 2.2f);
        drawPart(contact ? 5 : m.held ? 4 : 3, x, y - 1);
        if (m.held || m.latched || m.vibration > .01f)
            p.box(x - 2.25f, 278, 4.5f, 3, m.latched ? copper : m.held ? light : mint, .7f);
        if (hover && !focus) {
            p.oval(x, 289, 4.2f, 4.2f, ebony);
            p.oval(x, 289, 2.8f, 2.8f, 0xffffff);
        }
    }
    focusMark(p.target, *p.solid.Get(), layout.hammers[ui.focusKey - 21].x, 284, 4.2f);
}

// Side section. The key rotates about its balance rail. A capstan lifts
// the wippen, the jack escapes under the knuckle, and the hammer swings
// about a fixed flange. The checked head stays short of the strings.
constexpr float letOff = .70f, resetKey = .50f, catchHeight = .66f;
constexpr float radians = 3.14159265f / 180;

// Approximate the driven branch of the two-circle linkage. The jack cap
// (r=3) and roller (r=7.5) must be 10.5 apart. Interpolate the tangent
// solutions at 0, .20, .45 and .70 key travel. No solve in the 88-key loop.
constexpr float driven(float key) {
    return key * (1.432f + key * (-.293f + .1245f * key));
}

ActionPose riseFrom(Travel start, float time, bool loaded) {
    if (time <= 0) return {Phase::Rising, start.key, start.hammer};
    if (time < .90f) {
        float u = time / .90f;
        float key = start.key + (letOff - start.key) * u * u;
        return {Phase::Rising, key, driven(key)};
    }
    // The toe has met its button. The jack pivots away as the key bottoms
    // out; the hammer continues in free flight. Stop short on a miss.
    float u = unit((time - .90f) / .10f);
    float aftertouch = u * (.4f + .6f * u);
    float flight = loaded ? (1 - driven(letOff)) * u : (.96f - driven(letOff)) * u * (2 - u);
    return {Phase::Rising, letOff + (1 - letOff) * aftertouch, driven(letOff) + flight};
}

ActionPose returning(const CourseMotion& course, float sinceCheck, bool slow) {
    if (course.held || course.released < 0) return {Phase::Checked, 1, catchHeight};
    // Stretch only the return stroke. Even a tap released during flight
    // must finish its rebound first. Keep both visual speeds proportional.
    const float duration = (slow ? .116f : .075f) * (1 + course.returnDelay / .075f);
    float key = 1 - smooth(std::min(course.released, sinceCheck) / duration);
    if (key <= 0) return {Phase::Rest, 0, 0};
    if (key <= resetKey) return {Phase::Return, key, driven(key)};
    // The backcheck releases the tail. The spring raises the roller briefly
    // before the jack resets underneath it at a partial key release.
    constexpr float raised = .72f;
    float hammer = driven(resetKey) + (raised - driven(resetKey)) * smooth((key - resetKey) / .35f)
                   - (raised - catchHeight) * smooth((key - .85f) / .15f);
    return {Phase::Return, key, hammer};
}

constexpr float restPad = 173;
float tailTop(float key) {
    // Intersect the rotated key surface with the pickup at x=436.
    float a = 3.25f * key * radians;
    return 196 - (18 + 255 * std::sin(a)) / std::cos(a);
}
float keyLift(ActionPose action, const CourseMotion& course, Travel start) {
    float lift = unit((restPad - tailTop(action.key)) / (restPad - tailTop(1)));
    if (action.phase == Phase::Rising)
        lift = std::max(lift, start.damper * (1 - smooth(course.elapsed / .075f)));
    return lift;
}

void keybed(Painter& p, float angle, bool sharp) {
    p.wash(16, 206, 516, 8, {0x967149, 0x3d2417, 0x201514}, 1);
    p.wash(166, 196, 30, 10, {0xb97844, 0x73451f}, 1);
    p.box(169, 194, 24, 4, wine, 1);
    p.box(178, 169, 5, 26, 0x927448, 1);
    p.box(38, 203, 45, 3, 0x396353, 1);
    p.box(411, 196, 26, 10, 0x396353, 1);
    Transform key(p.target, Matrix3x2F::Rotation(angle, {181, 196}));
    p.wash(21, 178, 424, 17, {0xf6d398, 0xdba467, 0xb8814e, 0x815335}, 1);
    p.line(145, 184, 441, 184, 0x916337, .8f, .6f);
    p.line(139, 190, 427, 190, 0x563623, .7f, .46f);
    p.box(174, 176, 14, 4, wine, .8f);
    p.bolt(181, 188, 4.2f);
    for (float x : {74.f, 98.f, 120.f}) {
        p.oval(x, 187, 5.1f, 5.1f, 0x704629);
        p.oval(x, 187, 4, 4, 0x746658);
        p.oval(x - 1, 186, 2, 2, 0xb6a17c);
    }
    if (sharp) {
        p.wash(58, 162, 77, 16, {0x888a85, 0x312f30, 0x0e1011}, 2);
        p.line(60, 162, 134, 162, bone, 1);
    } else {
        p.wash(18, 172, 116, 7, {0xfffbea, 0xffefd3, 0xcaa778}, 1.5f);
        p.box(19, 177, 4, 18, 0xfdeac5, 1);
    }
    // Adjustable capstan and the check attached to the key tail.
    p.wash(274, 165, 6, 14, {0xc28f3e, 0xffeb96, 0xa56b2a});
    p.oval(277, 166.5f, 5, 3.5f, 0xffdd8c);
    p.wash(272, 166, 10, 4, {0xffdd8c, 0x946022}, 1);
    p.line(397, 179, 397, 145, 0xe4d0a0, 3);
    p.line(397, 179, 397, 145, 0x966646);
    p.line(394, 158, 402, 136, maple, 10);
    p.line(388, 156, 396, 134, 0xb24e45, 4);
}

void wippen(Painter& p, const ActionLinks& links) {
    // Fixed mounting and regulating button sit behind the pivoted train.
    // Action rail and flange screws. Keep the cast support in shadow
    // behind the mechanism so the moving parts read in silhouette.
    p.line(210, 112, 331, 161, 0x090808, 14, .42f);
    p.line(210, 110, 331, 159, 0x674926, 9);
    p.line(209, 106, 331, 155, 0x99734e, 1.5f);
    p.wash(191, 95, 48, 11, {0xdbb581, 0x925b33}, 1);
    p.wash(194, 105, 45, 10, {0xe2b057, 0x9c5d22}, 1);
    p.line(238, 113, 238, 134, light, 3);
    p.box(232, 130, 12, 5, maple, 1);
    p.box(232, 134, 13, 3.1f, wine);
    p.wash(327, 158, 39, 11, {0xf7cc71, 0x9c6426}, 1);
    p.line(339, 151, 340, 162, 0xd19760, 11);

    Transform travel(p.target, Matrix3x2F::Rotation(links.wippen, {339, 152}));
    p.wash(247, 147, 94, 10, {0xffdba1, 0xd8a36c, 0x985c33}, 3);
    p.box(262, 155, 27, 6, 0xb67a47, 1);
    p.box(263, 161, 25, 2, wine, 1);
    p.line(305, 150, 294, 125, maple, 9);
    p.line(303, 149, 292, 125, 0x916239, 1);
    // Repetition spring, lever and regulating screw.
    p.line(320, 148, 319, 130, light, 1.7f);
    p.line(319, 130, 291, 135, light, 1.7f);
    p.oval(299, 136, 4.5f, 4.5f, 0x7d4e2b);
    p.oval(299, 136, 3, 3, 0xe5b463);
    {
        Transform lever(p.target, Matrix3x2F::Rotation(links.lever, {294, 126}));
        p.wash(240, 121, 83, 8, {0xffdb9f, 0xb57f45}, 2);
        p.line(314, 123, 314, 138, 0xd9bb77, 2.2f);
        p.line(310, 123, 318, 123, light, 3);
        p.bolt(294, 126, 4);
    }
    {
        Transform jack(p.target, Matrix3x2F::Rotation(links.jack, {250.5f, 151}));
        p.oval(250.5f, 124.38f, 3, 3, 0xb65645);
        p.wash(247.5f, 124.38f, 6, 29, {0xffd29a, 0xdb9c64, 0xb87c43}, 1);
        p.line(250.5f, 151, 244.3f, 145, maple, 4);
        p.oval(244.3f, 145, 2, 2, maple);
        p.line(249, 152, 243, 146, 0xa16e3d, 1);
        p.bolt(250.5f, 151, 3);
    }
    p.bolt(339, 152, 4.1f);
}

void hammerHead(Painter& p, float angle, bool contact, int key) {
    Transform pivot(p.target, Matrix3x2F::Rotation(angle, {232, 99}));
    p.oval(254, 108, 7.5f, 7.5f, 0x945a38);
    p.oval(254, 108, 6, 6, 0xe7b47e);
    p.oval(254, 108, 3, 3, 0x93623d);
    p.box(250, 99, 8, 9, 0x7b4e22, .8f);
    p.wash(226, 95, 163, 8, {0xffe6a8, 0xe3b070, 0x985827}, 3);
    p.line(230, 100, 384, 100, 0x794222, .8f, .5f);
    p.bolt(232, 99, 5);
    {
        // Vary the felt across registers without scaling the checked tail.
        Transform taper(p.target, Matrix3x2F::Scale(1.08f - .22f * (key - 21) / 87, 1, {384, 99}));
        Path head(*p.factory.Get(), {367, 69});
        head.curve(367, 58, 374, 51, 384, 51);
        head.curve(395, 51, 402, 59, 401, 70);
        head.curve(401, 79, 399, 86, 393, 91);
        head.line(375, 91);
        head.curve(370, 85, 367, 77, 367, 69);
        head.finish();
        p.stroke(head, 0x4f351f, 2);
        p.fill(head, {367, 56}, {400, 77}, {0xfffee7, 0xffeaca, 0xdec09b, 0xc39669});
        p.oval(384, 77, 11.3f, 14.5f, wine);
    }
    Path core(*p.factory.Get(), {376, 77});
    core.curve(376, 61, 393, 62, 392, 78);
    core.line(391, 109);
    core.curve(391, 114, 381, 116, 380, 110);
    core.line(376, 77);
    core.finish();
    p.fill(core, {377, 72}, {392, 75}, {0xa26038, 0xf5cc8e, 0xbb7840});
    p.line(383, 73, 385, 110, 0x9e5b33, .85f);
    p.bolt(384, 99, 4.1f);
    if (contact) {
        p.oval(384, 51, 24, 11, 0x93ffde, .12f);
        p.oval(384, 51, 14, 4, mint, .4f);
        p.line(377, 51, 391, 51, 0xffffff, 2);
    }
}

void damper(Painter& p, const CourseMotion& m, const ActionLinks& links) {
    if (m.undamped) return;
    float y = links.feltBottom, rod = links.rodJoint, pad = links.padBottom;
    Color felt = m.latched ? copper : links.lift > .01f ? mint : 0xd2c5ac;
    p.line(459, y - 11, 459, rod, 0x938579, 3.1f);
    p.line(458.3f, y - 11, 458.3f, rod, 0xf3e7d6, 1);
    p.wash(446, 96, 26, 9, {0xffcd7b, 0x976124}, 1);
    p.box(452, 104, 14, 3, wine, 1);
    p.line(436, pad - 6, 519, 171, maple, 8);
    p.line(436, pad - 3, 519, 174, 0x8f5229, 2);
    p.oval(436, pad - 2.5f, 6, 2.5f, felt);
    p.bolt(519, 171, 5);
    p.wash(453, rod - 17, 12, 21, {0xffd47b, 0xa36227}, 2);
    p.bolt(459, rod - 10, 3);
    p.wash(477, links.railTop + 3, 52, 9, {0x99744c, 0x653419}, 1);
    p.box(482, links.railTop, 22, 3, 0x477666);
    p.line(475, 143, 517, 168, 0x5e452e, 6);
    p.line(475, 141, 517, 166, 0x87623e, 1);
    p.oval(475, 143, 6, 6, m.latched ? copper : 0x704829);
    p.bolt(475, 143, 4.5f);
    if (m.latched) p.line(475, 143, 461, rod - 6, copper, 3.6f);
    for (float x : {433.f, 464.f}) {
        p.box(x, y - 9, 20, 9, felt, 1);
        p.line(x + 1, y - 3, x + 19, y - 3, ebony, .8f, .35f);
    }
    p.box(428, y - 13, 60, 4, wine, 1);
    p.wash(427, y - 23, 62, 11, {0xbca28c, 0x52392a, 0x211915, 0x69422c}, 2);
    p.bolt(458, y - 18, 2.6f);
}

// Looking along the speaking length reveals the sideways motion that
// cannot be seen in profile. A monochord still meets the displaced felt.
void endView(Painter& p, int count, Shift rail, float lift) {
    float shift = rail.position;
    float width = count == 1 ? 22.f : count * 15.f - 2;
    // The left edge of the felt narrows the contact patch progressively.
    // The left wire remains coupled until its actual force weight is zero.
    float x = 79 + (count == 1 ? 5.f * shift : 10.f * shift);
    float y = 79 - 25 * lift;
    p.line(79, 40, 79, 124, 0xffffff, 1, .09f);
    for (int j = 0; j < count; ++j) {
        float dx = 79 + 15 * (j - .5f * (count - 1));
        p.oval(dx, 51, 4, 4, ebony);
        bool omitted = j == 0 && rail.firstLoad == 0;
        if (omitted) {
            p.oval(dx, 51, 4, 4, 0xa8b4b6);
            p.oval(dx, 51, 2.5f, 2.5f, 0x1a2223);
            p.line(dx - 3, 60, dx + 3, 66, 0xa8b4b6, 1.5f);
            p.line(dx - 3, 66, dx + 3, 60, 0xa8b4b6, 1.5f);
        } else {
            float opacity = j == 0 ? .16f + .84f * rail.firstLoad : 1;
            p.oval(dx, 51, 3, 3, shift > .05f ? mint : count < 3 ? copper : 0xc9d1d2, opacity);
            p.oval(dx - .75f, 50, 1.4f, 1.4f, bone, opacity);
        }
    }
    p.wash(x - 4, y + 27, 8, 22, {0xc38954, 0x8d512f});
    p.wash(x - width * .5f, y, width, 29, {0xfffbea, 0xf1debd, 0xbd8859}, 4);
    p.box(x - width * .5f + 3, y + 17, width - 6, 14, wine, 2);
    p.box(x - width * .5f + 5, y + 20, width - 10, 13, maple, 1);
    p.line(x - width * .5f + 1, y + 3, x + width * .5f - 1, y + 3, bone);
    p.line(58, 40, 114, 40, 0x8d9a97, .9f);
    p.line(114, 40, 109, 37, 0x8d9a97);
    p.line(114, 40, 109, 43, 0x8d9a97);
    p.oval(x, 40, 3, 3, shift > .01f ? mint : light);
}

void section(Painter& p, const Mechanism& state, int key, Travel start, bool slow, bool resonance, float seconds) {
    const auto& m = state.courses[key - 21];
    auto action = pose(m, start, slow);
    bool contact = action.phase == Phase::Impact;
    auto links = actionLinks(action, m, start, state.rail);
    keybed(p, links.key, accidental(key));
    wippen(p, links);
    hammerHead(p, links.hammer, contact, key);
    damper(p, m, links);
    // A bent wire is an amplitude illustration at readable speed. Its
    // supports are fixed. The real per-course modal envelope drives it.
    // During the enlarged approach show only motion from the previous
    // blow. Do not show a stationary wire vibrating before it is struck.
    const bool rising = action.phase == Phase::Rising;
    const float direct = unit((rising ? start.residual : m.vibration) * 1.4f);
    const float passive = resonance ? unit(((rising ? start.induced : m.sympathetic) - .03f) * 1.25f) : 0.f;
    float glow = std::max(direct, passive * .72f);
    Path wire(*p.factory.Get(), {179, 51});
    float phase = std::sin(seconds * (15.f + key * .082f));
    float harmonic = .27f * std::sin(seconds * 27.f);
    float room = unit((1 - action.hammer) * 6);
    for (int i = 1; i <= 32; ++i) {
        float t = i / 32.f;
        float oscillation = phase * std::sin(3.14159f * t) + harmonic * std::sin(6.28318f * t);
        // Keep the enlarged excursion clear of the approaching hammer and
        // taper it where a seated damper touches the wire.
        float support = m.undamped ? 1.f : std::max(links.lift, smooth((std::abs(t - .78f) - .09f) * 12));
        float y = 51 + glow * 5.4f * oscillation * room * support;
        wire.line(179 + 358 * t, y);
    }
    wire.finish(false);
    if (passive > 0) p.stroke(wire, sky, 10, .18f * passive);
    if (direct > .005f) p.stroke(wire, mint, 7, .16f * direct);
    Color color = direct > .09f ? mint : passive > .01f ? sky : m.wires < 3 ? copper : 0xcdd6d2;
    p.stroke(wire, color, m.wires == 1 ? 2.65f : 1.75f);
    for (float x : {179.f, 537.f})
        p.bolt(x, 51, 4);
    endView(p, m.wires, hammerShift(m, action.phase, state.soft), action.hammer);
}

} // namespace

void focusMark(ID2D1RenderTarget& target, ID2D1SolidColorBrush& brush, float x, float y, float size) {
    // A dark edge keeps the marker legible on the white keys and gold
    // pressed keys. Keep the centre open, unlike the solid latch marks.
    for (bool edge : {true, false}) {
        brush.SetColor(D2D1::ColorF(edge ? ebony : light));
        const auto width = (edge ? 1.1f : .55f) * size;
        for (float side : {-1.f, 1.f})
            target.DrawLine({x - side * .15f * size, y}, {x + side * size, y + 1.22f * size}, &brush, width);
    }
}

unsigned capturedDampers(const Mechanism& mechanism) noexcept {
    unsigned count = 0;
    for (const auto& m : mechanism.courses) count += m.latched;
    return count;
}

ActionLinks actionLinks(ActionPose action, const CourseMotion& course, Travel start, float rail) {
    ActionLinks a{};
    a.key = -3.25f * action.key;
    a.wippen = 5 * action.key;
    a.hammer = 16.5f * (1 - action.hammer);
    float aftertouch = unit((action.key - letOff) / (1 - letOff));
    float reset = unit((action.key - resetKey) / .38f);
    a.jack = -20 * (action.phase == Phase::Return ? reset * (2 - reset) : aftertouch);

    // In the wippen's local frame, the lever's top is 5 above its pivot.
    // It follows the roller until the drop stop limits its upward travel.
    // Only the selected section needs this tangent.
    float stop = driven(letOff) + (catchHeight - driven(letOff)) * aftertouch;
    float angle = 16.5f * (1 - std::min(action.hammer, stop));
    Point roller = Matrix3x2F::Rotation(angle, {232, 99}).TransformPoint({254, 108});
    roller = Matrix3x2F::Rotation(-a.wippen, {339, 152}).TransformPoint(roller);
    float dx = 294 - roller.x, dy = roller.y - 126;
    a.lever = (std::asin(-12.5f / std::hypot(dx, dy)) - std::atan2(dy, dx)) / radians;

    // Match Pedals::clearance. During the reconstructed approach the engine
    // has already opened the struck course, but other supports remain live.
    float railLift = smooth((rail - .12f) / .68f);
    float support = course.latched || course.undamped ? 1.f : railLift;
    if (action.phase != Phase::Rising) support = std::max(support, course.lift);
    a.lift = std::max(support, keyLift(action, course, start));
    // Project the same underlever from its pivot (519,171) to the key
    // pickup, the rod and the leading edge of the lifting rail.
    float travel = restPad - tailTop(1);
    a.padBottom = restPad - travel * a.lift;
    a.rodJoint = 171 - (177 - a.padBottom) * (60.f / 83);
    a.feltBottom = 50 - travel * a.lift * (60.f / 83);
    a.railTop = 175 - (177 - restPad + travel * railLift) * (37.f / 83) + 3 * unit(1 - rail / .12f);
    return a;
}

Shift hammerShift(const CourseMotion& course, Phase phase, float current) {
    if (phase == Phase::Rising || phase == Phase::Impact || phase == Phase::Rebound)
        return {course.attackSoft, course.firstLoad};
    // At rest this is only a preview. Use the same una corda geometry as
    // Key::strike. No preview can modify a blow that has already launched.
    if (course.wires <= 1) return {current, 1};
    float fraction = smooth((current - .15f) / .85f);
    return {current, (1 - fraction) * course.wires / (course.wires - fraction)};
}

std::wstring keyStateText(const CourseMotion& course) {
    if (course.held) return L"押鍵中";
    if (course.elapsed < 0) return L"未打鍵";
    if (course.releaseVelocity > 0) return L"離鍵値 " + std::to_wstring(course.releaseVelocity);
    return L"離鍵後";
}

ActionPose pose(const CourseMotion& course, Travel start, bool slow) {
    if (course.elapsed < 0) return {Phase::Rest, 0, 0};
    if (!slow) {
        // Real-time input cannot be anticipated. Latch contact on the first
        // frame that sees force and hold that pose for one display period.
        // The visual decay is independent of the wire's real envelope.
        if (course.impact < 0 && course.elapsed < .05f)
            return riseFrom(start, unit(course.elapsed / .009f), false);
        float t = course.impact < 0 ? course.elapsed : course.impact;
        if (course.impact >= 0 && t < .044f) return {Phase::Impact, 1, 1};
        float drop = .077f - .025f * unit(course.speed / 4);
        if (t < .044f + drop) {
            float u = smooth((t - .044f) / drop);
            return {course.impact >= 0 ? Phase::Rebound : Phase::Return, 1,
                    (course.impact >= 0 ? 1.f : .96f) * (1 - u) + catchHeight * u};
        }
        return returning(course, t - .044f - drop, slow);
    }
    // A repeated stroke can depart from part-way up the arc. Even a
    // staccato attack gets one visible frame of contact at 30 fps.
    bool repeat = start.hammer > .08f;
    float rise = repeat ? .038f : .124f - .052f * unit(course.speed / 4);
    float rebound = rise + (repeat ? .049f : .064f);
    float checkTime = rebound + (repeat ? .055f : .10f);
    float t = course.elapsed;

    if (t < rise) return riseFrom(start, t / rise, course.impact >= 0);
    // Only draw contact after positive force was observed in the model.
    if (course.impact >= 0 && t < rebound) return {Phase::Impact, 1, 1};
    if (t < checkTime) {
        float fall = smooth((t - rebound) / (checkTime - rebound));
        return {course.impact >= 0 ? Phase::Rebound : Phase::Return, 1,
                (course.impact >= 0 ? 1.f : .96f) * (1 - fall) + catchHeight * fall};
    }
    return returning(course, t - checkTime, slow);
}

void MotionHistory::clear() {
    ++epoch;
    samples.clear();
    first = rate = 0;
    cursor = through = -1;
}

void MotionHistory::record(const Mechanism& now, const std::array<Travel, 88>& launch, int sampleRate) {
    if (sampleRate <= 0 || !now.frame) return clear();
    if (!samples.empty()) {
        const auto& end = at(int(samples.size()) - 1).mechanism;
        if (rate != sampleRate || end.generation != now.generation || now.frame < end.frame)
            clear();
        else if (pinned() || now.frame == end.frame)
            return;
    }
    rate = sampleRate;
    // The timer normally supplies about 60 snapshots per two seconds.
    // Keep some headroom for irregular repaints and mouse dispatch.
    if (samples.empty()) samples.reserve(capacity);
    if (samples.size() < capacity)
        samples.push_back({now, launch});
    else {
        samples[first] = {now, launch};
        first = (first + 1) % capacity;
    }
}

double MotionHistory::secondsBack(int index) const {
    return double(at(last()).mechanism.frame - at(index).mechanism.frame) / rate;
}

bool MotionHistory::gapBefore(int index) const {
    // Test before converting to seconds. A 100 ms stall must not change
    // classification as the right edge moves.
    return at(index).mechanism.frame - at(index - 1).mechanism.frame >= std::uint64_t((rate + 9) / 10);
}

double MotionHistory::impactBack(int index, int course) const {
    const auto& c = at(index).mechanism.courses[course];
    if (!c.strike || c.impact < 0 || (!index && c.impact > 0)) return -1.;
    // First observation of positive force for this strike, independent
    // of the drawing speed and of the distance between UI snapshots.
    if (index) {
        const auto& old = at(index - 1).mechanism.courses[course];
        if (old.strike == c.strike && old.impact >= 0) return -1.;
    }
    return secondsBack(index) + c.impact;
}

double MotionHistory::seatedBack(int index, int course) const {
    const auto& m = at(index).mechanism;
    const auto& t = m.courses[course].landing;
    if (!index || t.closed <= at(index - 1).mechanism.frame || t.closed > m.frame || t.closed <= t.off)
        return -1.;
    return double(at(last()).mechanism.frame - t.closed) / rate;
}

double MotionHistory::releaseBack(int index, int course) const {
    const auto& t = at(index).mechanism.courses[course].landing;
    return double(at(last()).mechanism.frame - t.off) / rate;
}

MotionHistory::Press MotionHistory::pressed(int index, int course) const {
    const auto& before = at(index - 1).mechanism.courses[course];
    const auto& after = at(index).mechanism.courses[course];
    if (!before.held && !after.held && after.strike == before.strike) return {};
    // Even an entire key-up interval may fit between paints. Preserve
    // the gap before the latest restrike, including with a lifted rail.
    double span = double(at(index).mechanism.frame - at(index - 1).mechanism.frame) / rate;
    auto edge = [span](float age) { return unit(float(1. - age / span)); };
    const float end = after.held ? 1.f : edge(after.released);
    if (before.held && after.strike != before.strike && after.repetitionGap > 0)
        return {edge(after.elapsed), end, edge(after.elapsed + after.repetitionGap)};
    return {before.held ? 0.f : edge(after.elapsed), end};
}

void MotionHistory::pin(Stamp painted, float fraction) {
    if (samples.empty() || epoch != painted.epoch) return;
    if (!pinned()) {
        // Use the same right edge as the painted plot, even if a newer
        // observation arrived before button-down.
        int end = last();
        while (end >= 0 && at(end).mechanism.frame > painted.frame) --end;
        if (end < 0 || at(end).mechanism.frame != painted.frame) return;
        through = cursor = end;
    }
    double requested = 2. * (1 - unit(fraction));
    cursor = through;
    for (int i = through - 1; i >= 0 && secondsBack(i) <= 2.; --i) {
        if (std::abs(secondsBack(i) - requested) >= std::abs(secondsBack(cursor) - requested)) break;
        cursor = i;
    }
}

void MotionHistory::step(int direction) {
    if (!pinned()) return;
    int i = std::clamp(cursor + direction, 0, through);
    if (secondsBack(i) <= 2.) cursor = i;
}

bool observeMotion(ViewState& ui, const HostStats& stats, const HostStats& previous, bool /*playing*/) {
    bool changed = false;
    const auto& now = stats.mechanism;
    const auto& old = previous.mechanism;
    bool reset = now.generation != old.generation || now.frame < old.frame;
    const bool advanced = now.frame != old.frame;
    if (reset) ui.history.clear();
    if (ui.follow && !ui.history.pinned() && stats.lastPitch >= 21 && stats.lastPitch <= 108 &&
        ui.focusKey != stats.lastPitch) {
        const int i = ui.focusKey - 21;
        const auto& before = old.courses[i];
        // A live run and a score both get one observation past the rise.
        // Check the previous pose so this frame can show contact. The rise
        // is bounded even for a miss, and a restrike cannot extend it.
        bool approaching = before.strike == now.courses[i].strike &&
                           pose(before, ui.launch[i], ui.slowAction).phase == Phase::Rising;
        if (reset || before.elapsed < 0 || (advanced && !approaching)) {
            changed = true;
            ui.focusKey = stats.lastPitch;
        }
    }
    changed |= reset || now.rail != old.rail || now.soft != old.soft || now.sostenuto != old.sostenuto;
    if (ui.forcePanel) {
        const auto* a = stats.contact(ui.focusKey);
        const auto* b = previous.contact(ui.focusKey);
        changed |= (a == nullptr) != (b == nullptr) ||
                   (a && b && (a->count != b->count || a->complete != b->complete ||
                               a->impulse != b->impulse || a->truncated != b->truncated));
    }
    for (size_t i = 0; i < now.courses.size(); ++i) {
        const auto& key = now.courses[i];
        const auto& before = old.courses[i];
        if (reset) ui.launch[i] = {};
        if (key.strike != before.strike) {
            // A rapid repeat can start as soon as the jack has returned.
            // Preserve any remaining key lift, never a released pedal.
            const auto from = pose(before, ui.launch[i], ui.slowAction);
            float down = std::min(from.key, resetKey);
            ui.launch[i] = reset || !key.strike
                               ? Travel{}
                               : Travel{down, driven(down), before.vibration, before.sympathetic,
                                        keyLift(from, before, ui.launch[i])};
            changed = true;
        }
        // While paused, a moving course can stay at the same non-zero
        // amplitude indefinitely. Its motion only advances on the audio clock.
        const float visible = i == size_t(ui.focusKey - 21) ? .03f : .12f;
        // An early release can still be returning after a 288 ms slow
        // approach and rebound, plus up to 186 ms of key travel.
        const float finish = before.returnDelay > 0 && ui.slowAction ? .48f : .43f;
        changed |= key.held != before.held || key.releaseVelocity != before.releaseVelocity ||
                   key.lift != before.lift ||
                   (advanced && ui.showResonance && (key.sympathetic > visible || before.sympathetic > visible)) ||
                   (advanced && (key.vibration > .002f || before.vibration > .002f ||
                                 (before.elapsed >= 0 && before.elapsed < finish) ||
                                 (before.released >= 0 && before.released < .2f)));
    }
    if (ui.interior) ui.history.record(now, ui.launch, stats.rate);
    if (const int key = ui.unisonKey()) {
        changed |= ui.unisonPanel && stats.measured(key) != previous.measured(key);
        // An unobserved packet is a gap. A watched, sleeping key is silent.
        if (stats.measured(key))
            changed |= ui.trail.record(key, now, stats.rate, stats.unison(key)) && ui.unisonPanel;
    }
    return changed || (ui.historyPanel && advanced && !ui.history.pinned());
}

ContactScale::ContactScale(const HammerTrace* live, const HammerTrace* held) {
    float limit = .1f;
    for (const auto* t : {live, held}) {
        if (!t || !t->count) continue;
        limit = std::max(limit, t->peak * 1.05f);
        int end = t->count;
        while (end && t->force[end - 1] == 0) --end;
        while (ms < 8 && (t->truncated || end * 1050.f > ms * t->rate)) ms *= 2;
    }
    const float unit = std::pow(10.f, std::floor(std::log10(limit)));
    for (float n : {1.f, 1.2f, 1.6f, 2.f, 2.4f, 3.2f, 4.f, 5.f, 6.f, 8.f, 10.f}) {
        newtons = unit * n;
        if (newtons >= limit) break;
    }
}

int ContactScale::sample(const HammerTrace& t, float position) const {
    if (position < 0 || position > 1 || !t.count) return -1;
    const int n = int(std::lround(position * ms * t.rate / 1000));
    return n < t.count ? n : -1; // Don't extrapolate beyond the recorded samples.
}

int ContactScale::peakSample(const HammerTrace& t) {
    for (int i = 0; i < t.count; ++i)
        if (t.force[i] == t.peak) return i;
    return -1; // The strongest contact can be later than the drawing window.
}

Box Layout::grand() const {
    float span = stacked() ? width : width * .49f;
    float base = stacked() ? (rack + bar) * .5f : rack;
    float w = span - 24;
    float h = std::min(w * .66f, base - bar - 6);
    w = std::min(w, h * 2.22f);
    return xywh((span - w) * .5f, (bar + base - h) * .5f, w, h);
}

void Layout::mapCourses(const Mechanism& mechanism, const ViewState& ui) {
    targets[Courses] = grand();
    // The bank tracks real contact even while the side action is slowed.
    // Use these same positions for hover, drawing and the next mouse event.
    for (int i = 0; i < 88; ++i) {
        const auto& m = mechanism.courses[i];
        auto current = pose(m, ui.launch[i], false);
        float shift = hammerShift(m, current.phase, mechanism.soft).position;
        const auto& wire = course(i);
        auto seat = wire.at(.09f);
        dampers[i] = {seat.x, seat.y + .5f - 6 * m.lift, seat.y + .5f, i + 21 < firstOpen && !m.undamped};
        hammers[i] = {wire.front.x + shift * 1.38f, 266 - current.hammer * 17,
                      current.phase == Phase::Impact};
    }
}

int Layout::courseAt(float x, float y) const {
    auto target = targets.find(Courses);
    if (target == targets.end() || !inside(target->second, x, y)) return -1;
    Box area = target->second;
    x = boardW * (x - area.left) / (area.right - area.left);
    y = boardH * (y - area.top) / (area.bottom - area.top);
    // A shifted head can extend into its neighbour's lane. Later heads
    // are painted on top when launch and preview shifts differ.
    if (y >= 249) {
        for (int i = 87; i >= 0; --i) {
            const auto& h = hammers[i];
            if (y >= h.y && y < h.y + hammerHeight && std::abs(x - h.x) <= hammerHalfWidth)
                return i + 21;
        }
    }
    // Test the last painted heads before the wires below them. Respect
    // the one-unit corner radius of the damper cap from movingParts.
    for (int i = 87; i >= 0; --i) {
        const auto& d = dampers[i];
        if (!d.visible) continue;
        float dx = std::max(0.f, std::abs(d.x - x) - damperHalfWidth + 1);
        float dy = std::max(0.f, std::abs(d.y - y) - damperHalfHeight + 1);
        if (dx * dx + dy * dy <= 1) return i + 21;
    }
    for (const auto& rib : overhead::struts)
        if (rib.covers({x, y})) return -1;
    // Prefer the upper copper layer at a crossing. Retain the forgiving
    // nearest-course target in the gaps and along the front rail.
    float best = 3.25f;
    int key = -1, visible = -1;
    for (int i = 0; i < 88; ++i) {
        const auto& c = course(i);
        if (y < c.hitch().y - 1.5f || y > 285) continue;
        if (c.onWire({x, y})) {
            if (c.wound) return i + 21;
            visible = i + 21;
        }
        Point pt = c.at((std::clamp(y, c.hitch().y, c.front.y) - c.front.y) / (c.bridge.y - c.front.y));
        float distance = std::abs(x - pt.x);
        if (distance < best && (y >= c.bridge.y || distance < 1.8f)) {
            key = i + 21;
            best = distance;
        }
    }
    return visible >= 0 ? visible : key;
}

void Instrument::draw(ID2D1RenderTarget& target, const Layout& layout, const ViewState& ui,
                      const Mechanism& mechanism, int rate, Box area, int hot) {
    Painter p(target);
    Box b = layout.grand();
    float w = b.right - b.left, h = b.bottom - b.top;
    const float density = std::min(1.5f * layout.scale, 2560.f / w);
    auto pixels = SizeU(UINT(std::ceil(density * w)), UINT(std::ceil(density * h)));
    // Splitting the static layers keeps highlighted tenor strings
    // UNDER the copper courses, even where their paths cross.
    auto cacheLayer = [&](ComPtr<ID2D1Bitmap>& image, void (*render)(Painter&), D2D1_SIZE_F size,
                          D2D1_SIZE_U px) {
        if (image && px.width == image->GetPixelSize().width && px.height == image->GetPixelSize().height)
            return;
        ComPtr<ID2D1BitmapRenderTarget> layer;
        check(target.CreateCompatibleRenderTarget(size, px, &layer));
        layer->BeginDraw();
        layer->Clear(ColorF(0, 0.f));
        Painter cache(*layer.Get());
        render(cache);
        check(layer->EndDraw());
        check(layer->GetBitmap(image.ReleaseAndGetAddressOf()));
    };
    float seconds = rate > 0 ? float(std::fmod(double(mechanism.frame) / rate, 3600.)) : 0;
    if (ui.boardVisible()) {
        cacheLayer(plate, soundboard, SizeF(boardW, boardH), pixels);
        cacheLayer(bass, bassStrings, SizeF(boardW, boardH), pixels);
        cacheLayer(frame, frontCasting, SizeF(boardW, boardH), pixels);
        cacheLayer(parts, movingParts, SizeF(60, 17), SizeU(240, 68));
        target.DrawBitmap(plate.Get(), b);
        Transform map(target,
                      Matrix3x2F::Scale(w / boardW, h / boardH) * Matrix3x2F::Translation(b.left, b.top));
        bank(p, mechanism, ui, seconds, hot, false);
        target.DrawBitmap(bass.Get(), xywh(0, 0, boardW, boardH));
        bank(p, mechanism, ui, seconds, hot, true);
        target.DrawBitmap(frame.Get(), xywh(0, 0, boardW, boardH));
        actionRail(p, parts.Get(), layout, mechanism, ui, hot);
    }
    Transform side(target, Matrix3x2F::Scale((area.right - area.left) / 550, (area.bottom - area.top) / 218) *
                               Matrix3x2F::Translation(area.left, area.top));
    const auto& launch = ui.history.pinned() ? ui.history.at(ui.history.selected()).launch : ui.launch;
    section(p, mechanism, ui.focusKey, launch[ui.focusKey - 21], ui.slowAction, ui.showResonance, seconds);
}

void Instrument::pedal(ID2D1RenderTarget& target, float x, float y, float amount) {
    Painter p(target);
    Transform move(target, Matrix3x2F::Translation(x, y));
    p.oval(0, 14.5f, 8.5f, 3.5f, 0, .55f);
    p.box(-5, -14, 10, 11, 0x372d20, 1);
    Transform press(target, Matrix3x2F::Scale(1, 1 + .35f * amount, {0, -13}));
    Path foot(*p.factory.Get(), {-3, -12});
    foot.line(3, -12);
    foot.curve(3, -3, 8, -4, 7, 4);
    foot.curve(7, 11, -7, 11, -7, 4);
    foot.curve(-8, -4, -3, -3, -3, -12);
    foot.finish();
    p.stroke(foot, 0x331908, 2);
    p.fill(foot, {-7, 2}, {7, 3}, {0x846133, 0xffe6a7, 0xe4b869, 0xb37d39, 0xffde90});
    p.line(-4, 5, 4, 5, 0xfff0b6, 1);
}

} // namespace piano::desktop
