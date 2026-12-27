# Atelier 再開メモ　2026-12-27 17:17 JST

**[聴覚的な自然さを最優先する方針](rd07/listen-first.md)。連打の合間に聴こえる鍵の復帰と制音を比較中。** GPT 6.3 Astra のみ、Fast、Persistent。自前の物理音源を実用条件で実ピアノと識別できない目標は未達。[最終評価](rd07/eartrial.md)は未実施。聴感で最良と確認した版はない。

- 現在の採用版は 3433956。**音は変わっていない。** [R32](rd07/trim.md) の 28792b5 と公開音響を照合済み。[構成](architecture/components.md)・[係数](architecture/parameters.md)。研究用の可逆試作は本体と分ける。
- [R48a・b](../research/experiments/strike48/README.md) で現行と R32 の開発402演奏一致。連打の実録は GPT 6.3 Astra の4セッションで48/48識別。24演奏・17鍵・1台。同じ録音の2窓を独立に数えない。[自由記述](../research/experiments/strike48/descriptions.md)・[離鍵の低域](../research/experiments/stop48/notes.md)・[上音の揺れ](../research/experiments/sustain48/README.md)・[36 ms境界](../research/experiments/tap48f/README.md)。以前の [M1](rd07/listen-maps.md) と [R44d](rd07/weak-listening.md) とは問題が異なる。
- **最新完了**　[R49a・b2](../research/experiments/unison49/README.md) 12条件×28演奏を検算。[R49c–e](../research/experiments/unison49/ears.md) 現行対試作 both、自然さは試作6・現行2・差なし16、ABX 18/24。汎化する改善を確認できず不採用。実録への近さで両順とも無踏み69Pの切れ際が弱い。B2 は未開封。
- **進行中**　[R49f](../research/experiments/real49/listen.md) 実録同士の2セッション（j27・28、ears48/f1、封印 24ae3bf46b12c20b85a5f0bcbd67f9ed9f07ad07a1ab72981a35f6abf8d5dd2f）。両者の直接聴取の確認後に回答固定・集計。[R50a](../research/experiments/return50/plan.md) 81ae324、artifacts/rd07/r50/a1 で9条件を隔離。離鍵の反力と打鍵由来の低域を切り分け、早い反力と遅い反力の帯域・時刻・強弱の副作用を再測定する。
- 打弦 [R45f](../research/experiments/velocity/compliance45/plan.md) は curve-noL だけ次の検査に残した。未聴取。[R45g](../research/experiments/velocity/shockaudit45/README.md) は検算済み。R41p p1 の Win・Linux 集計 1ed94cf2 を検算、257標本ごとの再設定で効果が逆転し統合しない。
- **後回し**　[A12b](architecture/frame-performance-plan.md) b1 初回976対完走。短時間の SSE2 held・one、長時間の AVX2 repeat0・SSE2 repeat127 で期限超過の警報。short と long 両方で予定の再検査が必要。[A12c](../benchmarks/mechanism/layout12/README.md) は相対アドレスの移動を特定、速度への因果は不明。採用せず待機。R41n n1 は未計時。R46e e1 は6本ビルド後に MSBuild が短縮した tlog 名に対応できず停止、性能・音響結論なし。

## 研究と保存の再開

1. `git status --short --branch -uall`、`git log -5 --oneline`、`git rev-list --left-right --count HEAD...@{u}`（PowerShell では末尾を引用）とリモートを照合。ブランチは `research/atelier-acoustics-07`。方針転換時の未確定1件は 88f6a73 に保存、同名リモートまで照合済み。`git show 88f6a73:docs/RESUME.md` に16:16時点の全実験と[さらに前の履歴](RESUME-20261227-1210.md)。本体への統合、mainへの反映、リリースは別の判断。
2. Windows は `artifacts/research-env/Scripts/python.exe -X utf8 -B`、Ubuntu は `artifacts/architecture/linux-env.sh`。BLAS・OMP 各1スレッド。既存計測器のバイトは固定。復元は `research/reproduce.py`。原本・失敗例・他者の変更を保持、再試行は新規の名前に記録する。
3. 開発・既知反復の MAPS、B1、Iowa、Plath を最終評価に使わない。[B2](rd07/bivib-upright.md) は .15 分割転送中。計画・候補の固定まで未開封で維持。試験待ちの資料は聴取・解析対象から除く。
