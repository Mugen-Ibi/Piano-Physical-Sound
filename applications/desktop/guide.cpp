#include "view.h"
#include "windows/host.h"
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace piano::desktop {
namespace {
constexpr GuideCue moonlight[] = {
    {0, Panel::Board, 0, true, L"低音が下る一方で右手は駆け上がります。和音の二打目に注目。"},
    {876, Panel::History, 51, false, L"第 2 主題　左手が刻む D♯3。打ち直す前の鍵とハンマーの戻りを見ます。"},
    {1158, Panel::Board, 0, true, L"短い音の先までつながる歌。旋律と伴奏で離鍵の長さを比べます。"},
    {2115, Panel::Board, 0, false, L"強奏と応答　和音が繰り返される中で動く音を追います。"},
    {2865, Panel::Board, 44, true, L"反復　低音の G♯2 から、もう一度上昇します。"},
    {2910, Panel::History, 68, false, L"反復　右手の G♯4。次の打鍵までの空白を履歴で見ます。"},
    {3087, Panel::Board, 0, true, L"反復　上昇の先、二度目の和音の重みが変わります。"},
    {3690, Panel::Force, 51, false, L"第 2 主題の反復　左手の D♯3。金はこの区間で捉えた最初の一打です。"},
    {3960, Panel::Board, 0, true, L"低音の近くに耳を寄せて、反復前との違いを聴きます。"},
    {4950, Panel::Board, 0, false, L"和音の反動　短い離鍵から強奏へ。鍵盤の上で左右の手を追います。"},
    {5265, Panel::Board, 0, true, L"展開部へ　同じ上昇の形が長三和音に変わります。"},
    {6090, Panel::Board, 61, true, L"左手へ移った旋律　C♯4 のハンマーが戻る間も弦は響きます。"},
    {6258, Panel::Board, 55, true, L"左手の G3　打ち直す瞬間の、弦の残り方に注目。"},
    {6306, Panel::Board, 0, true, L"右手と左手がすれ違います。低音の響きと次の打鍵を聴きます。"},
    {6870, Panel::History, 32, false, L"再現部を待つ G♯1。音が消えていく間のダンパーの動きを追います。"},
    {7164, Panel::Board, 0, true, L"トレモロから静止へ。ペダルが上がるところを聴きます。"},
    {7425, Panel::Board, 0, false, L"再現部　最初の上昇が戻ります。低音と和音の位置を確かめます。"},
    {7704, Panel::Board, 0, true, L"再現部　旋律の戻りを、ひとつずつの打鍵から聴きます。"},
    {10104, Panel::Board, 0, false, L"コーダ　減七和音を上り、折り返す両手を見ます。"},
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
    {120, Panel::Board, 48, true, L"全踏み　鳴らしていない C3 にも振動が伝わります。ダンパーと弦に注目。"},
    {240, Panel::Force, 60, false, L"左ペダル　金は最初に捉えた一打。ハンマーがずれた後の打弦力と比べます。"},
    {360, Panel::Board, 48, true, L"中央ペダル　先に弾いた低音だけダンパーが残ります。後から弾く高音と比べます。"},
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
} // namespace

std::span<const GuideCue> guideFor(const Score& score) {
    // Recognise the bundled performances after renaming, opening their MIDI
    // exports or editing velocities. A different arrangement or tempo must
    // never select a tour just because its title happens to match.
    auto n = score.events.size();
    if (n != 32897 && n != 261 && n != 44) return {};
    std::uint64_t h = 14695981039346656037ULL;
    for (const auto& e : score.events) {
        // Tie to the later millisecond even after roundoff in the tempo map.
        auto ms = std::uint64_t(std::llround(1000 * e.seconds + 1.e-6));
        auto token = (ms << 18) | (std::uint64_t(e.type) << 16) | (std::uint64_t(e.a) << 8) |
                     (e.type == 2 ? e.b : 0);
        h = (h ^ token) * 1099511628211ULL;
    }
    if (n == 32897 && (h == 0x3082af42eb330a44ULL || h == 0xb1b9e96274df0a44ULL)) return moonlight;
    if (n == 261 && (h == 0xd5edd3855a62bfa3ULL || h == 0xa97199a82baabfa3ULL)) return insidePiano;
    if (n == 44 && h == 0xa8a39366a314f315ULL) return touch;
    return {};
}

bool followGuide(Layout& layout, ViewState& ui, double position) {
    auto& tour = ui.tour;
    if (!ui.interior || !tour.enabled || tour.cues.empty()) return false;
    const auto it = std::upper_bound(tour.cues.begin(), tour.cues.end(), position,
                                     [](double t, const GuideCue& cue) { return t < cue.seconds(); });
    const int index = std::max(0, int(it - tour.cues.begin()) - 1);
    if (index == tour.index) return false;
    tour.index = index;
    tour.first.trace.midi = 0;
    const auto& cue = tour.cues[index];
    ui.forcePanel = cue.view == Panel::Force;
    ui.historyPanel = cue.view == Panel::History;
    ui.slowAction = cue.slow;
    ui.follow = cue.key == 0;
    if (!ui.follow) ui.focusKey = cue.key;
    if (ui.history.pinned()) ui.history.clear();
    // A cut can happen during a pedal or keyboard drag. Only the changing
    // portion of the hit map becomes stale.
    layout.painted.trace.midi = 0;
    for (auto id : {Courses, KeepBlow, MotionPlot, HoldMotion}) layout.targets.erase(id);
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
