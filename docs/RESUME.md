# Atelier 再開メモ　2026-12-27 16:35 JST

**[聴覚的な自然さを最優先する方針](rd07/listen-first.md)に移行。連打・離鍵から実録比較を再開する。** GPT 6.3 Astra のみ、Fast、Persistent。自前の物理音源を実用条件で実ピアノと識別できない目標は未達。[最終評価](rd07/eartrial.md)は未実施。聴感で最良と確認した版はない。

- 現在の採用版は 3433956。**音は変わっていない。** [R32](rd07/trim.md) の 28792b5 と公開音響を照合済み。[構成](architecture/components.md)・[係数](architecture/parameters.md)。研究用の可逆試作は本体と分ける。
- [MAPS の逆順提示](rd07/listen-maps.md) では実録識別が 0.6.0 20/24、F1 17/24、[R32](../measurements/rd07/listen-maps-r32.json) 23/24。[R44d](rd07/weak-listening.md) の別の弱強対で現行18/24、初速案20/24。各12刺激×2順。試行・評価者の独立性は保証されない。順位は付けない。[先行分析](rd07/repeat-texture.md)の3連打例を増やし、実録の制音・立上り・音色を調べる。
- 07:35 UTC 時点の最新の正式な開発音響比較は [R45f](../research/experiments/velocity/compliance45/plan.md) 0080282、f1。7,760合成打の再検算で低音項を外した初速案 curve-noL のみ次の検査へ。未聴取。[R45g](../research/experiments/velocity/shockaudit45/README.md) g1 の剛壁検査は合格。R45h・i の続行は打弦の手掛かりに応じる。R41p p1 は Windows 全51本を検査、Ubuntu 記録後に検算する。257標本ごとの再設定は機械的な発音速度の証拠にならない。
- **後回し**　[A12b](architecture/frame-performance-plan.md) b1 初回976対完走。短時間の SSE2 held・one、長時間の AVX2 repeat0・SSE2 repeat127 で期限超過の警報。short と long 両方で予定の再検査が必要。[A12c](../benchmarks/mechanism/layout12/README.md) は相対アドレスの移動を特定、速度への因果は不明。採用せず待機。R41n n1 は未計時。R46e e1 は6本ビルド後に MSBuild が短縮した tlog 名に対応できず停止、性能・音響結論なし。

## 研究と保存の再開

1. `git status --short --branch -uall`、`git log -5 --oneline`、`git rev-list --left-right --count HEAD...@{u}`（PowerShell では末尾を引用）とリモートを照合。ブランチは `research/atelier-acoustics-07`。方針転換時の未確定1件は 88f6a73 に保存、同名リモートまで照合済み。`git show 88f6a73:docs/RESUME.md` に16:16時点の全実験と[さらに前の履歴](RESUME-20261227-1210.md)。本体への統合、mainへの反映、リリースは別の判断。
2. Windows は `artifacts/research-env/Scripts/python.exe -X utf8 -B`、Ubuntu は `artifacts/architecture/linux-env.sh`。BLAS・OMP 各1スレッド。既存計測器のバイトは固定。復元は `research/reproduce.py`。原本・失敗例・他者の変更を保持、再試行は新規の名前に記録する。
3. 開発・既知反復の MAPS、B1、Iowa、Plath を最終評価に使わない。[B2](rd07/bivib-upright.md) は .15 分割転送中。計画・候補の固定まで未開封で維持。試験待ちの資料は聴取・解析対象から除く。
