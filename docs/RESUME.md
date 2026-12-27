# Atelier 再開メモ　2026-12-27 18:42 JST

**[聴覚的な自然さを最優先する方針](rd07/listen-first.md)。連打と保持音の差に加え、最初の打音と弦・機構・板の伝搬を分離。** GPT 6.3 Astra のみ、Fast、Persistent。自前の物理音源を実用条件で実ピアノと識別できない目標は未達。[最終評価](rd07/eartrial.md)は未実施。聴感で最良と確認した版はない。

- 現在の採用版は 3433956。**音は変わっていない。** [R32](rd07/trim.md) の 28792b5 と公開音響を照合済み。[構成](architecture/components.md)・[係数](architecture/parameters.md)。研究用の可逆試作は本体と分ける。
- [R48a・b](../research/experiments/strike48/README.md) で現行と R32 の開発402演奏一致。連打の実録は GPT 6.3 Astra の4セッションで48/48識別。24演奏・17鍵・1台。同じ録音の2窓を独立に数えない。[自由記述](../research/experiments/strike48/descriptions.md)・[離鍵の低域](../research/experiments/stop48/notes.md)・[上音の揺れ](../research/experiments/sustain48/README.md)・[36 ms境界](../research/experiments/tap48f/README.md)。以前の [M1](rd07/listen-maps.md) と [R44d](rd07/weak-listening.md) とは問題が異なる。
- [R49a・b2](../research/experiments/unison49/README.md) 12条件×28演奏を検算。[R49c–e](../research/experiments/unison49/ears.md) 現行対試作 both、自然さは試作6・現行2・差なし16、ABX 18/24。汎化する改善を確認できず不採用。実録への近さで両順とも無踏み69Pの切れ際が弱い。B2 は未開封。
- [R49f](../research/experiments/real49/README.md) 実録同士の差を12組で両順調査。反復と強弱、個体・録音条件の差を区別。[低音の実録](../research/experiments/low50/README.md)は離鍵で約100 Hzの山が目立つ。マイク・部屋・録音個体の寄与は不明。
- [R50a](../research/experiments/return50/README.md) 中音の落下・鍵盤復帰を増強すると弱打で過大。[R50b](../research/experiments/transfer50/README.md) 打弦と組み合わせ、弱打の一部で近づくが B1 高音のアタック・MAPS 和音等で悪化。[R50c・d](../research/experiments/transfer50/ears.md) map3Half を12録音で両順聴取。自然さは試作1・現行3・差なし20、近さは6・2・16。54と69で近さが逆転、採用しない。[R50e](../research/experiments/isolate50/README.md) 分離介入で保持音差の原因を確認、ずれ選択の丸めを再検算。B2 は未開封。
- [R51a](../research/experiments/fast51/README.md) 93Pで実録の後半の再励振が小さい。機構の不達と弱音を区別できない。[R51b・c](../research/experiments/flight51/README.md) 残振動の位相を反映した飛行は初打のみならず打撃間も一部改善、包絡悪化、極短時間で指令上書き。[直接聴取](../research/experiments/flight51/ears.md)に一貫した支持なし。j35 は同一対の誤りで除外し原本維持。
- [R52a〜e](../research/experiments/catch52/README.md) 鍵盤復帰の36 ms境界。finish3 は48 kHzで1標本ずれの最大残差を単音で約32 dB縮小し、6鍵でも入力順の副作用を回避。402演奏中8件の最後で差が生じ、自然さは試作4・現行2・差なし18、ABX 13/24。研究用に保留。
- [R53a・w](../research/experiments/window53/README.md) 同じ単音24鍵で実録識別。発音40 ms前から24/24、+0で21/24、+20で15/24、+250で14/24。[逆順 R54a](../research/experiments/onset54/README.md) +0 は15/24、先に鳴った音を19/24選択。帯域で強弱が逆転。左右だけの対照は独立8セッション全32件で差なし。音高・時間の対照は通過、**ステレオ知覚は未確認**。識別しにくいと結論しない。
- [R53b–e](../research/experiments/bridge53/README.md) 92モード板との双方向結合。wire は連打包絡が改善、通常単音・和音で悪化。両順12演奏の直接評価は自然さ9対3、近さ4対8、各12件同票。採用見送り。[R53f](../research/experiments/isolated53/plan.md) 17e30cb、artifacts/rd07/r53/f1 で共通板を各鍵に分離、移調時のモード数も固定。28連打二重後に402演奏を確認し、r53/c1 と照合する。
- **最新解析**　[R54b](../research/experiments/sources54/README.md) 全90開発単音、制限前7経路を分離して照合。強打の最初5 msが合成で強い28/30。弱打は3.5–8.5 kHzの初動が鋭くレールと雑音が主因の候補。強打は局所放射経路の弦と板の伝搬、弱打は鍵盤の底付きと接触時間を競合仮説として試作する。既知の録音に合わせた遅延や残響を足さない。
- 打弦 [R45f](../research/experiments/velocity/compliance45/plan.md) は curve-noL だけ次の検査に残した。未聴取。[R45g](../research/experiments/velocity/shockaudit45/README.md) は検算済み。R41p p1 の Win・Linux 集計 1ed94cf2 を検算、257標本ごとの再設定で効果が逆転し統合しない。
- **後回し**　[A12b](architecture/frame-performance-plan.md) b1 初回976対完走。短時間の SSE2 held・one、長時間の AVX2 repeat0・SSE2 repeat127 で期限超過の警報。short と long 両方で予定の再検査が必要。[A12c](../benchmarks/mechanism/layout12/README.md) は相対アドレスの移動を特定、速度への因果は不明。採用せず待機。R41n n1 は未計時。R46e e1 は6本ビルド後に MSBuild が短縮した tlog 名に対応できず停止、性能・音響結論なし。

## 研究と保存の再開

1. `git status --short --branch -uall`、`git log -5 --oneline`、`git rev-list --left-right --count HEAD...@{u}`（PowerShell では末尾を引用）とリモートを照合。ブランチは `research/atelier-acoustics-07`。方針転換時の未確定1件は 88f6a73 に保存、同名リモートまで照合済み。`git show 88f6a73:docs/RESUME.md` に16:16時点の全実験と[さらに前の履歴](RESUME-20261227-1210.md)。本体への統合、mainへの反映、リリースは別の判断。
2. Windows は `artifacts/research-env/Scripts/python.exe -X utf8 -B`、Ubuntu は `artifacts/architecture/linux-env.sh`。BLAS・OMP 各1スレッド。既存計測器のバイトは固定。復元は `research/reproduce.py`。原本・失敗例・他者の変更を保持、再試行は新規の名前に記録する。
3. 開発・既知反復の MAPS、B1、Iowa、Plath を最終評価に使わない。[B2](rd07/bivib-upright.md) は .15 分割転送完了。CRC と一覧、880件の順序付き SHA-256 を2回照合（93810a9d0e910d2f）。候補固定まで波形・特徴量は未使用で維持。試験待ちの資料は聴取・解析対象から除く。
