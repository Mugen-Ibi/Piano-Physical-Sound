# Atelier 公開記録　2026-12-27 21:49 JST

**[v0.7.0-beta.1](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0-beta.1) は GitHub Pre-release として公開済み。** 製品とタグは bfca398、試聴集は f1244aa。[検証](validation-0.7.md)・[9曲の演奏判断](performances-07.md)・[再現手順](distribution-07.md)。安定版 v0.6.0 と main は維持した。公開物、`dist/0.7.0-beta.1`、`dist/Atelier-0.7.0-beta.1-*.zip` は上書きしない。

**本人の試聴結果待ち。** `Listening/index.html` から演奏と音源を別々に比較できる。本人の感想と希望を受けて課題を決めるまで自律作業・監視を行わない。以後は研究側の[再開メモ](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/research/atelier-acoustics-07/docs/RESUME.md)と[半自律型の方針](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/research/atelier-acoustics-07/docs/rd07/listen-first.md)を優先する。新規 GitHub Release に別途承認は不要。

- 研究と製品は別管理。公開準備は `release/0.7.0-beta.1`、8曲の試作だけは `research/atelier-performances-07` の0489b4f。Echoだけ改訂を採用。選定後の検証98b0928でリモート一致、未送信・変更・ステージ・未追跡0、+0/−0を確認。現在値は照合し直すこと。
- 最新の比較は音源e107、演奏j113、分割全曲確認w117・f118。配布音響3433956。実録への近さが聴覚的に最良と確かめられたモデルはない。研究側で実施した[再打直前の低音の検査](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/2aceed6/research/experiments/carry60/README.md)は未採用。以下は配布時点の背景記録。

---

## 分岐時点　Atelier 再開メモ　2026-12-27 20:23 JST

**[聴覚的な自然さを最優先する方針](rd07/listen-first.md)。鍵盤機構に加え、音を聞き分ける先行音と低音の部分音の干渉を再検討。** GPT 6.3 Astra のみ、Fast、Persistent。自前の物理音源を実用条件で実ピアノと識別できない目標は未達。[最終評価](rd07/eartrial.md)は未実施。聴感で最良と確認した版はない。

- 現在の採用版は 3433956。**音は変わっていない。** [R32](rd07/trim.md) の 28792b5 と公開音響を照合済み。[構成](architecture/components.md)・[係数](architecture/parameters.md)。研究用の可逆試作は本体と分ける。
- [R48a・b](../research/experiments/strike48/README.md) で現行と R32 の開発402演奏一致。連打の実録は GPT 6.3 Astra の4セッションで48/48識別。24演奏・17鍵・1台。同じ録音の2窓を独立に数えない。[自由記述](../research/experiments/strike48/descriptions.md)・[離鍵の低域](../research/experiments/stop48/notes.md)・[上音の揺れ](../research/experiments/sustain48/README.md)・[36 ms境界](../research/experiments/tap48f/README.md)。以前の [M1](rd07/listen-maps.md) と [R44d](rd07/weak-listening.md) とは問題が異なる。
- [R49a・b2](../research/experiments/unison49/README.md) 12条件×28演奏を検算。[R49c–e](../research/experiments/unison49/ears.md) 現行対試作 both、自然さは試作6・現行2・差なし16、ABX 18/24。汎化する改善を確認できず不採用。実録への近さで両順とも無踏み69Pの切れ際が弱い。B2 は未開封。
- [R49f](../research/experiments/real49/README.md) 実録同士の差を12組で両順調査。反復と強弱、個体・録音条件の差を区別。[低音の実録](../research/experiments/low50/README.md)は離鍵で約100 Hzの山が目立つ。マイク・部屋・録音個体の寄与は不明。
- [R50a](../research/experiments/return50/README.md) 中音の落下・鍵盤復帰を増強すると弱打で過大。[R50b](../research/experiments/transfer50/README.md) 打弦と組み合わせ、弱打の一部で近づくが B1 高音のアタック・MAPS 和音等で悪化。[R50c・d](../research/experiments/transfer50/ears.md) map3Half を12録音で両順聴取。自然さは試作1・現行3・差なし20、近さは6・2・16。54と69で近さが逆転、採用しない。[R50e](../research/experiments/isolate50/README.md) 分離介入で保持音差の原因を確認、ずれ選択の丸めを再検算。B2 は未開封。
- [R51a](../research/experiments/fast51/README.md) 93Pで実録の後半の再励振が小さい。機構の不達と弱音を区別できない。[R51b・c](../research/experiments/flight51/README.md) 残振動の位相を反映した飛行は初打のみならず打撃間も一部改善、包絡悪化、極短時間で指令上書き。[直接聴取](../research/experiments/flight51/ears.md)に一貫した支持なし。j35 は同一対の誤りで除外し原本維持。
- [R52a〜e](../research/experiments/catch52/README.md) 鍵盤復帰の36 ms境界。finish3 は48 kHzで1標本ずれの最大残差を単音で約32 dB縮小し、6鍵でも入力順の副作用を回避。402演奏中8件の最後で差が生じ、自然さは試作4・現行2・差なし18、ABX 13/24。研究用に保留。
- [R53a・w](../research/experiments/window53/README.md) 同じ単音24鍵で実録識別。発音40 ms前から24/24、+0で21/24、+20で15/24、+250で14/24。[逆順 R54a](../research/experiments/onset54/README.md) +0 は15/24、先に鳴った音を19/24選択。帯域で強弱が逆転。左右だけの対照は独立8セッション全32件で差なし。音高・時間の対照は通過、**ステレオ知覚は未確認**。識別しにくいと結論しない。
- [R53b–e](../research/experiments/bridge53/README.md) 92モード板との双方向結合。wire は連打包絡が改善、通常単音・和音で悪化。両順12演奏の直接評価は自然さ9対3、近さ4対8、各12件同票。採用見送り。[R53f](../research/experiments/isolated53/README.md) 各鍵で板を分離しても和音の悪化が大半残る。[R53g](../research/experiments/mobility53/README.md) 低中音の122部分音で初期の見かけの音高誤差3.85→4.84 cent、後期の変化量誤差3.44→4.87 dB。36は初期ピークが探索端。弦内と音圧を区別する。
- [R54b](../research/experiments/sources54/README.md) 全90開発単音で7経路を分離、強打の最初5 msが合成で強い28/30。[R54d](../research/experiments/onset54/matched-results.md) 同じ16鍵で強弱を比較。1.5 kHz以上の実録判別は弱打4→逆順1、強打15→12正解。弱打の背景と音の弱さを分ける。
- [R54c](../research/experiments/path54/README.md) 局所放射の空気遅延で強打の初動は近づくが幅やスペクトルで悪化。[R54e〜g](../research/experiments/path54/abx.md) 自然さ2対2・差なし20、近さ24件全て同票、現行とのABXは16/24。不採用。
- [R55a](../research/experiments/bottom55/README.md) 12案×402演奏。レールの力を1 msに広げて弱打の3.5〜8.5 kHzの量が改善、1.5〜3.5 kHzで退行。[R55b〜f](../research/experiments/bottom55/ears.md) 同じ12弱打の両順で自然さ1対1・差なし22、近さ全同票、現行とのABX 13/24。底付きの遅延も順序によらない支持なし。現行維持。
- [R55g](../research/experiments/phase55/README.md) 底付きの時刻を乱数位相を含めて移しても強弱と帯域で結果が異なり不採用。
- [R56a](../research/experiments/precursor56/README.md) 16鍵×同ペダル強弱、16セッションで発音240 ms前の35 msだけで実録64/64識別、発音後120 msでも56/64。背景だけの合成は全32件が書出しディザと完全一致。環境の手掛かりをピアノの差と混同しない。背景の追加は行わない。
- [R57a](../research/experiments/beats57/README.md)・[b,c](../research/experiments/wound57/README.md) 第5〜12部分音の回復不足に着目。偏極差と2本の調律差を分離。[R57d〜i](../research/experiments/wound57/ears.md) wide は実録との近さで36・39が両順とも支持、30で両順とも過剰、自然さ11対11・同票2。full の近さは j110 が対照で失敗し片順のみ。採用見送り。[R57j](../research/experiments/grand57/README.md) 既知グランドB1の400件で36・39は逆に揺れず35・40が大きい。同じ鍵への一律補正は避ける。
- [R56b〜e](../research/experiments/mute56/README.md) 機構放射を取り除くと高音離鍵を損ない、弱打・連打で識別。自然さも現行20対試作0・差なし16。消音は棄却。
- [R57k](../research/experiments/wound57/horizon.md) 試聴した区間で動きを再測定。上音の強度比には退行。[R58a〜c](../research/experiments/twin58/README.md) 2本巻線の各弦に第2偏極を与えた試作は、部分音の回復量で36・39の誤差をわずかに縮め、30・33で拡大。97/402演奏に音の変化。採用しない。
- [R58d〜i](../research/experiments/twin58/ears.md) 12件を両順で比較。H2〜4限定では現行とのABX 13/24、H5以上では24/24。高次の揺れは実録への近さで15対6・同票3、自然さでは1対22・同票1。単純な間隔拡大は棄却。
- [R59a〜e](../research/experiments/contact59/README.md) 7f918eb。打弦の定荷重・台形・差商と速度減衰。仕事の誤差は縮小したが、反復28件の立上りは7.689→7.676 dB、高域に退行。未採用。別の聴感やB1検査は配布後に再判断する。
- **現在の分岐点**　2026-12-27 11:18 UTC の追加指示で9曲の演奏と配布を優先。release/0.7.0-beta.1 へ分岐、製品に採用したエンジン3433956だけを使用。DEMO-B0 は v0.6.0 の8曲、DEMO-B1 は artifacts/architecture/p31/win-signal の9曲。入力・CLI・WAV・MIDI のSHAを検査、Prismのローカル改行のみCRLF、GitのLFと一致。Echoは旧版にない。デモ変更版はDEMO-B2、音源自体に追加採用があればDEMO-B3。GitHub Releaseは公開しない。配布確定後に当ブランチで新旧の聴取から生じた課題を反映し研究を継続。候補はR58の実録・合成の二本の周波数成分の時間推定（ローカル poles58-proto の陰性対照を先に再検査）と反復の再励振。
- 打弦 [R45f](../research/experiments/velocity/compliance45/plan.md) は curve-noL だけ次の検査に残した。未聴取。[R45g](../research/experiments/velocity/shockaudit45/README.md) は検算済み。R41p p1 の Win・Linux 集計 1ed94cf2 を検算、257標本ごとの再設定で効果が逆転し統合しない。
- **後回し**　[A12b](architecture/frame-performance-plan.md) b1 初回976対完走。短時間の SSE2 held・one、長時間の AVX2 repeat0・SSE2 repeat127 で期限超過の警報。short と long 両方で予定の再検査が必要。[A12c](../benchmarks/mechanism/layout12/README.md) は相対アドレスの移動を特定、速度への因果は不明。採用せず待機。R41n n1 は未計時。R46e e1 は6本ビルド後に MSBuild が短縮した tlog 名に対応できず停止、性能・音響結論なし。

## 研究と保存の再開

1. `git status --short --branch -uall`、`git log -5 --oneline`、`git rev-list --left-right --count HEAD...@{u}`（PowerShell では末尾を引用）とリモートを照合。ブランチは `research/atelier-acoustics-07`。R58d〜i 保存時に HEAD・リモートが 2fb1a06 で一致、未送信・未追跡・ステージ・変更は全て0、差分+0/−0。`git show 88f6a73:docs/RESUME.md` に16:16時点の全実験と[さらに前の履歴](RESUME-20261227-1210.md)。本体への統合、mainへの反映、リリースは別の判断。
2. Windows は `artifacts/research-env/Scripts/python.exe -X utf8 -B`、Ubuntu は `artifacts/architecture/linux-env.sh`。BLAS・OMP 各1スレッド。既存計測器のバイトは固定。復元は `research/reproduce.py`。原本・失敗例・他者の変更を保持、再試行は新規の名前に記録する。
3. 開発・既知反復の MAPS、B1、Iowa、Plath を最終評価に使わない。[B2](rd07/bivib-upright.md) は .15 分割転送完了。CRC と一覧、880件の順序付き SHA-256 を2回照合（93810a9d0e910d2f）。候補固定まで波形・特徴量は未使用で維持。試験待ちの資料は聴取・解析対象から除く。
