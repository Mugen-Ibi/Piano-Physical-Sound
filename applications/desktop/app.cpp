#include "view.h"
#include "instrument.h"
#include "windows/host.h"
#include "renderer/render.h"
#include <windows.h>
#include <windowsx.h>
#include <commdlg.h>
#include <shellapi.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <future>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

// Window appears in the type of the async export task. A named scope
// keeps its MSVC runtime type name independent of the checkout directory.
namespace piano::desktop::app {
using namespace piano;
using namespace piano::desktop;
using std::wstring;
namespace fs = std::filesystem;
constexpr wchar_t title[] = L"Atelier   |   Piano Physical Sound";

struct Window {
    bool diagnostic{};
    HWND wnd{};
    PianoView view;
    Layout layout;
    ViewState ui;
    std::array<bool, 128> pc{};
    int mouseNote = -1;
    bool preferFast = true, preserveMidi{}, midiRelease{}, wasPlaying{};
    int sentDamper{}, sentSoft{}, sentSostenuto{};
    int watchedPitch{};
    double offset{};
    std::wstring deviceId;
    int midiIndex = -1;
    ULONGLONG lastPaint{}, previewUntil{};
    std::future<std::shared_ptr<const Score>> job;
    ScoreEditor editor;
    float dragOrigin{};
    Host host;
    HostStats stats{};

    void draw() {
        const bool running = host.running();
        const bool playing = host.playing();
        view.draw(wnd, layout, ui,
                  {editor, stats, running, playing, job.valid(), playing ? host.position() : offset,
                   running ? std::string{} : host.error(), host.preparing(), host.paused()});
    }

    void alert(const std::exception& e) const {
        if (!diagnostic) MessageBoxW(wnd, wide(e.what()).c_str(), title, MB_OK | MB_ICONERROR);
    }
    void say(const wstring& status) {
        ui.notice = status;
        ui.noticeUntil = GetTickCount64() + 4500;
    }
    void stopPreview() {
        if (ui.previewKey >= 0 && !pc[ui.previewKey] && mouseNote != ui.previewKey) host.note(ui.previewKey, 0);
        ui.previewKey = -1;
    }
    void pauseForEdit() {
        stopPreview();
        host.cancelPickup();
        if (host.playing() || host.paused()) host.halt();
        wasPlaying = false;
    }
    void focusNote(int index) {
        if (editor.notes().empty()) return;
        ui.noteIndex = std::clamp(index, 0, int(editor.notes().size()) - 1);
        offset = editor.notes()[ui.noteIndex].start;
        layout.reveal(ui.noteIndex, int(editor.notes().size()));
    }
    void selectNote(int index) {
        if (editor.notes().empty()) return;
        pauseForEdit();
        focusNote(index);
    }
    void audition() {
        if (!ui.canEdit(editor) || !host.running()) return;
        selectNote(ui.noteIndex);
        ui.previewKey = editor.notes()[ui.noteIndex].key;
        host.note(ui.previewKey, editor.notes()[ui.noteIndex].velocity);
        previewUntil = GetTickCount64() + 500;
    }
    void editVelocity(int value) {
        if (!ui.canEdit(editor)) return;
        value = std::clamp(value, 1, 127);
        if (editor.notes()[ui.noteIndex].velocity == value) return;
        selectNote(ui.noteIndex);
        editor.editVelocity(ui.noteIndex, value);
        ui.noticeUntil = 0;
    }
    void finishNumber() {
        if (!ui.numberEntry) return;
        ui.numberEntry = false;
        if (ui.digits.empty()) return;
        int value = std::stoi(ui.digits);
        if (value >= 1 && value <= 127)
            editVelocity(value);
        else
            say(L"ベロシティは 1〜127 の範囲で入力してください。値は変更されませんでした。");
    }
    void resetSelection() {
        layout.resetSelection(ui);
        InvalidateRect(wnd, nullptr, FALSE);
    }
    bool mayDiscard() {
        host.cancelPickup();
        // Saving can finish while a later edit is being made, but the attack
        // indices must still refer to the very same document when it does.
        if (job.valid()) {
            say(L"保存が終わってから楽曲を切り替えてください。");
            return false;
        }
        endDrag();
        finishNumber();
        if (!editor.dirty()) return true;
        return MessageBoxW(wnd, L"未保存のベロシティ変更を破棄しますか？", title,
                           MB_YESNO | MB_DEFBUTTON2 | MB_ICONWARNING) == IDYES;
    }
    void clearUnison() {
        ui.trail.clear();
        stats.unisons = {};
    }
    void clearPickupMotion() {
        ui.history.clear();
        clearUnison();
        ui.launch = {};
        layout.painted.trace.midi = 0;
        for (auto id : {KeepBlow, MotionPlot, HoldMotion}) layout.targets.erase(id);
        stats.contacts.clear();
        stats.mechanism = {};
    }
    void update() {
        if (ui.previewKey >= 0 && GetTickCount64() >= previewUntil) stopPreview();
        Pickup pickup;
        try {
            pickup = host.pollPickup();
        } catch (...) {
            host.cancelPickup();
            InvalidateRect(wnd, nullptr, FALSE);
            throw; // dispatch reports the error once, including during a save.
        }
        if (pickup == Pickup::Started) {
            ui.history.clear();
            clearUnison();
            wasPlaying = true;
        } else if (pickup == Pickup::Interrupted) {
            wasPlaying = false;
            if (host.running() && !job.valid() && !stats.drops && !stats.nonFinite &&
                ui.noticeUntil <= GetTickCount64())
                say(L"手弾きを優先し、余韻付き再生を中止しました。");
        }
        if (job.valid() && job.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            if (auto saved = job.get()) editor.markSaved(*saved);
            say(L"保存しました    " + ui.destination.wstring());
        }
        auto previous = stats;
        stats = host.stats();
        if (stats.pendingTransport && (pickup == Pickup::Preparing || pickup == Pickup::Started))
            clearPickupMotion();
        // The audio thread clears all sources on overflow or an invalid sample.
        // Discard cached mouse latches and held shortcuts in the same recovery.
        if (previous.drops != stats.drops || previous.nonFinite != stats.nonFinite) {
            endDrag();
            releaseLocal();
        }
        bool changed = pickup != Pickup::Idle || previous.keys != stats.keys ||
                       previous.sustain != stats.sustain || previous.sostenuto != stats.sostenuto ||
                       previous.soft != stats.soft ||
                       previous.lastPitch != stats.lastPitch || previous.lastVelocity != stats.lastVelocity;
        for (int i = 21; i <= 108; ++i) {
            ui.glow[i] = stats.keys[i] ? 1.f : ui.glow[i] * .86f;
            if (!editor.score() && !stats.keys[i] && ui.glow[i] > .01f) changed = true;
        }
        const bool live = host.playing(), paused = host.paused();
        if (paused)
            offset = host.position(); // Actual audio boundary, once acknowledged.
        // The audio thread can reject an entrance between pollPickup and
        // playing(). This is not a natural end. Keep the chosen section.
        else if (!live && wasPlaying && !host.pickupInterrupted()) {
            offset = 0;
            ui.tour.restart();
        }
        const double position = live ? host.position() : offset;
        const bool cut = followGuide(layout, ui, position);
        changed |= cut;
        if (ui.interior && pickup != Pickup::Preparing && !stats.pendingTransport)
            changed |= observeMotion(ui, stats, previous, live || paused);
        // Request the newly chosen course before any faster attack can
        // replace it as the latest pitch in the next audio packet.
        if (ui.forcePanel || ui.unisonPanel || cut) watchDetails(true);
        if (live) changed |= collectBlow(ui, stats, position);
        if (live || (wasPlaying && !paused) || changed ||
            std::max({stats.left, stats.right, previous.left, previous.right}) > .003f ||
            GetTickCount64() - lastPaint > 400) {
            lastPaint = GetTickCount64();
            InvalidateRect(wnd, nullptr, FALSE);
        }
        wasPlaying = live || paused;
    }

    void watchDetails(bool fromAudio = false) {
        const int selected = ui.unisonKey();
        // A followed attack can arrive with its own measurement. Retain it.
        // A manual move away and back must not revive the old reading.
        if (selected != watchedPitch && !(fromAudio && stats.measured(selected))) clearUnison();
        watchedPitch = selected;
        host.watchContact(ui.forcePanel ? ui.focusKey : 0);
        host.watchUnison(selected);
    }
    void restartGuide() {
        ui.tour.restart(offset);
        if (followGuide(layout, ui, offset)) watchDetails();
    }
    void playAtOffset(bool withTail) {
        clearUnison();
        if (withTail && offset > 0.) {
            // startPickup halts the previous take. Keep the chosen cursor
            // through that halt and never add preparation to the F8 history.
            try {
                host.startPickup(editor.snapshot(), offset, ui.settings);
            } catch (...) {
                host.cancelPickup();
                InvalidateRect(wnd, nullptr, FALSE);
                throw;
            }
            wasPlaying = false;
            clearPickupMotion();
        } else {
            host.playSnapshot(editor.snapshot(), offset);
            wasPlaying = true;
        }
    }
    void playPause(bool withTail = false) {
        if (!editor.score()) return;
        if (host.preparing()) {
            host.cancelPickup();
            return;
        }
        stopPreview();
        releasePedals();
        if (host.playing()) {
            host.pause();
            offset = host.position();
        } else if (host.paused()) {
            host.resume();
        } else {
            if (wasPlaying && !host.pickupInterrupted()) offset = 0; // Finished since the last paint.
            restartGuide();
            playAtOffset(withTail);
            return;
        }
        // A short tail can finish before the next UI timer tick.
        wasPlaying = true;
    }
    void seek(bool withTail = false) {
        ui.history.clear();
        clearUnison();
        restartGuide();
        if (withTail || host.playing()) {
            if (withTail) stopPreview();
            playAtOffset(withTail);
        } else {
            host.cancelPickup();
            if (host.paused()) host.halt();
            wasPlaying = false;
        }
    }
    void movePicker(int dx, int dy, int pages) {
        const auto before = ui.picker.page(layout);
        const int total = int(editor.sections().size());
        if (pages)
            ui.picker.pageBy(layout, total, pages);
        else
            ui.picker.move(layout, total, dx, dy);
        if (before != ui.picker.page(layout)) {
            for (auto id : {SectionItem, PriorPage, NextPage}) layout.targets.erase(id);
        }
    }
    void showSections(bool show) {
        if (ui.dragging != None || ui.editing || editor.sections().empty()) return;
        if (show)
            ui.picker.open(editor.sectionAt(host.playing() ? host.position() : offset),
                           int(editor.sections().size()));
        else
            ui.picker.close();
        layout.targets.clear();
        ui.noticeUntil = 0;
    }
    void jumpTo(int section, bool withTail = false) {
        if (ui.dragging != None || ui.editing || section < 0 || section >= int(editor.sections().size())) return;
        if (ui.picker.visible()) showSections(false);
        releasePedals();
        offset = std::min(editor.score()->duration + 4., editor.sections()[section].seconds);
        seek(withTail);
    }
    int touch(float position = .5f) const {
        return touchVelocity(ui.velocity, position, (GetKeyState(VK_SHIFT) & 0x8000) != 0);
    }
    void pianoKey(int key, bool down) {
        for (int i = 0; i < int(std::size(bindings)); ++i)
            if (key == bindings[i]) {
                int n = (ui.octave + 1) * 12 + i;
                if (pc[n] == down) return;
                pc[n] = down;
                if (mouseNote != n) host.note(n, down ? touch() : 0, ui.slowRelease ? 1 : 0);
            }
    }
    void sendPedals() {
        auto change = [&](int cc, int& previous, int amount) {
            if (previous == amount) return;
            host.cc(cc, amount);
            previous = amount;
        };
        change(64, sentDamper, ui.pedals.damper());
        change(66, sentSostenuto, ui.pedals.sostenuto());
        change(67, sentSoft, ui.pedals.soft());
    }
    void releasePedals() {
        if (ui.dragging == SustainDepth || ui.dragging == SoftDepth) endDrag();
        ui.pedals = {};
        sendPedals();
    }
    void releaseKeys() {
        stopPreview();
        if (mouseNote >= 0) host.note(mouseNote, 0);
        mouseNote = -1;
        for (int n = 21; n <= 108; ++n)
            if (pc[n]) {
                host.note(n, 0);
                pc[n] = false;
            }
    }
    void releaseLocal() {
        ui.slowRelease = false;
        releaseKeys();
        releasePedals();
    }
    void shift(int delta) {
        releaseKeys();
        ui.octave = std::clamp(ui.octave + delta, 1, 6);
    }
    void panic() {
        endDrag();
        releaseLocal();
        if (ui.picker.visible()) showSections(false);
        ui.tour.stop();
        watchDetails(); // Esc also cancels a hidden lead-in to the next guided view.
        wasPlaying = false;
        ui.history.clear();
        clearUnison();
        offset = 0;
        host.panic();
    }
    void connectMidi(int index, const wstring& selected) {
        midiIndex = -1;
        ui.midiName = L"未接続";
        host.midiInput(index);
        midiIndex = index;
        ui.midiName = selected;
    }
    void start() {
        releaseLocal();
        offset = 0;
        wasPlaying = false;
        host.start(deviceId, preferFast, diagnostic);
        host.observe(ui.interior);
        ui.tour.restart();
        followGuide(layout, ui, offset);
        watchDetails();
        ui.launch = {};
        ui.history.clear();
        ui.trail.clear();
        stats = host.stats();
        host.params(ui.settings);
        if (midiIndex >= 0) {
            auto names = Host::midiInputs();
            auto it = std::find(names.begin(), names.end(), ui.midiName);
            if (it != names.end())
                connectMidi(int(it - names.begin()), *it);
            else
                connectMidi(-1, L"未接続");
        }
    }
    void load(const fs::path& path, bool autoplay = false) {
        host.cancelPickup();
        ScoreEditor next(loadScore(path));
        if (!mayDiscard()) return;
        releaseLocal();
        if (editor.score()) panic();
        editor = std::move(next);
        resetSelection();
        ui.tour.cues = guideFor(*editor.score());
        if (ui.interior) {
            // A first file may open after live play, without an old score
            // to stop. Expire observations without cutting held MIDI notes.
            host.observe(false);
            host.observe(true);
            watchDetails();
            stats = host.stats();
            ui.launch = {};
            ui.history.clear();
        }
        ui.source = path;
        if (!host.running()) start();
        if (autoplay) playPause();
    }
    void chooseFile(Control action) {
        bool open = action == Open;
        if (job.valid() || (!open && !editor.score())) return;
        if (open) host.cancelPickup(); // A modal file dialog can dispatch WM_TIMER.
        bool piano = action == SaveScore && canSavePiano(*editor.score());
        bool midi = action == Midi || (action == SaveScore && !piano);
        std::vector<wchar_t> name(32768);
        if (!open) {
            auto suggestion = ui.source.stem().wstring() + (piano  ? L"-edit.piano"
                                                            : midi ? L"-export.mid"
                                                                   : L".wav");
            if (suggestion.size() < name.size()) std::copy(suggestion.begin(), suggestion.end(), name.begin());
        }
        OPENFILENAMEW dialog{};
        dialog.lStructSize = sizeof(dialog);
        dialog.hwndOwner = wnd;
        dialog.lpstrFilter = open    ? L"演奏データ (*.piano;*.mid;*.midi)\0*.piano;*.mid;*.midi\0"
                             : piano ? L"楽譜 (*.piano)\0*.piano\0"
                             : midi  ? L"MIDI (*.mid)\0*.mid\0"
                                     : L"WAVE (*.wav)\0*.wav\0";
        dialog.lpstrFile = name.data();
        dialog.nMaxFile = DWORD(name.size());
        dialog.lpstrDefExt = open || piano ? L"piano" : midi ? L"mid" : L"wav";
        dialog.Flags = OFN_EXPLORER | OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | OFN_HIDEREADONLY |
                       (open ? OFN_FILEMUSTEXIST : 0);
        dialog.lpstrTitle = open ? L"楽曲を開く" : L"別名で保存  （既存ファイルの上書き不可）";
        if (open) {
            if (GetOpenFileNameW(&dialog)) load(name.data());
        } else if (GetSaveFileNameW(&dialog)) {
            ui.destination = name.data();
            if (fs::exists(ui.destination))
                throw std::runtime_error("同名ファイルがあります。別名で保存してください。");
            job = std::async(std::launch::async,
                             [s = editor.snapshot(), p = ui.settings, file = ui.destination, midi, piano] {
                                 if (piano)
                                     savePiano(*s, file);
                                 else if (midi)
                                     saveMidi(*s, file);
                                 else
                                     renderWav(*s, file, p);
                                 // WAV and MIDI exported from .piano do not commit edits.
                                 return piano || (midi && !canSavePiano(*s)) ? s : nullptr;
                             });
        }
    }
    int menu(Control id, const std::vector<wstring>& items, int selected, int second = -1, int third = -1) {
        HMENU popup = CreatePopupMenu();
        if (!popup) throw std::runtime_error("メニューを開けません");
        for (int i = 0; i < int(items.size()); ++i) {
            if (items[i].empty())
                AppendMenuW(popup, MF_SEPARATOR, 0, nullptr);
            else
                AppendMenuW(popup, MF_STRING | (i == selected || i == second || i == third ? MF_CHECKED : 0),
                            i + 1, items[i].c_str());
        }
        auto b = layout.targets.at(id);
        POINT p{LONG(b.right * layout.scale), LONG((b.bottom + 4) * layout.scale)};
        ClientToScreen(wnd, &p);
        int result = TrackPopupMenu(popup, TPM_RIGHTALIGN | TPM_RETURNCMD, p.x, p.y, 0, wnd, nullptr);
        DestroyMenu(popup);
        return result - 1;
    }
    void setMidiTiming(bool enabled) {
        preserveMidi = enabled;
        host.preserveMidiTiming(enabled);
        say(enabled ? L"MIDI の受信間隔を優先します。発音が少し遅れます。"
                    : L"MIDI の入力をすぐに鳴らします。");
    }
    void setMidiRelease(bool enabled) {
        midiRelease = enabled;
        host.useMidiRelease(enabled);
        say(enabled ? L"MIDI の離鍵値 1〜63 で鍵がゆっくり戻ります。"
                    : L"MIDI 入力は標準の速さで鍵を戻します。");
    }
    void setup() {
        switch (menu(
            Setup,
            {L"低遅延を優先", L"標準バッファ", L"", L"MIDI　すぐに鳴らす",
             L"MIDI　受信間隔を優先（発音が遅れます）", L"MIDI　離鍵の速さを使う", L"",
             L"出力を再接続", L"動作状況", L"キー操作",
             L"楽曲を閉じる"},
            preferFast ? 0 : 1, preserveMidi ? 4 : 3, midiRelease ? 5 : -1)) {
        case 0:
            preferFast = true;
            start();
            break;
        case 1:
            preferFast = false;
            start();
            break;
        case 3:
            setMidiTiming(false);
            break;
        case 4:
            setMidiTiming(true);
            break;
        case 5:
            setMidiRelease(!midiRelease);
            break;
        case 7:
            start();
            break;
        case 8: {
            const auto& s = stats;
            wstring status = L"WASAPI  •  " + ui.deviceName + L"\n";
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
                      L"\n";
            if (preserveMidi)
                status += L"MIDI　受信間隔を優先     区間内の平均追加時間  " + fixed(s.midiOffsetMs, 2) + L" ms\n";
            else
                status += L"MIDI　すぐに鳴らす\n";
            status += midiRelease ? L"MIDI　離鍵の速さを使用\n" : L"MIDI　標準の離鍵\n";
            status += L"\n入力待ちと出力待ちはアプリ内の入力と WASAPI キューの各平均です。\n"
                      L"物理的な入出力の遅延は含みません。";
            MessageBoxW(wnd, status.c_str(), L"オーディオの動作状況", MB_OK);
            break;
        }
        case 9:
            MessageBoxW(wnd,
                        L"A W S E D F T G Y H U J K O L P …    演奏\nZ / X    オクターブ移動\n↑ / ↓    "
                        L"ベロシティ\n1 〜 9    強弱の選択　　Shift ＋ 打鍵    アクセント\n"
                        L"C    ソフト　　V    ソステヌート\nB    ハーフペダル　　Space    サステイン\n"
                        L"N    押しながら PC の鍵やマウスを離すとゆっくり離鍵\n"
                        L"Enter    再生・一時停止・準備の中止　　Home    曲頭に戻る\n"
                        L"Shift + Enter    停止位置や構成で選んだ区間から、直前の余韻を含めて再生\n"
                        L"Shift + クリック    区間・ロール・進行バー・停止中の再生ボタン・「ここから再生」\n"
                        L"直前の最大 4 秒を計算します。一時停止からはそのまま再開します。\nEsc    "
                        L"全音停止\nCtrl + O    楽曲を開く\nCtrl + M / Ctrl + W    MIDI / WAV "
                        L"保存\nCtrl + E    強弱を編集　　Ctrl + S    楽譜を別名保存\n"
                        L"F4    内部表示の切り替え　　弦をクリック、鍵盤を右クリック、または ← → で音を固定\n"
                        L"F5    断面のスロー・打弦同期　　F6    全体図・打弦力の切り替え\n"
                        L"F7    共鳴する弦の表示・非表示　　F8    動きの履歴\n"
                        L"F9    見どころガイド（月光・弦から弦へ・タッチの聴き比べ・指を離す速さ）\n"
                        L"F11    弦の重なり　　基音・第2〜4部分音をクリックで選択\n"
                        L"Tab    曲の構成　　Page Up / Down    前後の区間へ\n"
                        L"編集中    ← → 選択　↑ ↓ で 1 ずつ変更　F2 数値入力　F3 試聴\n"
                        L"Ctrl + Z / Ctrl + Y    "
                        L"元に戻す・やり直す\n\nペダル名で保持・解除、下のバーで深さを調整します。\n"
                        L"鍵盤の手前を押すほど強い音になります。\nピアノロールをクリックすると再生位置"
                        L"を移動します。",
                        L"キー操作", MB_OK);
            break;
        case 10:
            if (editor.score() && mayDiscard()) {
                panic();
                editor = {};
                resetSelection();
                ui.source.clear();
            }
            break;
        }
    }
    void activate(Control id, bool withTail = false) {
        if (id >= Overview && !ui.canEdit(editor)) return;
        if (id != NoteValue) finishNumber();
        if (id >= Courses && id <= Follow && id != ResonanceView && id != KeepBlow)
            ui.tour.stop();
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
                ui.deviceName = devices[pos].name;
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
        case SaveScore:
        case Wav:
            chooseFile(id);
            break;
        case Inside:
            if (ui.dragging != None) break;
            layout.setInterior(ui, !ui.interior);
            host.observe(ui.interior);
            stats = host.stats();
            ui.launch = {};
            ui.noticeUntil = 0;
            break;
        case Guide:
            if (ui.editing || ui.tour.cues.empty() || ui.dragging != None) break;
            if (ui.picker.visible()) showSections(false);
            if (ui.tour.enabled) {
                ui.tour.stop();
            } else {
                if (!ui.interior) activate(Inside);
                ui.tour.enabled = true;
                followGuide(layout, ui, host.playing() ? host.position() : offset);
            }
            ui.noticeUntil = 0;
            break;
        case Sections:
            showSections(!ui.picker.visible());
            break;
        case CloseSections:
            showSections(false);
            break;
        case SectionItem:
            jumpTo(ui.picker.hit(layout, int(editor.sections().size()), ui.mx, ui.my), withTail);
            break;
        case PriorPage:
        case NextPage:
            movePicker(0, 0, id == PriorPage ? -1 : 1);
            break;
        case PriorSection:
        case NextSection: {
            int i = editor.sectionAt(host.playing() ? host.position() : offset);
            if (id == PriorSection)
                while (i > 0 && editor.sections()[i - 1].seconds == editor.sections()[i].seconds) --i;
            jumpTo(i + (id == PriorSection ? -1 : 1), withTail);
            break;
        }
        case Courses:
            if (int key = layout.courseAt(ui.mx, ui.my); key >= 0) {
                ui.focusKey = key;
                ui.follow = false;
            }
            break;
        case LowerKey:
        case HigherKey:
            ui.focusKey = std::clamp(ui.focusKey + (id == LowerKey ? -1 : 1), 21, 108);
            ui.follow = false;
            break;
        case Follow:
            if (ui.history.pinned()) break;
            ui.follow = !ui.follow;
            if (ui.follow && stats.lastPitch >= 21 && stats.lastPitch <= 108) ui.focusKey = stats.lastPitch;
            break;
        case SlowAction:
            ui.slowAction = !ui.slowAction;
            break;
        case ForcePanel:
            layout.toggleForce(ui);
            ui.noticeUntil = 0;
            break;
        case UnisonPanel:
            layout.toggleUnison(ui);
            ui.noticeUntil = 0;
            break;
        case FirstMode:
        case SecondMode:
        case ThirdMode:
        case FourthMode:
            if (ui.unisonPanel) ui.partial = id - FirstMode;
            break;
        case HistoryPanel:
            layout.toggleHistory(ui);
            ui.noticeUntil = 0;
            break;
        case HoldMotion:
            if (ui.historyPanel) {
                if (ui.history.pinned()) ui.history.clear();
                else ui.history.pin(layout.historyEnd, 1);
            }
            break;
        case MotionPlot:
            if (layout.scrub(ui, ui.mx)) {
                ui.dragging = MotionPlot;
                SetCapture(wnd);
            }
            break;
        case ResonanceView:
            ui.showResonance = !ui.showResonance;
            ui.noticeUntil = 0;
            break;
        case KeepBlow:
            if (!ui.forcePanel || !layout.targets.count(KeepBlow)) break;
            if (ui.tour.enabled)
                ui.tour.stop();
            else if (ui.reference.trace.midi)
                ui.reference.trace.midi = 0;
            else if (layout.painted.trace.midi)
                ui.reference = layout.painted;
            layout.targets.erase(KeepBlow);
            ui.noticeUntil = 0;
            break;
        case EditMode:
            if (editor.notes().empty()) break;
            if (!ui.editing) selectNote(editor.closestAttack(host.playing() ? host.position() : offset));
            else host.cancelPickup();
            if (ui.interior) host.observe(false);
            layout.setEditing(ui, editor, !ui.editing);
            ui.noticeUntil = 0;
            break;
        case NoteValue:
            host.cancelPickup();
            ui.numberEntry = true;
            ui.noticeUntil = 0;
            ui.digits.clear();
            break;
        case Undo:
        case Redo:
            if (id == Undo ? editor.canUndo() : editor.canRedo()) {
                pauseForEdit();
                focusNote(id == Undo ? editor.undo() : editor.redo());
                ui.history.clear();
                clearUnison();
                restartGuide();
                ui.noticeUntil = 0;
            }
            break;
        case PreviousNote:
        case NextNote:
            selectNote(ui.noteIndex + (id == NextNote ? 1 : -1));
            break;
        case Overview:
            selectNote(layout.hitOverview(editor, layout.targets.at(Overview), ui.mx, ui.my));
            break;
        case Lane:
        case NoteSlider:
            if (id == Lane) {
                int column = layout.columnAt(layout.targets.at(Lane), ui.mx);
                if (column >= int(editor.notes().size())) break;
                selectNote(column);
            } else host.cancelPickup();
            ui.dragValue = editor.notes()[ui.noteIndex].velocity;
            dragOrigin = ui.my;
            ui.dragging = id;
            SetCapture(wnd);
            drag();
            break;
        case Preview:
            audition();
            break;
        case PlaySelection:
            stopPreview();
            releasePedals();
            offset = editor.notes()[ui.noteIndex].start;
            playAtOffset(withTail);
            break;
        case Play:
            playPause(withTail);
            break;
        case Rewind:
            if (!editor.score()) break;
            releasePedals();
            offset = 0;
            if (ui.editing) {
                ui.noteIndex = 0;
                layout.reveal(ui.noteIndex, int(editor.notes().size()));
            }
            seek();
            break;
        case Timeline: {
            if (!editor.score()) break;
            releasePedals();
            Box progress = layout.progress(!editor.sections().empty() && !ui.editing);
            Box area = inside(progress, ui.mx, ui.my) ? progress : layout.targets.at(Timeline);
            offset = std::clamp((ui.mx - area.left) / (area.right - area.left), 0.f, 1.f) *
                     (editor.score()->duration + 4.);
            if (ui.editing) {
                ui.noteIndex = editor.closestAttack(offset);
                layout.reveal(ui.noteIndex, int(editor.notes().size()));
            }
            seek(withTail);
            break;
        }
        case Soft:
            ui.pedals.softLatch = ui.pedals.softLatch ? 0 : 127;
            sendPedals();
            break;
        case Sostenuto:
            ui.pedals.sostenutoLatch = !ui.pedals.sostenutoLatch;
            sendPedals();
            break;
        case Sustain:
            ui.pedals.damperLatch = ui.pedals.damperLatch ? 0 : 127;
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
            ui.settings = {};
            host.params(ui.settings);
            break;
        default:
            if ((id >= Gain && id <= Velocity) || id == SoftDepth || id == SustainDepth || id == Keys) {
                ui.dragging = id;
                SetCapture(wnd);
                drag();
            }
        }
        watchDetails();
    }
    void drag() {
        if ((ui.dragging == Lane || ui.dragging == NoteSlider) && !ui.canEdit(editor)) return;
        if (ui.dragging == Lane) {
            auto b = layout.targets.at(Lane);
            float delta = (dragOrigin - ui.my) * 127.f / std::max(1.f, b.bottom - b.top - 58);
            ui.dragValue = std::clamp(editor.notes()[ui.noteIndex].velocity + int(std::lround(delta)), 1, 127);
        } else if (ui.dragging == NoteSlider) {
            auto b = layout.targets.at(NoteSlider);
            float t = std::clamp((ui.mx - b.left) / (b.right - b.left), 0.f, 1.f);
            ui.dragValue = 1 + int(std::lround(126 * t));
        } else if (ui.dragging == MotionPlot) {
            if (ui.history.pinned()) layout.scrub(ui, ui.mx);
        } else if (ui.dragging == Keys) {
            int n = layout.hitKey(ui.mx, ui.my);
            if (n == mouseNote) return;
            if (mouseNote >= 0 && !pc[mouseNote]) host.note(mouseNote, 0, ui.slowRelease ? 1 : 0);
            mouseNote = n;
            if (n >= 0) {
                float position = (ui.my - layout.keys[n].top) / (layout.keys[n].bottom - layout.keys[n].top);
                host.note(n, touch(position));
            }
        } else if (ui.dragging == SoftDepth || ui.dragging == SustainDepth) {
            Box b = layout.targets.at(ui.dragging);
            float t = std::clamp((ui.mx - b.left - 12) / (b.right - b.left - 24), 0.f, 1.f);
            (ui.dragging == SoftDepth ? ui.pedals.softLatch : ui.pedals.damperLatch) = int(t * 127 + .5f);
            sendPedals();
        } else if (ui.dragging != None) {
            Box b = layout.targets.at(ui.dragging);
            if (ui.dragging == Dynamics) {
                b.left += 7;
                b.right -= 7;
            }
            float t = std::clamp((ui.mx - b.left) / (b.right - b.left), 0.f, 1.f);
            if (ui.dragging == Gain)
                ui.settings.gain = t * 2;
            else if (ui.dragging == Bright)
                ui.settings.brightness = .5f + t;
            else if (ui.dragging == Dynamics)
                ui.settings.dynamics = (60.f + std::round(t * 80)) / 100.f;
            else if (ui.dragging == Res)
                ui.settings.resonance = t * 2;
            else if (ui.dragging == Room)
                ui.settings.room = t * 2;
            else if (ui.dragging == Velocity) {
                ui.velocity = 1 + int(t * 126 + .5f);
                return;
            }
            host.params(ui.settings);
        }
    }
    void endDrag(bool played = false) {
        if (mouseNote >= 0 && !pc[mouseNote])
            host.note(mouseNote, 0, played && ui.slowRelease ? 1 : 0);
        mouseNote = -1;
        bool commit = ui.dragging == NoteSlider || ui.dragging == Lane;
        ui.dragging = None;
        if (GetCapture() == wnd) ReleaseCapture();
        if (commit) editVelocity(ui.dragValue);
    }
    void key(int code, bool down) {
        if (down && ui.dragging != None && code != VK_ESCAPE &&
            (ui.dragging == Lane || ui.dragging == NoteSlider || (GetKeyState(VK_CONTROL) & 0x8000)))
            return;
        if (down && ui.numberEntry) {
            int digit = code >= VK_NUMPAD0 && code <= VK_NUMPAD9 ? code - VK_NUMPAD0 : code - '0';
            if (digit >= 0 && digit <= 9 && !(GetKeyState(VK_CONTROL) & 0x8000)) {
                if (ui.digits.size() < 3) ui.digits += wchar_t('0' + digit);
                return;
            }
            if (code == VK_BACK) {
                if (!ui.digits.empty()) ui.digits.pop_back();
                return;
            }
            if (code == VK_ESCAPE) {
                ui.numberEntry = false;
                return;
            }
            if (code == VK_RETURN || code == VK_TAB) {
                finishNumber();
                if (code == VK_TAB) selectNote(ui.noteIndex + ((GetKeyState(VK_SHIFT) & 0x8000) ? -1 : 1));
                return;
            }
            if (code == VK_SHIFT || code == VK_CONTROL) return;
            finishNumber();
        }
        if (down && (GetKeyState(VK_CONTROL) & 0x8000)) {
            if (code == 'O')
                chooseFile(Open);
            else if (code == 'M')
                chooseFile(Midi);
            else if (code == 'W')
                chooseFile(Wav);
            else if (code == 'S')
                chooseFile(SaveScore);
            else if (code == 'E')
                activate(EditMode);
            else if (code == 'Z' || code == 'Y')
                activate(code == 'Y' || (GetKeyState(VK_SHIFT) & 0x8000) ? Redo : Undo);
            return;
        }
        if (down && code == VK_TAB && !ui.editing) {
            activate(Sections);
            return;
        }
        if (down && ui.picker.visible()) {
            if (code == VK_LEFT || code == VK_RIGHT || code == VK_UP || code == VK_DOWN) {
                movePicker((code == VK_RIGHT) - (code == VK_LEFT), (code == VK_DOWN) - (code == VK_UP), 0);
                return;
            }
            if (code == VK_RETURN) {
                jumpTo(ui.picker.cursor(), (GetKeyState(VK_SHIFT) & 0x8000) != 0);
                return;
            }
            if (code == VK_PRIOR || code == VK_NEXT) {
                activate(code == VK_PRIOR ? PriorPage : NextPage);
                return;
            }
        }
        if (down && !ui.editing && (code == VK_PRIOR || code == VK_NEXT)) {
            activate(code == VK_PRIOR ? PriorSection : NextSection, (GetKeyState(VK_SHIFT) & 0x8000) != 0);
            return;
        }
        if (down && code == VK_F9) {
            activate(Guide);
            return;
        }
        if (down && code == VK_F4) {
            activate(Inside);
            return;
        }
        if (down && code == VK_F5 && ui.interior) {
            activate(SlowAction);
            return;
        }
        if (down && code == VK_F6 && ui.interior) {
            activate(ForcePanel);
            return;
        }
        if (down && code == VK_F7 && ui.interior) {
            activate(ResonanceView);
            return;
        }
        if (down && code == VK_F8 && ui.interior) {
            activate(HistoryPanel);
            return;
        }
        if (down && code == VK_F11 && ui.interior) {
            activate(UnisonPanel);
            return;
        }
        if (down && ui.interior && (code == VK_LEFT || code == VK_RIGHT)) {
            activate(code == VK_LEFT ? LowerKey : HigherKey);
            return;
        }
        if (ui.canEdit(editor) && down) {
            switch (code) {
            case VK_LEFT:
            case VK_RIGHT:
                selectNote(ui.noteIndex + (code == VK_RIGHT ? 1 : -1));
                return;
            case VK_PRIOR:
            case VK_NEXT:
                selectNote(ui.noteIndex + (code == VK_NEXT ? layout.capacity() : -layout.capacity()));
                return;
            case VK_UP:
            case VK_DOWN:
                editVelocity(editor.notes()[ui.noteIndex].velocity +
                             (code == VK_UP ? 1 : -1) * ((GetKeyState(VK_SHIFT) & 0x8000) ? 8 : 1));
                return;
            case VK_F2:
                activate(NoteValue);
                return;
            case VK_F3:
                audition();
                return;
            }
        }
        if (code == 'N') {
            ui.slowRelease = down;
            return;
        }
        if (code == VK_SPACE || code == 'B' || code == 'V' || code == 'C') {
            if (code == VK_SPACE) ui.pedals.space = down;
            if (code == 'B') ui.pedals.half = down;
            if (code == 'V') ui.pedals.sostenutoKey = down;
            if (code == 'C') ui.pedals.softKey = down;
            sendPedals();
            return;
        }
        if (down) {
            if (code >= '1' && code <= '9') {
                constexpr int levels[] = {20, 32, 45, 60, 75, 88, 101, 114, 126};
                ui.velocity = levels[code - '1'];
                return;
            }
            switch (code) {
            case VK_RETURN:
                playPause((GetKeyState(VK_SHIFT) & 0x8000) != 0);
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
                ui.velocity = std::min(127, ui.velocity + 5);
                return;
            case VK_DOWN:
                ui.velocity = std::max(1, ui.velocity - 5);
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
        case WM_MOUSEWHEEL:
            if (ui.picker.visible() && ui.dragging == None) {
                activate(GET_WHEEL_DELTA_WPARAM(w) > 0 ? PriorPage : NextPage);
                InvalidateRect(wnd, nullptr, FALSE);
            } else if (ui.historyPanel && ui.dragging == None && layout.targets.count(MotionPlot)) {
                POINT pt{GET_X_LPARAM(l), GET_Y_LPARAM(l)};
                ScreenToClient(wnd, &pt);
                float x = pt.x / layout.scale;
                if (inside(layout.targets.at(MotionPlot), x, pt.y / layout.scale)) {
                    ui.tour.stop();
                    if (!ui.history.pinned()) layout.scrub(ui, x);
                    ui.history.step(GET_WHEEL_DELTA_WPARAM(w) > 0 ? 1 : -1);
                    InvalidateRect(wnd, nullptr, FALSE);
                }
            } else if (ui.canEdit(editor) && ui.dragging == None) {
                POINT pt{GET_X_LPARAM(l), GET_Y_LPARAM(l)};
                ScreenToClient(wnd, &pt);
                if (pt.y / layout.scale > bar && pt.y / layout.scale < layout.rack) {
                    finishNumber();
                    int dir = GET_WHEEL_DELTA_WPARAM(w) > 0 ? 1 : -1;
                    if (pt.x / layout.scale >= layout.divider)
                        editVelocity(editor.notes()[ui.noteIndex].velocity + dir);
                    else
                        selectNote(ui.noteIndex - dir);
                    InvalidateRect(wnd, nullptr, FALSE);
                }
            }
            return 0;
        case WM_RBUTTONDOWN:
            ui.mx = GET_X_LPARAM(l) / layout.scale;
            ui.my = GET_Y_LPARAM(l) / layout.scale;
            if (ui.interior && ui.dragging == None && layout.targets.count(Keys)) {
                if (int key = layout.hitKey(ui.mx, ui.my); key >= 0) {
                    ui.tour.stop();
                    ui.focusKey = key;
                    ui.follow = false;
                    watchDetails();
                    InvalidateRect(wnd, nullptr, FALSE);
                }
            } else if (!ui.editing && ui.dragging == None && !editor.notes().empty() &&
                       layout.targets.count(Timeline) && inside(layout.targets.at(Timeline), ui.mx, ui.my)) {
                selectNote(layout.hitOverview(editor, layout.targets.at(Timeline), ui.mx, ui.my));
                layout.setEditing(ui, editor, true);
                InvalidateRect(wnd, nullptr, FALSE);
            }
            return 0;
        case WM_MOUSEMOVE:
        case WM_LBUTTONDOWN:
            ui.mx = GET_X_LPARAM(l) / layout.scale;
            ui.my = GET_Y_LPARAM(l) / layout.scale;
            if (message == WM_LBUTTONDOWN)
                activate(layout.hit(ui.mx, ui.my, ui, editor), (w & MK_SHIFT) != 0);
            else {
                TRACKMOUSEEVENT tracking{sizeof(tracking), TME_LEAVE, wnd, 0};
                TrackMouseEvent(&tracking);
                if (ui.dragging != None) drag();
                SetCursor(LoadCursorW(nullptr, layout.hit(ui.mx, ui.my, ui, editor) != None ? IDC_HAND
                                                                                          : IDC_ARROW));
            }
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_MOUSELEAVE:
            if (ui.dragging == None) {
                ui.mx = ui.my = -1;
                InvalidateRect(wnd, nullptr, FALSE);
            }
            return 0;
        case WM_LBUTTONUP:
        case WM_CAPTURECHANGED:
            endDrag(message == WM_LBUTTONUP);
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_KEYDOWN:
            if (!(l & (1L << 30)) ||
                ((ui.editing || ui.interior || ui.picker.visible()) && w >= VK_LEFT && w <= VK_DOWN))
                key(int(w), true);
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_KEYUP:
            key(int(w), false);
            InvalidateRect(wnd, nullptr, FALSE);
            return 0;
        case WM_KILLFOCUS:
            endDrag();
            finishNumber();
            releaseLocal();
            return 0;
        case WM_CLOSE:
            if (job.valid()) {
                MessageBoxW(wnd, L"保存完了後に閉じられます。", title, MB_OK);
                return 0;
            }
            if (mayDiscard()) DestroyWindow(wnd);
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
    int checkPlayback(const fs::path& first, const fs::path& second);
    int run(HINSTANCE app, int show, int count, LPWSTR* args) {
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
        int winWidth = std::min(int(layout.width * dpi), int(work.right - work.left) * 95 / 100);
        int winHeight = std::min(int((layout.height + 40) * dpi), int(work.bottom - work.top) * 95 / 100);
        if (!CreateWindowExW(WS_EX_ACCEPTFILES, wc.lpszClassName, title, WS_OVERLAPPEDWINDOW,
                             (work.left + work.right - winWidth) / 2, (work.top + work.bottom - winHeight) / 2,
                             winWidth, winHeight, nullptr, nullptr, app, this))
            throw std::runtime_error("ウィンドウを作成できません");
        if (diagnostic) {
            const int result = checkPlayback(args[2], args[3]);
            DestroyWindow(wnd);
            return result;
        }
        try {
            start();
        } catch (const std::exception& e) {
            say(wide(e.what()));
        }
        ShowWindow(wnd, show);
        SetTimer(wnd, 1, 33, nullptr);
        if (args) {
            bool play = count == 3 && wstring(args[1]) == L"--play";
            fs::path file = play ? args[2] : count == 2 ? args[1] : L"";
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

// Hidden, opt-in diagnostic for the installed application. Only the UI
// thread waits. The actual callback writes WASAPI silent packets throughout.
int Window::checkPlayback(const fs::path& first, const fs::path& second) {
    int stage = 2;
    auto waitFor = [&](auto ready) {
        const auto limit = GetTickCount64() + 4000;
        const auto before = host.stats().callbacks;
        do {
            Sleep(5);
            update();
            if (!host.running() || stats.drops || stats.nonFinite) return false;
            if (stats.callbacks > before + 1 && ready()) return true;
        } while (GetTickCount64() < limit);
        return false;
    };
    auto clear = [&] {
        return !host.playing() && !stats.sustain && !stats.sostenuto && !stats.soft &&
               std::all_of(stats.keys.begin(), stats.keys.end(), [](int v) { return v == 0; });
    };
    auto music = [&] { return host.playing() && stats.lastVelocity > 0 && stats.currentSignal; };
    try {
        start();
        stage = 3;
        load(first, true);
        draw();
        if (!waitFor(music) || !layout.targets.count(Timeline)) return stage;
        stage = 4;
        const auto prior = stats.transport;
        activate(Play);
        if (!waitFor([&] { return host.paused() && !host.playing() && stats.transport != prior; })) return stage;
        const double pause = offset;
        const auto held = stats;
        if (!waitFor([&] { return offset == pause && stats.keys == held.keys && stats.sustain == held.sustain &&
                                   stats.soft == held.soft && stats.sostenuto == held.sostenuto; }))
            return stage;
        activate(Play);
        if (!waitFor([&] { return host.position() > pause && music(); })) return stage;
        const auto area = layout.progress(!editor.sections().empty());
        ui.mx = (area.left + area.right) / 2;
        ui.my = (area.top + area.bottom) / 2;
        activate(Timeline);
        const double middle = (editor.score()->duration + 4.) / 2.;
        if (!waitFor([&] { return host.position() >= middle - .001 && host.position() < middle + 1.; }))
            return stage;
        activate(Rewind);
        if (!waitFor([&] { return host.playing() && host.position() > 0 && host.position() < middle; }))
            return stage;
        stage = 5;
        for (auto pedal : {Sustain, Sostenuto, Soft}) activate(pedal);
        if (!waitFor([&] { return stats.sustain && stats.soft && stats.sostenuto; })) return stage;
        load(second);
        draw();
        if (ui.source != second || offset != 0 || sentDamper || sentSoft || sentSostenuto ||
            !waitFor([&] { return clear() && !stats.lastVelocity; }))
            return stage;
        stage = 6;
        activate(Play);
        if (!waitFor(music)) return stage;
        activate(Silence);
        if (!waitFor([&] { return clear() && !stats.lastVelocity; }) || offset != 0) return stage;

        // Exercise the real transport, input sources and inspection on a
        // silent device. No synthetic state is injected into the renderer.
        stage = 7;
        activate(Inside);
        draw();
        if (!ui.interior || layout.targets.count(Timeline) || !layout.targets.count(Courses)) return stage;
        if (!layout.targets.count(ResonanceView) || !ui.showResonance) return stage;
        activate(ResonanceView);
        draw();
        if (ui.showResonance) return stage;
        activate(ResonanceView);
        if (!layout.targets.count(SlowAction) || !ui.slowAction) return stage;
        activate(SlowAction);
        if (ui.slowAction) return stage;
        const auto& c4 = stats.mechanism.courses[60 - 21];
        pianoKey('A', true);
        if (!waitFor([&] { return c4.held && c4.impact >= 0 && c4.vibration > 0; })) return stage;
        draw();
        if (!layout.targets.count(ForcePanel) || !layout.targets.count(UnisonPanel)) return stage;
        this->key(VK_F11, true);
        if (!ui.unisonPanel || !waitFor([&] {
                const auto* u = stats.unison(60);
                return u && u->wires == 3 && u->modes == 4 && u->strike == c4.strike &&
                       Interference(u, 0).active() && ui.trail.size() >= 3;
            })) return stage;
        draw();
        if (!layout.targets.count(SecondMode) || layout.targets.count(Courses)) return stage;
        const auto secondTab = layout.targets.at(SecondMode);
        handle(WM_LBUTTONDOWN, MK_LBUTTON,
               MAKELPARAM(int((secondTab.left + secondTab.right) * layout.scale * .5f),
                          int((secondTab.top + secondTab.bottom) * layout.scale * .5f)));
        handle(WM_LBUTTONUP, 0, 0);
        draw();
        if (ui.partial != 1 || !ui.unisonPanel || !Interference(stats.unison(60), ui.partial).active())
            return stage;
        activate(ForcePanel);
        if (!ui.forcePanel || ui.trail.size() || ui.unisonPanel || layout.targets.count(SecondMode) ||
            layout.targets.count(Courses) ||
            !waitFor([&] { return stats.contact(60) && stats.contact(60)->complete; }))
            return stage;
        draw();
        if (layout.painted.trace.midi != 60 || !layout.targets.count(KeepBlow) ||
            layout.targets.count(Courses) || !layout.painted.trace.count)
            return stage;
        // Follow the same resize path as moving the hidden test window
        // between two monitors. No system or monitor settings are changed.
        RECT original{};
        if (!GetWindowRect(wnd, &original)) return stage;
        auto resizeAndRead = [&](int dpi, RECT bounds) {
            handle(WM_DPICHANGED, MAKELONG(dpi, dpi), reinterpret_cast<LPARAM>(&bounds));
            draw();
            if (!layout.targets.count(KeepBlow) || layout.painted.trace.midi != 60) return false;
            const auto b = layout.targets.at(KeepBlow);
            return layout.hit((b.left + b.right) * .5f, (b.top + b.bottom) * .5f, ui, editor) == KeepBlow;
        };
        if (!resizeAndRead(96, {0, 0, 915, 591})) return stage;
        const auto keep = layout.targets.at(KeepBlow);
        handle(WM_LBUTTONDOWN, MK_LBUTTON, MAKELPARAM(int((keep.left + keep.right) * layout.scale * .5f),
                                                     int((keep.top + keep.bottom) * layout.scale * .5f)));
        handle(WM_LBUTTONUP, 0, 0);
        if (!resizeAndRead(144, {0, 0, 1062, 1399}) || !resizeAndRead(GetDpiForWindow(wnd), original))
            return stage;
        if (ui.reference.trace.midi != 60 || ui.reference.trace.peak <= 0) return stage;
        activate(SlowAction);
        activate(Sostenuto);
        if (!waitFor([&] { return c4.latched; })) return stage;
        pianoKey('A', false);
        activate(Soft);
        host.receiveMidi(0xb0 | (64 << 8) | (64 << 16));
        host.receiveMidi(0x90 | (96 << 8) | (96 << 16));
        const auto& high = stats.mechanism.courses[96 - 21];
        if (!waitFor([&] {
                return !c4.held && c4.latched && c4.lift > .99f && high.held && high.undamped &&
                       !high.latched && stats.mechanism.soft > .99f && ui.focusKey == 96 &&
                       stats.mechanism.rail > .45f && stats.mechanism.rail < .55f;
            }))
            return stage;
        if (!waitFor([&] { return stats.contact(96) && stats.contact(96)->complete; })) return stage;
        if (!waitFor([&] {
                for (const auto& c : stats.mechanism.courses)
                    if (!c.strike && c.sympathetic > .03f) return true;
                return false;
            })) return stage;
        draw();
        if (layout.painted.trace.midi != 96 || ui.reference.trace.midi != 60 ||
            layout.painted.shift < .99f || ui.reference.shift > .01f)
            return stage;
        activate(KeepBlow);
        if (ui.reference.trace.midi) return stage;
        activate(LowerKey);
        if (ui.focusKey != 95 || ui.follow) return stage;
        activate(Follow);
        activate(Silence);
        if (!waitFor([&] { return clear() && !high.held && !c4.latched && c4.elapsed < 0; })) return stage;
        stage = 8;
        activate(Play);
        if (!waitFor([&] {
                return music() && stats.lastPitch >= 21 && stats.lastPitch <= 108 &&
                       stats.mechanism.courses[stats.lastPitch - 21].elapsed >= 0;
            }))
            return stage;
        const auto playingTake = stats.transport;
        activate(Play);
        if (!waitFor([&] { return host.paused() && stats.transport != playingTake; })) return stage;
        const auto still = stats.mechanism;
        const int pitch = stats.lastPitch, key = pitch - 21;
        if (key < 0 || key >= 88 || !still.frame || !still.courses[key].strike) return stage;
        if (!stats.contact(pitch) || stats.contact(pitch)->strike != still.courses[key].strike) return stage;
        activate(ForcePanel);
        draw();
        if (ui.forcePanel || layout.targets.count(KeepBlow) || !layout.targets.count(Courses)) return stage;
        activate(UnisonPanel);
        if (!waitFor([&] { return stats.unison(pitch) && ui.trail.size() == 1; })) return stage;
        const auto frozen = stats.unison(pitch)->x[0][0];
        activate(pitch > 21 ? LowerKey : HigherKey);
        if (ui.trail.size() || stats.unison(pitch)) return stage;
        activate(pitch > 21 ? HigherKey : LowerKey);
        if (ui.trail.size() || stats.unison(pitch) || !waitFor([&] {
                const auto* u = stats.unison(pitch);
                return u && u->x[0][0] == frozen && ui.trail.size() == 1 &&
                       stats.mechanism.frame == still.frame;
            })) return stage;
        draw();
        activate(ForcePanel);
        if (!waitFor([&] { return stats.contact(pitch) != nullptr; })) return stage;
        draw();
        activate(ui.focusKey > 21 ? LowerKey : HigherKey);
        if (ui.follow || !waitFor([&] {
                const auto& current = stats.mechanism;
                return current.frame == still.frame && current.generation == still.generation &&
                       current.courses[key].vibration == still.courses[key].vibration &&
                       current.courses[key].elapsed == still.courses[key].elapsed;
            }))
            return stage;
        draw();
        activate(Follow);
        activate(Play);
        if (!waitFor([&] {
                return music() && stats.mechanism.frame > still.frame &&
                       stats.mechanism.generation == still.generation;
            }))
            return stage;
        stage = 10;
        this->key(VK_F8, true);
        if (!ui.historyPanel || ui.forcePanel || !waitFor([&] { return ui.history.last() > 5; })) return stage;
        draw();
        if (!layout.targets.count(MotionPlot) || !layout.targets.count(HoldMotion) ||
            layout.targets.count(KeepBlow) || layout.targets.count(Courses)) return stage;
        const auto plot = layout.targets.at(MotionPlot);
        auto plotPoint = [&](float fraction) {
            return MAKELPARAM(int((plot.left + (plot.right - plot.left) * fraction) * layout.scale),
                              int((plot.top + plot.bottom) * layout.scale * .5f));
        };
        handle(WM_LBUTTONDOWN, MK_LBUTTON, plotPoint(.99f));
        handle(WM_MOUSEMOVE, MK_LBUTTON, plotPoint(.86f));
        handle(WM_LBUTTONUP, 0, plotPoint(.86f));
        if (!ui.history.pinned() || ui.history.selected() == ui.history.last()) return stage;
        int selected = ui.history.selected();
        POINT wheel{GET_X_LPARAM(plotPoint(.86f)), GET_Y_LPARAM(plotPoint(.86f))};
        if (!ClientToScreen(wnd, &wheel)) return stage;
        handle(WM_MOUSEWHEEL, MAKEWPARAM(0, WHEEL_DELTA), MAKELPARAM(wheel.x, wheel.y));
        if (ui.history.selected() != selected + 1) return stage;
        handle(WM_MOUSEWHEEL, MAKEWPARAM(0, -WHEEL_DELTA), MAKELPARAM(wheel.x, wheel.y));
        if (ui.history.selected() != selected) return stage;
        auto current = stats.mechanism.frame;
        if (!waitFor([&] { return music() && stats.mechanism.frame > current; }) ||
            !ui.history.pinned() || ui.history.selected() != selected) return stage;
        draw();
        activate(HoldMotion);
        if (ui.history.pinned() || !waitFor([&] { return ui.history.last() >= 0; })) return stage;
        draw();
        activate(HoldMotion);
        if (!ui.history.pinned()) return stage;
        stage = 8;
        draw();
        const auto barArea = layout.progress(!editor.sections().empty());
        ui.mx = (barArea.left + barArea.right) / 2;
        ui.my = (barArea.top + barArea.bottom) / 2;
        if (layout.hit(ui.mx, ui.my, ui, editor) != Timeline) return stage;
        activate(Timeline);
        if (ui.history.pinned() || ui.history.last() >= 0) return stage;
        const double goal = (editor.score()->duration + 4.) / 2.;
        if (!waitFor([&] { return host.position() >= goal - .001 && host.position() < goal + 1.; }))
            return stage;
        activate(EditMode);
        draw();
        if (ui.interior || ui.forcePanel || ui.historyPanel || ui.history.pinned() || !ui.editing ||
            !layout.targets.count(Overview)) return stage;
        activate(EditMode);
        draw();
        if (ui.editing || !layout.targets.count(Timeline)) return stage;
        activate(Silence);
        if (!waitFor(clear)) return stage;
        stage = 9;
        // The two menu choices must neither restart the stream nor lose
        // an overlapping key or pedal when the mode changes mid-gesture.
        const auto before = stats.callbacks;
        setMidiTiming(true);
        host.receiveMidi(0x91 | (61 << 8) | (104 << 16));
        Sleep(3);
        host.receiveMidi(0x92 | (61 << 8) | (87 << 16));
        host.receiveMidi(0xb2 | (64 << 8) | (52 << 16));
        host.receiveMidi(0x82 | (61 << 8));
        if (!preserveMidi || !waitFor([&] {
                return stats.callbacks > before && stats.keys[61] == 87 && stats.sustain == 52;
            })) return stage;
        setMidiTiming(false);
        if (preserveMidi || !waitFor([&] {
                return !stats.midiOffsetMs && stats.keys[61] == 87 && stats.sustain == 52;
            })) return stage;
        stage = 10;
        activate(Inside);
        setMidiRelease(true);
        host.receiveMidi(0x81 | (61 << 8) | (32 << 16));
        host.receiveMidi(0xb2 | (64 << 8));
        if (!waitFor([&] { return clear() && stats.mechanism.courses[61 - 21].releaseVelocity == 32; }))
            return stage;
        setMidiRelease(false);
        pianoKey('A', true);
        if (!waitFor([&] { return c4.held && !c4.releaseVelocity; })) return stage;
        this->key('N', true);
        pianoKey('A', false);
        this->key('N', false);
        if (!waitFor([&] { return clear() && c4.releaseVelocity == 1 && c4.returnDelay == .045f; }))
            return stage;
        draw();
        activate(Inside);
        activate(Silence);
        draw();
        if (ui.interior || !waitFor(clear)) return stage;
        stage = 11;
        if (editor.sections().size() > 1) {
            activate(Sections);
            draw();
            if (!ui.picker.visible() || layout.targets.count(Timeline) || !layout.targets.count(SectionItem))
                return stage;
            if (ui.picker.pageCount(layout, int(editor.sections().size())) > 1) {
                activate(NextPage);
                if (layout.targets.count(SectionItem)) return stage;
                activate(PriorPage);
                draw();
            }
            ui.picker.open(1, int(editor.sections().size()));
            draw();
            auto item = ui.picker.item(layout, 1);
            ui.mx = (item.left + item.right) / 2;
            ui.my = (item.top + item.bottom) / 2;
            if (layout.hit(ui.mx, ui.my, ui, editor) != SectionItem) return stage;
            activate(SectionItem);
            if (offset != editor.sections()[1].seconds || host.playing() || ui.picker.visible()) return stage;
            activate(Rewind);
        }
        stage = 12;
        if (!ui.tour.cues.empty()) {
            activate(Guide);
            draw();
            if (!ui.interior || !ui.tour.enabled || ui.tour.index || !layout.targets.count(Guide)) return stage;
            const auto& cues = ui.tour.cues;
            auto wires = std::find_if(cues.begin(), cues.end(), [](auto& c) { return c.view == Panel::Unison; });
            if (wires != cues.end()) {
                stage = 14;
                offset = wires->seconds() - .1;
                seek();
                if (!ui.boardVisible() || !waitFor([&] { return stats.measured(wires->key); })) return stage;
                this->key(VK_ESCAPE, true);
                if (ui.tour.enabled || watchedPitch ||
                    !waitFor([&] { return !stats.pendingTransport && !stats.unisons.watched; })) return stage;
                activate(Guide);
                stage = 12;
            }
            auto force = std::find_if(cues.begin(), cues.end(), [](auto& c) { return c.view == Panel::Force; });
            if (force == cues.end()) return stage;
            offset = force->seconds();
            seek();
            activate(Play);
            if (!waitFor([&] { return music() && ui.tour.first.trace.midi == force->key; })) return stage;
            activate(Play);
            if (!waitFor([&] { return host.paused(); })) return stage;
            draw();
            if (!ui.forcePanel || ui.tour.current() != &*force || !layout.targets.count(KeepBlow)) return stage;
            activate(Rewind);
            if (ui.tour.index || ui.tour.first.trace.midi || host.playing()) return stage;
            activate(Play);
            if (!waitFor(music)) return stage;
            const int next = editor.sectionAt(host.position()) + 1;
            if (next < int(editor.sections().size())) {
                activate(NextSection);
                if (!waitFor([&] { return host.playing() && host.position() >= editor.sections()[next].seconds; }))
                    return stage;
            }
            activate(HigherKey);
            if (ui.tour.enabled || ui.follow) return stage;
            activate(Guide);
            // The guide fingerprint identifies Inside, including a renamed
            // copy. At 13 s its low chord has already been released. A cold
            // start would send CC66 without capturing any of those keys.
            if (isInsideGuide(cues)) {
                stage = 13;
                offset = 13.;
                seek(true);
                if (!host.preparing() || wasPlaying || ui.history.last() >= 0) return stage;
                draw();
                if (!waitFor([&] {
                        if (host.preparing() || !host.playing() || stats.pendingTransport ||
                            host.position() < 13. || !stats.sostenuto)
                            return false;
                        for (int midi : {48, 52, 55}) {
                            const auto& bass = stats.mechanism.courses[midi - 21];
                            if (!bass.latched || bass.held || bass.elapsed < .7f) return false;
                        }
                        return true;
                    }))
                    return stage;
                stage = 12;
            }
            load(first);
            if (ui.tour.enabled || ui.tour.current() || ui.picker.visible()) return stage;
            if (!waitFor(clear)) return stage;
        }
        return 0;
    } catch (const std::exception&) {
        return stage;
    }
}
} // namespace piano::desktop::app

int WINAPI wWinMain(HINSTANCE app, HINSTANCE, PWSTR, int show) {
    using namespace piano::desktop::app;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    HRESULT com = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    int result = 1, count{};
    LPWSTR* args = CommandLineToArgvW(GetCommandLineW(), &count);
    const bool diagnostic = args && count > 1 && wstring(args[1]) == L"--check-playback";
    if (!diagnostic || count == 4) {
        try {
            Window main;
            main.diagnostic = diagnostic;
            result = main.run(app, show, count, args);
        } catch (const std::exception& e) {
            if (!diagnostic) MessageBoxW(nullptr, wide(e.what()).c_str(), title, MB_ICONERROR);
        }
    }
    if (args) LocalFree(args);
    if (SUCCEEDED(com)) CoUninitialize();
    return result;
}
