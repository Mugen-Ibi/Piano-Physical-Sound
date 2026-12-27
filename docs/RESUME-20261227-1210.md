# Atelier 再開メモ　2026-12-27 12:10 JST

**再開済み。** 同じブランチ `research/atelier-acoustics-07`。元の音響対照は R32（`28792b5`）、現在の統合研究版は出力一致を確認した R31p（`3433956`）。アーキテクチャ、実機との聴覚的同等性はそれぞれ継続審査中。全作業と独立評価は GPT 6.3 Astra 限定、Fast 設定。外部公開なし。既知の録音は最終判定に再利用しない。

## 12:10 JST 時点

- 統合版は 3433956。[R38h・j](rd07/precision-audio.md) で打点の倍精度化は録音誤差の増大に加え、単独の CLI 解析でも4案全て150秒で打切り。[R38k](rd07/precision-tail.md) の自由振動を分離した3案は元の倍精度版と両幅で全観測一致（24940ee、4f41c24、原本 `artifacts/rd07/free38/full2`）。次に接触中と自由振動の費用を区別し、解析の所要時間と旧試験を検査する。
- [R41c](../benchmarks/attack/edges/README.md) の境界検査は Windows と Ubuntu の2幅で各17,600,560比較に差なし。基準側には環境間の差がある。通常ビルドの first と refresh は現行エンジンに移植して検査する。A10i は初打後の処理を変えない設計を優先。
- [R44b](rd07/weak-response.md) 原本 `artifacts/rd07/weak44/full1` は全測定・独立再集計と集計の再現を完了。curve と joint のみ追試対象。高音の初動、MAPS の鍵による悪化、部分音以外の高域の寄与を調べる。本体未統合。R44c では既知開発群だけを用いる。
- [R39u](rd07/link-trial-plan.md) の専用計時に移る。原本 `artifacts/rd07/relocation39/final` と同名のログを確認し、開始済みなら起動し直さない。全120起動が終了し done.json を確認後、replay と verify を各1回。計時中に別の実験・ビルド・転送・途中集計を重ねない。未開封の B2 は .11 で停止済み。専用時間の後に .12 で取得を再開。

## 11:43 JST 時点

- [A10h](architecture/prelude-result.md) と [R44a](rd07/velocity-factors.md) を独立検算まで保存。前者は初打前の負荷を減らしたが初打後の超過増を確認した。後者は強打の高域を抑えすぎた。[R38i](../research/experiments/coupled/precision_restrike/README.md) は再コンパイルでも全1,300観測と失敗を再現。R38h の CTest と開発録音比較は完了。対照24/24、4案は各22/24、全案の音響警報を維持。
- [R38j](rd07/timeout-plan.md) で時間切れのあった解析1件を同じ上限で分離する。計時前の照合は通過。原本は `artifacts/rd07/r38j/first`。次は [R39u](rd07/link-trial-plan.md) の専用計時。開始記録と done.json を確認し終了・再検算まで再試行しない。これら2試験中は他の実験、ビルド、転送を重ねない。 .11 は2/26ブロックと次の一部を確保して停止済み。専用枠の後に .12 を使う。
- [R44b](rd07/weak-response-plan.md) で弱打の仕事と整音の切り分けを事前登録、試作用の5案を作成。計時終了後の計測先は `artifacts/rd07/weak44/full1`。R41c と A10i は現行 3433956 を母体に戻して検査する。いずれも本体未統合。

## 11:33 JST 時点

- 取り込み済みのエンジンは引き続き 3433956。R40c、R43b、[R38e～g](rd07/precision-result.md)、[R41 の計時](rd07/first-step.md)と再集計済み。[R41b](rd07/first-step-precision.md) の公開 API で丸め方向の反例あり。carry、both を棄却。現行版で first と refresh を次に分けて検査する。
- R38h は既知の開発用録音と回帰を検査中。R38i は再打で旧試験の4案全敗と F1/F3 の超過を検出し、別ビルドで再確認中。R44a は `artifacts/rd07/factors44/full1` の16案・970打を再集計した。A10h の計時と `artifacts/architecture/prefix/h1/report` の再集計も完了。両実験の独立確認と報告の保存が残る。いずれも候補を統合しない。
- 次は R44b の連続的な打撃速度と部分音伝達の分離実験、および [R39u](../benchmarks/attack/relocation/) の専用計時。R39u の原本名 final は未着手。計時処理の直前には他の実験をすべて止める。B2 は .11 で未開封取得を継続。`out/rd07/fill-b2.11.pause` を作り、プロセスが終了してから計時する。以降は .12 で再開。既存の計時、原本、配布物は上書きしない。

## 11:06 JST 時点

- [R39q～s](rd07/sse-result.md) は長時間の追試と独立した再集計まで終了。SSE2 の利点は再現したが AVX2 の位相127の超過警報が残る。9508a84 は隔離 worktree に保存。本体へ統合しない。[R39t](../benchmarks/attack/layout/) で同じ AVX2 オブジェクトのリンク位置を固定する試験体を作成。原因の計時は未実施。
- [A10e～g](architecture/receiver-causality.md) と [R42](rd07/iso-response.md)、R43a の結果を記録。既知の開発データによる比較。指令変換は診断専用。R40c と R43b の測定は終了し、原本 `artifacts/rd07/dynamic40c/full1` と `artifacts/rd07/onset43b/full1` を集計・照合する。R38e/f/g の精度と引き継ぎは測定・別計算ともに終了。報告と集計の保存が残る。
- [R41](rd07/first-step-plan.md) の18条件に入る前に出力と接触履歴の同一性を確認。現在 `artifacts/rd07/r41/isolation/record` で専用計時。標準出力は隣の record.log。途中結果は採否に使わない。終了したら同一スクリプトで再集計し、別枠で A10h を計時。計時中の他のビルド、評価、参照取得を禁止。完了済みの計時は再試行せず、既存ファイルを上書きしない。
- B2 の取得を fill-b2.10 の13/39ブロックで停止。A10h の終了後、別の .11 ログと停止ファイルを使い継続する。[未開封の扱い](rd07/bivib-upright.md)を守る。測定対象には追加しない。履歴中の進行状況と食い違う場合、新しい節と実際のローカル原本を優先する。

## 10:23 JST 時点

- [R39q の結果](rd07/sse-result.md)を固定。Windows、Ubuntu、SDK の試験、回帰用76件と9組、全鍵4,928バッファーの一致を確認。計時初回1,952起動は終了、記録 6bbd73c。連打の位相127で AVX2 の超過589→592、増加3/4対。本体変更はまだ行わない。[R39r](rd07/sse-repeat-plan.md) は short 終了、long を1度だけ追試中。10:21 JST のログで18/32対。終了は artifacts/architecture/capacity/r39r-long/done.json とプロセス終了、原本照合で確認する。以降、重い処理と資料取得を再開できる。
- 追試の集計は `python -B benchmarks/attack/recheck_linked.py long $cap/r39q-long $cap/r39r-long --out $cap/r39r-long.json`。$cap は artifacts/architecture/capacity 。再計時や上書きはしない。R39s は既存の打鍵後5コールを分解し、16までとそれ以降も別集計。再計時なし。独立した技術審査後に採否判断。
- 計時終了後に [R38e](rd07/precision-plan.md) と [再打 R38f](rd07/precision-return-plan.md)、[R40c](rd07/velocity-coupling-plan.md)、[R41](rd07/first-step-plan.md) の隔離ビルドと動作検査。R41 の計時は別途専用枠。B2 取得（継続先 .10）を含む他の作業とその計時を同時に実行しない。
- 作成中の次の実験は [A10e](architecture/prefix-plan.md)、[A10f/g](architecture/receiver-causality-plan.md)、[R42](rd07/iso-response-plan.md)。比較のプログラムと検査条件を用意。ビルドも実測もまだ。R42 は R37d の既知の970打鍵を使い、強弱を合わせたときに残る差を調べる。事前計画のソースを確定し、検査に合格した段階で実行する。録音から求めた指令値を製品へ流用しない。

## 09:46 JST 時点

1. [R39q の本体比較](rd07/sse-plan.md)の cold・short と [R39r](rd07/sse-repeat-plan.md) の short までを記録。SSE2 の主比較では初回が約11%、保持が約4.6%短縮。自己対照の超過変動が大きく、期限達成の保証はできない。専用計時中の long は32対のうち16対までログ確認。完成は capacity/r39q-long と done.json を確認してから linked.py replay、report_linked.py で判断。警報があれば long 全体の1回限りの追試。計時終了までビルド、転送、他の測定は再開しない。統合の採否は独立検証後。
2. [R38c/d](rd07/coupled-engine.md) の4案はすべて保留。単精度で弦状態を保存した後の位置差、強弱の幅と Iowa の5窓の悪化、旧 hammer の再打鍵回帰を確認。R38e では [精度と引き継ぎ](rd07/precision-plan.md) を分け、別に [R40c](rd07/velocity-coupling-plan.md) ではソフトペダルの圧密と初速を切り分ける。双方とも計時後にビルドして検査する。
3. [R33b/c](rd07/frame-result.md)・[A10b/c/d](../benchmarks/receiver/README.md) を再現して保存。B2 は fill-b2.9 で停止、未完39ブロック。再開は専用計時の外で .10 の新しいログと停止用ファイルを使う。未使用群であるため分析しない。録音の評価は MAPS 既知群、B1 グランド既知群、Iowa・Plath の開発群だけを予定する。

## 09:05 JST 時点

以下は新しい段階を先に記載。古い節の実行指示は当時の履歴であり、実行中のジョブや書込み先の存在を再確認してから再開する。

1. [R38a/b](rd07/coupled.md) の倍精度打撃は単発3,432条件×8、再打鍵792条件×4を測定。単発の6案が仕事等の判定を通過。離脱直後の再接触を含めて評価。[R38c](rd07/coupled-engine-plan.md) の音源内試験と [R38d](rd07/coupled-audio-plan.md) の発音検証へ進む。R37d の既知970件で測定方法の移植を確認する。
2. SSE2 の高速化 [R39](../benchmarks/sse/README.md) から選んだ案は別の worktree `artifacts/rd07/r39q-source` (9508a84)。統合前の [R39q](rd07/sse-plan.md) 専用計時を開始。出力先は `artifacts/architecture/capacity/r39q-{cold,short,long}`、一式の終了は done.json と再集計で確認する。進行中のバイナリや固定したスクリプトを変更しない。
3. A10d の原本は `artifacts/architecture/receiver-c`。direct は現行との比較で遅延が悪化する条件があり未統合。R34 両案とも不採用。[R37](rd07/release.md) は4段階を再現済み。B2 は fill-b2.8 までで40ブロック残。専用枠の外で .9 へ進める。評価に使わない。

## 08:32 JST 時点

- [R31q](rd07/attack-result.md) で初打改善と再打鍵時の限界を確認。96 kHz、64鍵、64フレームの初回AVX2超過は96対で59→14。88鍵の連打には毎回超過が残る。再現確認を含む詳細は同報告。次は R39 の SSE2 2案を隔離計測する。`artifacts/rd07/r39` の専用枠が終わるまでビルドや転送を重ねない。
- A10b は全160条件を完走。余韻の位相を固定した案は clock36 と全波形が一致し、96 kHz 半踏みなどの一部で処理時間が悪化。統合保留。生記録を `artifacts/architecture/receiver-phase` 周辺に保管。
- [R35a](rd07/material.md)、[R36a](rd07/hereditary.md)、[R36b](rd07/fixture.md) を実行。剛壁の試験機質量仮説は最大力の差に有効、離脱位置は逆方向。[R35k](../research/experiments/kinematics/report.md) のハンマー単体の中点化は不採用。[R38a](rd07/coupled-plan.md) で弦の更新2種類と材料4種類を独立な倍精度系で検査する。
- R37a～c の移植版は開発群各208行で[個別記録の一致](../measurements/rd07/release-port.json)を確認。d は `artifacts/rd07/dynamic37/pack`、初速だけの変更は高音の弱打で問題が残る。B2（接触禁止の検証用）は fill-b2.7 まで、41ブロック残り。計時後に新しいログと停止用ファイル名 .8 で続きから取得する。

## 08:04 JST までの経過

1. [R31p](rd07/attack.md) は18条件で初回の処理量減、9条件は候補の全試行で期限超過。独立点検で後続の集計区間を訂正した。統合試験版で Windows 24・Ubuntu 20・Python 291件、SDK と全鍵4,928バッファー、デモ9組を照合済み。新たな [R31q](rd07/attack-confirm.md) は `artifacts/architecture/capacity/q3129,q3131,q3133,q3135,q3137` に原本。q3139 は追試中。まず done.json または capacity.json とプロセスの有無を確認。SSE2・96 kHz・88鍵保持で3%超の処理時間増のため [R31s](rd07/attack-guard-plan.md) を次に実行。過去の予約枠を再利用しない。R34 の軸振動並べ替えは両案とも悪化して終了、`artifacts/rd07/r34/RESULTS.md`。
2. [A11](../benchmarks/phase/result.md) は打鍵の位相で負荷集中が直後にずれることを確認。独立再計算あり。[A10](architecture/tail.md) 両案は保留。受動弦だけで時刻を固定する A10b は `artifacts/architecture/receiver-phase`。初回試作の1,176分割照合で差なし。速度と長い減衰を要検証。
3. B2 は `fill-b2.6.log` まで。精密計時後に別名で `python -B -m research.datasets.bivib_blocks --instrument upright --fetch --seconds 10800 --pause out/rd07/fill-b2.7.pause` を実行し、[規約](rd07/bivib-upright.md)を守る。MAPS 開発 j9・j10 は23/24正答。R32 [再現](rd07/trim.md)では25試行5,685件一致。R33b/c の開発・反復検証と360件の分解を `artifacts/rd07/r33` に保存。
4. R35a 剛壁 rigid3 と R36a graded は計算完了。R35k はハンマー単独の中点化でエネルギーが増えたため保留。次は [R36b](rd07/fixture-plan.md) で試験台慣性を検算し、R38 で弦・材料・ハンマーの仕事を揃える。R37a/b は初打・離鍵・反復の差と失敗試作を `artifacts/rd07/{release37,return37}/pack` に保存。R37c は `artifacts/rd07/paths37`、R38 係数調査は `artifacts/rd07/r38/spectrum` に設計済み。これらの試験、ビルド、転送は専用の計時期間中に実行しない。

## 07:31 JST までの経過

1. Windows のキュー上限と画面の古い選択を修正。独立再検査、SDK、波形比較を [A08](architecture/migration.md) に記録。[研究ツール](architecture/research.md) に PCD 10区間と4試験の対比較を追加。[係数](architecture/parameters.md) 81分類・47量を記録。
2. [R32](rd07/trim.md) は4鍵の補正を存置、3曲線の対数統合を採用。Windows 24件、Ubuntu 20件、Python 239件が成功。候補と本体の全鍵4,928バッファーと MAPS 402件を照合。再生成済みの WAV と MIDI は `artifacts/architecture/u32/main-signal`。本体は `artifacts/architecture/u32/main/Release`。この音響変更後の回帰基準は `measurements/rd07/r32-{signal,grid}.json`。刷新前の基準も保持。
3. [A02](architecture/languages.md) 2,328実行の全出力が一致。主要処理で20%改善の候補0、[独立査読](architecture/languages-review.md)済み。[A03](architecture/capacity-result.md) 3,168実行、607万回の処理を比較。多数鍵保持で約9～11%短縮。96 kHz で再打鍵の期限超過が残る。A03 全10組の再集計は保存値と一致。A11（96 kHz 打鍵の開始位相と同一版の反復差）は artifacts/architecture/a03-review で計測中。次回は旧時刻を引き継がず最新のファイルとプロセスを確認。
4. B2 取得は `out/rd07/fill-b2.4.log` の追加22個で一時停止。残り50個。別名のログで継続し、整合性のみ検査する。未開封維持。MAPS 開発用予備聴取は j9 と j10 の両回答確定後に限って採点。最終判定には使わない。
5. [R25](rd07/polarization.md) の高音域の交絡を再測定。共通対照で対象外406件一致、統合保留。[R26](rd07/paired-pedal.md) と[独立査読](rd07/paired-pedal-review.md)、実験版4種の復元手順を保存。[R33a](rd07/frame.md) の共通打鍵は `measurements/rd07/r33a.json` に固定。次は R26 比較の再現を照合し、R33b/c の重み・減衰の分解。実験の再現は `research/reproduce.py`（[R32](rd07/trim.md)）。R34 の軸振動案は `artifacts/rd07/r34-ideas`。
6. [R31](rd07/first-block.md) の旧構成での比較は終了。初回の処理量が全18条件で減少。現行への[移植試験](rd07/attack-plan.md) に benchmarks/attack/replay.py を用意。A10 は artifacts/architecture/tail/A10/RESULT.md に計測完了、分割依存は両案で解消したが半踏みの超過増あり。未採用。A10b は artifacts/architecture/receiver-phase/phase.py と research/experiments/partition.py で再検証。
7. [R35a](rd07/material.md) は測定器で先頭の力が0になる衝突を誤判定し修正。新たな出力先 rigid2 で再測定予定。[R36](rd07/hereditary-plan.md) は公表された剛体衝突への対応。連続・離散の仕事の証明は紙上の独立検算あり。再接触の試験は別に行う。
8. 継続するスレッドの速度設定を Fast に変更。GPT 6.3 Astra 限定、精密な計時期間中は他の試験、ビルド、ダウンロードを重ねない。

## 以前の中断記録　2026-12-26 17:55 JST

ユーザーの移動に伴い作業を中断。ブランチは `research/atelier-acoustics-07`、直近の製品修正は `5c74228`。外部公開なし。サブエージェントは終了し、計測の予約時間も失効。再開後は同じ PC・同じ作業ツリーを使う。**アーキテクチャ刷新も実機との聴覚的同等性も未達**。研究・独立評価とも GPT 6.3 Astra のみを使用する。

## ここまで

- 開始版 `539016d`、刷新直前 `3d23db6`、構造分割 `e8249c8`、AVX2 最適化 `aaebd9c`。音源を C++20 ライブラリと C ABI 1 に分離。Python からメモリ上で直接測定し、従来の WAV 経路と1,156件で一致。[移行記録](architecture/migration.md)・[構造と波形検証](architecture/components.md)・[研究手順](architecture/research.md)。
- 刷新前後で76条件、9曲と全鍵4,928バッファーの出力が一致。R30 は64・88鍵のダンパー開放中の定常処理で約9〜12%短縮。96 kHz の88鍵同時再打鍵は期限超過が残る。[測定](rd07/widebank.md)。最新の全構成の再試験はこれから。
- [独立レビュー](architecture/independent-structure.md)で判明した非正規化数による誤離鍵を `c78b7cd`、末尾のペダル解放・時刻丸めによる MIDI 再読込失敗を `5c74228` で修正。各対象試験は Windows と Ubuntu で合格。修正後の全鍵4,928バッファーも一致。
- [B1](rd07/b1-result.md)の実機880音で後半の減衰は改善。強弱幅には課題が残る。[聴取](rd07/listen-maps.md)は予備段階。最終評価用の独立収録と必要な試行数を確保していない。

## 再開順

1. `git status --short --branch` と `git log -5 --oneline` を確認。未追跡を含む実験資産はそのまま保持。Windows の再生指示キューが補充時に32件を超え、曲を閉じた後に古い編集対象が残る件は再現済み。`artifacts/architecture/apps/review` の再現コードを使い修正、試験。host_test --queue-only は実装後にのみ CTest 登録。余韻終端のブロック分割依存も別に検討。
2. 刷新後の全ビルド、CTest、Python、SDK、波形再照合。A02 [C・C++・Rust](architecture/languages.md) 正式測定 → A03 `benchmarks/capacity` の a0p・a05・a08 比較 → R31 `artifacts/rd07/r31/resume.txt` の順で、他の負荷と重ねず新しい計測時間を確保する。A02 は予備照合684比較と試走132実行で出力一致。採否は未決。
3. [R32](rd07/trim-plan.md) は4鍵補正の撤廃で誤差増。3曲線の対数補間統合は B1 音量誤差が0.022 dB減。未採用。下記の結果から音域別基準、和音、ペダルを確認。R25・R26の比較記録をまとめる。B2 は[事前計画](rd07/bivib-upright.md)を守り、統合候補凍結まで解析・試聴しない。

`artifacts`、`out/rd07`、`build-rd-*` はローカル保存。Git の履歴だけでは全測定資産は復元できない。作業ツリーの掃除や上書きは行わない。

## 作業ファイルと再開コマンド

- R32 は `artifacts/rd07/r32/{validation,combined}.json`、同所の variants、`artifacts/experiments/R32-*/output`。field の開発・検証・B1、maps と paired の base・log の開発・検証は実行済み。後二者は集計前。開発選択は `7e64cb2`、採否を台帳に追記する。R25 は `build-rd-couple` と `build-rd-rad25`、R26 は `build-rd-pair26` と `artifacts/rd07/r26c`。現行版に未統合。
- パラメーター調査は `artifacts/architecture/coeff-2/catalog.json`、81分類・47量・全88鍵、試験9件。出典整理と報告書は未完。構造比較の `measurements/architecture/a08-main.json` は GUI 分割の追試と別の測定。docs/architecture.md の旧 CPU 検出説明を更新する。
- B2 の分割取得は `out/rd07/fill-b2.3.log` の当該実行87個目で停止。既取得分を再利用する。再接続後、他の精密計測と重ねず、下記の最初の2行を実行する。欠落一覧が空になってから最後の行で整合性だけを検査する。

~~~powershell
$py = 'build-rd-ref/env/Scripts/python.exe'
& $py -X utf8 -u build-rd-ref/fill.py upright | Tee-Object -FilePath out/rd07/fill-b2.4.log
& $py -X utf8 -u tools/bivib.py --instrument upright
~~~

Windows は `artifacts/architecture/a08-build` の Release、Ubuntu は `artifacts/architecture/linux-a08` と `artifacts/architecture/linux-env.sh`、Python は `artifacts/research-env/Scripts/python.exe`。比較対照は `artifacts/architecture/before` で固定。再開時に独立レビューを再招集し、新しい知見を反映する。
