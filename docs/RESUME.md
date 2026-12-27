# Atelier 再開メモ　2026-12-27 16:16 JST

作業中のブランチは `research/atelier-acoustics-07`。**音源本体は 3433956 の研究統合版。アーキテクチャの受入れと聴覚上の同等性は、別々に未達。** GPT 6.3 Astra のみ、Fast。外部公開と課金なし。[移動前から12:10までの履歴](RESUME-20261227-1210.md)は当時の状態をそのまま保存した。古いコマンドはそのまま再実行しない。

## 16:16 JST 時点

- [R39u](rd07/link-trial.md) 全60対を固定。96 kHz、64 frames、88鍵の再打直後の次の呼出しが14,400/14,400回で超過。SSE2 案の統合保留。[R46a](../benchmarks/attack/path46/README.md) は水平和をまとめても組込み後の静的命令削減がほとんど残らない。
- [R44c・e](rd07/weak-components.md) 全3案の製品回帰が各24件成功。curve の本体の強弱誤差が縮んだが、高音の初動と joint の持続線に課題あり。両案保留。[R44d](rd07/weak-listening.md) 既知の録音で j11～14 は全回答を先に固定。主問で対照18/24、curve 20/24を識別。優劣や正式な同等性は未判定。[R45a](../research/experiments/velocity/mechanism45/README.md) では初速を変えた影響は弦系に残る。
- [R41d](rd07/first-step-abi.md) 通常の ABI 各25,900回、4案とも Windows と Ubuntu の各親と一致。旧 both は棄却。[R41f](rd07/contact-environments.md)・[R41g](../benchmarks/attack/power/README.md) で数学関数の丸め、入力と打切りの影響を区別した。[R41e](rd07/first-step-cost-plan.md) は現行版での性能比較の計画を固定。
- [A10i・k](architecture/entry.md) は公開出力に差0。初打前の一部省略は分割依存を保持し、全内部状態には符号付きゼロの相違あり。ペダル復帰後は初打後も残る。
- [R41h](rd07/abi-platform.md) は現行版で全88鍵を257標本間隔で再打したとき48 kHz の Windows・Ubuntu 間の誤差電力比 −19.33 dB。通常の時刻付き入力の全体は −107.57 dB。[R41i](rd07/played-contact.md) で Windows の実打約2,767万回の荷重と同じ入力の数値参照の差は最大70.76 µN。これだけから環境差の原因を判断できない。
- [R41j](rd07/repeat-platform.md) j2 の558件を再検算した。急速再打で MIDI 53 のみでも環境差を再現。ソフト固定0の全鍵再打で誤差が縮小。離鍵あり100・200 ms の368件は絶対差0.000014未満。R41k で鍵ごとの力の変化、[R41l](../benchmarks/host/peer41/README.md) で独立検算。
- [R38l](rd07/precision-cost.md) 計672起動を再集計。AVX2・88鍵ではベクトル化で倍精度の親から約73%短縮、96 kHz ではそれでも全コールが超過。手元の結果は [R38m](rd07/free-timeout.md) L1 22/24、V1 V3 は23/24。単独測定は L1 が150秒で打切り、V1 61.324秒、V3 61.652秒。全案で再打の荷重検査失敗を維持する。
- [R41k](../benchmarks/attack/trace41/report.md) 急速再打の MIDI 53 の力だけを他環境の値で置換すると出力差は約−80.9 dB。第20部分音の初期回転係数だけで初期の差が消えたが、回転係数を全て揃えても後にべき乗の差が出る。[R41m](rd07/strike-sensitivity.md) 単一環境でも一打に微小な変化を加えると、特定の再打間隔で増幅。[改行を含む原本復元](architecture/source-bytes.md)と検算に成功。
- [R45b](../research/experiments/velocity/spectra45/README.md)・[R45c](../research/experiments/velocity/frame45/README.md) で弱打低音の2～4 kHz の約87%が frame の3本に集中。実録への同強度の注入は28/70件しか検出できない。2線の背景候補あり。[R45d](rd07/frame-loss-plan.md) 初回 d1 の5版をビルドし予備検査。B1 の20打は左右が全長同一、差の電力の dB 比は欠測のまま残す。05:16 UTC に境界の説明を訂正。旧原本は保持。d2 では5版のソースとコードを照合した。
- [R46b](../benchmarks/attack/cost46/README.md) Split の post1 推定命令は対象ループ等だけで約3%減。音色追跡時に追加計算あり。実時間未検証。元の報告書を再計算し改行を除いて一致、追加試行は --run で分離する。
- [R41e](rd07/first-step-cost.md) e1/sample1 が完走。720対・10,080観測を生記録から再検算。通常で local は12/12短縮、サイクル −3.262%、期限超過298→262/672。最悪値増加があり、[R41n](rd07/sustain-plan.md) で初回・持続・再打直後の両幅を確認へ。first・refresh は次点、predict は条件未達。
- [A10j](architecture/entry-timing.md) j2 完走。24,192試行・7,750,656コールの全判定を独立検算。未打鍵の主条件は両親、各比較で合格。通常の P→E で超過が −42件と +135件。反復した悪化で両方保留。再計時しない。
- [A12](architecture/frame-plan.md) 9bba692 の子 a2ad0fc（research/a12-frame）を本体へ入れる前の検査中。`artifacts/architecture/frame12` の before と tree、trial0 と trial1。両 OS 各2,155,064語一致、全鍵4,928、76条件と9組、R16 力・終了・バス指標が新旧で一致。A06の照合器が旧音量補間で止まる経緯は 87ddf3e と 28792b5 の隔離ビルドで再現、[R32 と比較した回帰](../benchmarks/mechanism/integrated.py)を検算した。旧 R33b/c は before で再計算し一致。[A12b](architecture/frame-performance-plan.md) b1 の cold 384対、short 560対が終了。short の SSE2 の held・one で警報。06:48 UTC から long を専用計時中。07:15 UTC までに24/32対。SSE2 で自己対照にも大きな実行時間の変動。終わってから警報の組を再検査。[R41n](rd07/sustain-plan.md) n1（1d43740）は A03 の2版を固定し待機。
- [R45d](../research/experiments/velocity/lossaudit45/README.md) d2 970打×6、単独640条件。固定線は減少するが MAPS 低音で2–4 kHz の強弱幅誤差中央値が約5.5 dB拡大、全案保留。[R45e](../research/experiments/velocity/wireaudit45/README.md) e1 192打で力と弦状態を再計算、初期の荷重波形の寄与が低音24鍵・中音23鍵で最大。音響出力は別評価。
- [R41o](../research/experiments/impact/resetaudit/README.md) o1、初回の環境差は再打前。[R41p](../benchmarks/attack/gap41/plan.md) は257標本ごとの置き直しを調べるための試作、未実行。[R47a](../research/experiments/duplexaudit/README.md) a1、後部弦47鍵の試算2,115系列を検算、主判定は0/47鍵と14/47鍵。
- [R46c](../benchmarks/attack/register46/plan.md) 初回の c1 は MSBuild の属性検出の不具合。実際のコマンドも検査する c2 を再構成し AVX512 256-bit の信号一致。RSP の事前判定は0→0で保留。RBP に由来する番地を [R46d](../benchmarks/attack/frame46/README.md) で分離検査、内側の実行サイクルは未確認。
- 専用計時中に [R45f](../research/experiments/velocity/compliance45/plan.md) 浅い圧縮の2補正、[R45g](../research/experiments/velocity/shock45/plan.md) 剛壁の衝撃スペクトル、[R46e](../benchmarks/attack/coverage46/plan.md) 再打直後の経路、A12c・A03 集計の計画とコードを準備。未実行。計時後に R41p とともに試験し、R45f の control と none から R45g を観測する。R41p の Ubuntu は記録だけ。両 OS とも NumPy を使う検査を通すまでは未検証。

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
3. 分割取得 .14 は休止・終了済み。専用計時終了まで再開しない。[B2](rd07/bivib-upright.md) は候補と評価計画の凍結まで未開封。既知の MAPS、B1、Iowa、Plath は最終評価に使用しない。[本試験](rd07/eartrial.md) は未実施。
