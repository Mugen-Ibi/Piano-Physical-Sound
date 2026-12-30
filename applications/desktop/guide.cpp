#include "view.h"
#include "windows/host.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iterator>

namespace piano::desktop {
namespace {
constexpr GuideCue moonlight[] = {
    {0, Panel::Board, 0, true, L"低音が下る一方で右手は駆け上がります。和音の二打目に注目。"},
    {876, Panel::History, 51, false, L"第 2 主題　左手が刻む D♯3。打ち直す前の鍵とハンマーの戻りを見ます。"},
    {1158, Panel::Board, 0, true, L"短い音の先までつながる歌。旋律と伴奏で離鍵の長さを比べます。"},
    {2115, Panel::Board, 0, false, L"和音の反復　何度も打ち直す和音の中で動く音を追います。"},
    {2865, Panel::Board, 44, true, L"反復　低音の G♯2 から、もう一度上昇します。"},
    {2910, Panel::History, 68, false, L"反復　右手の G♯4。次の打鍵までの空白を履歴で見ます。"},
    {3087, Panel::Board, 0, true, L"反復　上昇の先、二度目の和音の重みが変わります。"},
    {3690, Panel::Force, 51, false, L"第 2 主題の反復　左手の D♯3。金はこの区間で捉えた最初の一打です。"},
    {3960, Panel::Board, 0, true, L"低音の近くに耳を寄せて、反復前との違いを聴きます。"},
    {4950, Panel::Board, 0, false, L"和音の反動　短い離鍵から強奏へ。鍵盤の上で左右の手を追います。"},
    {5265, Panel::Board, 0, true, L"反復　結尾主題の後、今度は曲頭へ戻らず展開部へ進みます。"},
    {6090, Panel::Board, 61, true, L"左手へ移った旋律　C♯4 のハンマーが戻る間も弦は響きます。"},
    {6258, Panel::Board, 55, true, L"左手の G3　打ち直す瞬間の、弦の残り方に注目。"},
    {6306, Panel::Board, 0, true, L"右手と左手がすれ違います。低音の響きと次の打鍵を聴きます。"},
    {6870, Panel::History, 32, false, L"再現部を待つ G♯1。音が消えていく間のダンパーの動きを追います。"},
    {7164, Panel::Board, 0, true, L"トレモロから静止へ。ペダルが上がり、冒頭の上昇に戻ります。"},
    {7425, Panel::Board, 0, false, L"再現部　最初の上昇が戻ります。低音と和音の位置を確かめます。"},
    {7704, Panel::Board, 0, true, L"再現部　低音から両手が近づき、右手が高い G♯5 を繰り返します。"},
    {10104, Panel::Board, 0, false, L"コーダ　減七和音を上って折り返し、低音の歌へ移ります。"},
    {10416, Panel::Board, 0, true, L"低音から再び歌が始まります。オクターヴへ広がる響きに注目。"},
    {11349, Panel::History, 81, false, L"カデンツァ　トリルの A5。ハンマーがどこまで戻るかを履歴で見ます。"},
    {11475, Panel::Board, 0, true, L"トリルから下降へ。次の低音の前に生まれる間を聴きます。"},
    {11553, Panel::Board, 31, true, L"Adagio　低音 G1。和音のあと、指が離れてからの響きを追います。"},
    {11658, Panel::Board, 32, true, L"Adagio　低音 G♯1。沈黙から次の打鍵までの時間を聴きます。"},
    {11781, Panel::Board, 0, false, L"Tempo I　冒頭の動きが一気に戻ります。左右の手の動きを見ます。"},
    {12186, Panel::Board, 37, true, L"終わりの二和音　低い C♯2 に注目。"},
    {12201, Panel::History, 37, true, L"最後の C♯2　二打の押鍵と、鍵を離した後に残る振動を見ます。"},
    {12339, Panel::Board, 37, true, L"余韻　演奏が終わったあとの弦とダンパーを見ます。"},
};

constexpr GuideCue insidePiano[] = {
    {0, Panel::Board, 48, true, L"右ペダル　同じ C4 を弾いても、隣り合う弦や 1 オクターヴ下の C3 に伝わる振動が変わります。"},
    {120, Panel::Board, 48, true, L"全踏み　弾いていない C3 にも振動が伝わります。"},
    {156, Panel::Unison, 60, false, L"C4 の基音　色の針が開くと、3 本の弦の振動が弱め合います。"},
    {240, Panel::Force, 60, false, L"左ペダル　金は最初に捉えた一打。ハンマーがずれた後の打弦力と比べます。"},
    {360, Panel::Board, 48, true, L"中央ペダル　指を離したとき、低音と高音でダンパーの戻り方を比べます。"},
    {480, Panel::Board, 24, true, L"低音 C1　太い弦を 1 本だけ打ちます。"},
    {522, Panel::Board, 36, true, L"C2　弦が 2 本に増えます。"},
    {558, Panel::Board, 96, true, L"高音 C7　弦は 3 本。ダンパーがなく、指が離れても振動が続きます。"},
    {600, Panel::Board, 72, true, L"和音をひらく　右ペダルを戻すとき、低音と高音の消え方を比べます。"},
    {720, Panel::Board, 96, false, L"余韻　ダンパーのない高音に残る振動を見ます。"},
};
constexpr GuideCue touch[] = {
    {0, Panel::Board, 0, true, L"同じ和音を 4 回。どの音が前に出るか、ハンマーの動きと聴き比べます。"},
    {114, Panel::Force, 60, false, L"中央のド　金は最初に捉えた一打。緑の波形の高さと幅に注目。"},
    {264, Panel::Board, 72, true, L"余韻　音域ごとの振動とダンパーの戻りに注目。"},
};
constexpr GuideCue releaseStudy[] = {
    {0, Panel::Force, 60, false, L"離し方を変えても、打弦力の波形はほぼ重なります。"},
    {120, Panel::History, 60, false, L"紫の目盛りは離鍵から全閉まで。標準、離鍵値 32、1、標準の順です。"},
    {240, Panel::History, 60, false, L"4 回ずつ同じ連打。後半はダンパーが閉じる前に次の打鍵が来ます。"},
    {360, Panel::History, 60, true, L"離鍵値は両方 1。ハーフペダルと全踏みでダンパーの止まる高さを比べます。"},
    {480, Panel::History, 67, true, L"和音の一番上のソ。2 回目と 4 回目はこの鍵だけゆっくり戻ります。"},
    {600, Panel::Board, 67, true, L"N を押しながら手弾きの鍵を離すと、離鍵値 1 を試せます。"},
};

// During longer shots the musical subject can change without a camera cut.
// Start just ahead of the printed bar so the caption is already there when
// jumping to a section, including the tiny MIDI round-trip offset.
struct ListeningPoint {
    double start;
    const wchar_t* text;
};
constexpr ListeningPoint moonlightDetails[] = {
    {11.1, L"低い G♯1 と高い C6。両手が近づき、G♯5 が繰り返されます。"}, // 9
    {20.7, L"属調へ　右手の上昇が戻ります。第 2 主題の直前に残る音を聴きます。"}, // 15
    {47.9, L"強奏と応答　低音の和音を受け、弱い音で返す右手に注目。"}, // 33
    {63.0, L"和音の反復　同じ鍵の打ち直しと、低音が動く瞬間を見ます。"}, // 43
    {83.2, L"結尾主題　高い G♯5 の下で動く左手。冒頭の上昇へ戻ります。"}, // 57
    {105.9, L"反復　高い G♯5 の連打を支える低音に耳を澄ませます。"}, // 9
    {114.7, L"反復　属調へ向かう上昇。左手が刻む拍を追います。"}, // 15
    {141.7, L"反復　強い和音から小さな応答へ。最初の提示部と比べます。"}, // 33
    {156.6, L"反復　同じ和音を打ち直すときの、鍵盤の戻りに注目。"}, // 43
    {187.4, L"展開部　冒頭の上昇が長三和音に変わります。"}, // 66
    {196.1, L"嬰ヘ短調へ　低い F♯1 から、左手に歌が移るまでを聴きます。"}, // 72
    {221.3, L"属音の上で　左手の G♯1 と G♯2 が交互に鳴ります。"}, // 88
    {267.5, L"第 2 主題の帰還　左手が先に動き、右手の歌を迎えます。"}, // 117
    {286.0, L"ニ長調　F♯2 から立ち上がる和音と、その後の静かな応答を聴きます。"}, // 129
    {300.1, L"和音の反復　C♯2 の上で、同じ鍵を何度も打ち直します。"}, // 138
    {308.4, L"和音を離すとき、上の音と内声で指が離れる順序を見ます。"}, // 144
    {319.7, L"結尾主題　高い C♯5 を支える左手の動きを追います。"}, // 152
    {331.6, L"コーダ　低い A1 が、次の大きな上昇を導きます。"}, // 160
    {362.5, L"分散和音　両手が遠く離れたところから、半音階へ進みます。"}, // 178
    {371.6, L"低音が上声を押し上げます。トリルに入る直前の間に注目。"}, // 184
    {402.0, L"最後の上昇　両手が鍵盤を駆け上がり、二つの和音へ向かいます。"}, // 197
};
} // namespace

const wchar_t* Tour::caption(double position) const {
    const auto* shot = current();
    if (!shot) return nullptr;
    if (cues.data() == moonlight) {
        const auto* next = std::upper_bound(std::begin(moonlightDetails), std::end(moonlightDetails), position,
                                            [](double t, const ListeningPoint& p) { return t < p.start; });
        if (next != std::begin(moonlightDetails)) {
            const auto& point = *std::prev(next);
            if (point.start > shot->seconds()) return point.text;
        }
    }
    return shot->caption;
}

bool isInsideGuide(std::span<const GuideCue> cues) noexcept {
    return cues.data() == insidePiano && cues.size() == std::size(insidePiano);
}

std::span<const GuideCue> guideFor(const Score& score) {
    // Recognise the bundled performances after renaming, opening their MIDI
    // exports or editing velocities. A different arrangement or tempo must
    // never select a tour just because its title happens to match.
    auto n = score.events.size();
    if (n != 32897 && n != 261 && n != 44 && n != 64) return {};
    std::uint64_t h = 14695981039346656037ULL;
    for (const auto& e : score.events) {
        // Tie to the later millisecond even after roundoff in the tempo map.
        auto ms = std::uint64_t(std::llround(1000 * e.seconds + 1.e-6));
        auto token = (ms << 18) | (std::uint64_t(e.type) << 16) | (std::uint64_t(e.a) << 8) |
                     (e.type == 2 || (n == 64 && e.type == 0) ? e.b : 0);
        h = (h ^ token) * 1099511628211ULL;
    }
    // Each pair recognises the .piano score and its MIDI export, respectively.
    if (n == 32897 &&
        ((h == 0xb9c19bc56b91cc44ULL || h == 0x92ccf61249c5cc44ULL) ||  // held G#3 ties
         (h == 0x3082af42eb330a44ULL || h == 0xb1b9e96274df0a44ULL)))   // earlier concert reading
        return moonlight;
    if (n == 261 && (h == 0xd5edd3855a62bfa3ULL || h == 0xa97199a82baabfa3ULL)) return insidePiano;
    if (n == 44 && h == 0xa8a39366a314f315ULL) return touch;
    if (n == 64 && h == 0x1234955cc4d2524bULL) return releaseStudy;
    return {};
}

bool followGuide(Layout& layout, ViewState& ui, double position) {
    auto& tour = ui.tour;
    if (!ui.interior || !tour.enabled || tour.cues.empty()) return false;
    const auto it = std::upper_bound(tour.cues.begin(), tour.cues.end(), position,
                                     [](double t, const GuideCue& cue) { return t < cue.seconds(); });
    const int index = std::max(0, int(it - tour.cues.begin()) - 1);
    if (index == tour.index) return false;
    const int previousKey = ui.unisonKey();
    tour.index = index;
    tour.first.trace.midi = 0;
    const auto& cue = tour.cues[index];
    ui.forcePanel = cue.view == Panel::Force;
    ui.historyPanel = cue.view == Panel::History;
    ui.unisonPanel = cue.view == Panel::Unison;
    if (ui.unisonPanel) ui.partial = 0;
    ui.slowAction = cue.slow;
    ui.follow = cue.key == 0;
    if (!ui.follow) ui.focusKey = cue.key;
    // A cut can happen during a pedal or keyboard drag. Only the changing
    // portion of the hit map becomes stale.
    layout.releasePanel(ui, ui.unisonPanel && previousKey == ui.focusKey);
    return true;
}

bool collectBlow(ViewState& ui, const HostStats& stats, double position) {
    auto& tour = ui.tour;
    if (stats.pendingTransport || !tour.enabled || !ui.forcePanel || !tour.current() || tour.first.trace.midi)
        return false;
    const auto* t = stats.contact(ui.focusKey);
    // Rebuilding a held key makes a fresh, inspectable trace at the seek
    // position. Only an actual new attack can become the guide reference.
    if (!t || !t->complete || !t->count || stats.contacts.restored(ui.focusKey)) return false;
    // The focus key can already have a complete blow from an earlier passage.
    const auto& key = stats.mechanism.courses[ui.focusKey - 21];
    if (key.elapsed < 0 || key.elapsed > position - std::max(tour.start, tour.current()->seconds()) + .002)
        return false;
    tour.first = {*t, key.speed, key.attackSoft};
    return true;
}
} // namespace piano::desktop
