# Atelier 再開メモ　2026-12-27 13:20 JST

作業中のブランチは `research/atelier-acoustics-07`。**音源本体は 3433956 の研究統合版。アーキテクチャの受入れと聴覚上の同等性は、別々に未達。** GPT 6.3 Astra のみ、Fast。外部公開と課金なし。[移動前から12:10までの履歴](RESUME-20261227-1210.md)は当時の状態をそのまま保存した。古いコマンドはそのまま再実行しない。

## 13:20 JST 時点

- [R39u](rd07/link-trial.md) 全60対を固定。96 kHz、64 frames、88鍵の再打直後の次の呼出しが14,400/14,400回で超過。SSE2 案の統合保留。[R46a](../benchmarks/attack/path46/README.md) は水平和をまとめても組込み後の静的命令削減がほとんど残らない。
- [R44c・e](rd07/weak-components.md) 全3案の製品回帰が各24件成功。curve の本体の強弱誤差が縮んだが、高音の初動と joint の持続線に課題あり。両案保留。[R44d](rd07/weak-listening.md) 既知の録音で j11～14 は全回答を先に固定。主問で対照18/24、curve 20/24を識別。優劣や正式な同等性は未判定。[R45a](../research/experiments/velocity/mechanism45/README.md) では初速を変えた影響は弦系に残る。
- [R41d](rd07/first-step-abi.md) 通常の ABI 各25,900回、4案とも Windows と Ubuntu の各親と一致。旧 both は棄却。[R41f](rd07/contact-environments.md)・[R41g](../benchmarks/attack/power/README.md) で数学関数の丸め、入力と打切りの影響を区別した。次は **現行版の実打での打切りと誤差**、環境差の PCM への波及、現行版に対する費用の順に調べる。
- [A10i・k](architecture/entry.md) は公開出力に差0。初打前の一部省略は分割依存を保持し、全内部状態には符号付きゼロの相違あり。ペダル復帰後は初打後も残る。
- [R38m](rd07/free-timeout-plan.md) 3案目 V3 の CTest 実行中。L1 は hammer と repertoire、V1 は hammer に失敗。終了後に check で全結果を固定。[R38l](rd07/precision-cost-plan.md) の prep1、[A10j](architecture/entry-timing-plan.md) の j2 の事前検査は完了。実測は3件とも未開始。各原本の開始・終了記録を調べ、未実行のものだけを単独で実施。人手のなかった中断も失敗として残す。

## 前回までの到達点

|領域|固定した証拠・限界|
|---|---|
|構造|[移行](architecture/migration.md)、[構成](architecture/components.md)、[パラメーター](architecture/parameters.md)、[研究基盤](architecture/research.md)。C++20＋C ABI 1。アプリの再生キューと選択解除を修正。|
|性能|[3言語比較](architecture/languages.md)、[査読](architecture/languages-review.md)、[負荷比較](architecture/capacity-result.md)、[位相](../benchmarks/phase/result.md)、[初打](rd07/attack-result.md)。96 kHz、64 frames、全88鍵の再打で期限超過が残る。[SSE2 案](rd07/sse-result.md) 9508a84 は隔離。|
|音響|[R32](rd07/trim.md) の補間を採用した音響基準は 28792b5。R31p の統合版はこの出力を維持。全鍵4,928バッファー、演奏例9組、Windows 24・Ubuntu 20件の照合結果は[初打](rd07/attack.md)を参照。新たな統合時には取り直す。|
|課題|[受動弦の先行差](architecture/receiver-causality.md)、[初打後の負荷](architecture/prelude-result.md)、[ハンマー・弦の連成](rd07/precision-audio.md)、[離鍵](rd07/release.md)、[初速とソフトペダル](rd07/velocity-coupling.md)。開発聴取の j9・j10 は主問23/24を識別。|

## 再開時の注意

1. `git status --short --branch` と `git log -6 --oneline`、各処理のプロセスとログ、start・done・finish の実在を確認。原本、失敗例、未追跡の試作、過去の配布物は消さない。既存測定器のハッシュが再集計の前提。新しい計測は空の名前へ、集計は上書きせず照合する。計時は1件ずつ。
2. Windows Python は `artifacts/research-env/Scripts/python.exe`、Ubuntu は `artifacts/architecture/linux-env.sh`。数値計算のスレッド数を1に固定。アーカイブ・実験の復元は `research/reproduce.py`、各実験の報告書とローカル原本を参照。
3. 分割取得の .12 を実行中（out/rd07/fill-b2.12.log）。専用の測定開始前に .12.pause を用意し、プロセスの終了を確認する。[B2](rd07/bivib-upright.md) は候補と評価計画の凍結まで未開封。既知の MAPS、B1、Iowa、Plath は最終評価に使用しない。[本試験](rd07/eartrial.md) は未実施。
