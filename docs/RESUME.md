# Atelier 再開メモ　2026-12-27 06:53 JST

**再開済み。** 同じブランチ `research/atelier-acoustics-07`。音源の最新基準は `28792b5`。アーキテクチャ、実機との聴覚的同等性はそれぞれ継続審査中。全作業と独立評価は GPT 6.3 Astra 限定。外部公開なし。既知の録音は最終判定に再利用しない。

1. Windows のキュー上限と画面の古い選択を修正。独立再検査、SDK、波形比較を [A08](architecture/migration.md) に記録。[研究ツール](architecture/research.md) に PCD 10区間と4試験の対比較を追加。[係数](architecture/parameters.md) 81分類・47量を記録。
2. [R32](rd07/trim.md) は4鍵の補正を存置、3曲線の対数統合を採用。Windows 24件、Ubuntu 20件、Python 239件が成功。候補と本体の全鍵4,928バッファーと MAPS 402件を照合。再生成済みの WAV と MIDI は `artifacts/architecture/u32/main-signal`。本体は `artifacts/architecture/u32/main/Release`。この音響変更後の回帰基準は `measurements/rd07/r32-{signal,grid}.json`。刷新前の基準も保持。
3. [A02](architecture/languages.md) 2,328実行の全出力が一致。主要処理で20%改善の候補0、[独立査読](architecture/languages-review.md)済み。[A03](architecture/capacity-result.md) 3,168実行、607万回の処理を比較。多数鍵保持で約9～11%短縮。96 kHz で再打鍵の期限超過が残る。R31 の正式計測を06:51 JSTから単独実行中（`artifacts/rd07/r31`）。CPU解放後に A10（`artifacts/architecture/tail/A10/PLAN.md`）。再開前の時刻指定は失効、現在の進捗・プロセスを確認。
4. B2 取得は `out/rd07/fill-b2.4.log` の追加22個で一時停止。残り50個。別名のログで継続し、整合性のみ検査する。未開封維持。MAPS 開発用予備聴取は j9 と j10 の両回答確定後に限って採点。最終判定には使わない。
5. [R25](rd07/polarization.md) の高音域の交絡を再測定。共通対照で対象外406件一致、統合保留。[R26](rd07/paired-pedal.md) と[独立査読](rd07/paired-pedal-review.md)、実験版4種の復元手順を保存。[R33a](rd07/frame.md) の共通打鍵は `measurements/rd07/r33a.json` に固定。次は R26 比較の再現を照合し、R33b/c の重み・減衰の分解。実験の再現は `research/reproduce.py`（[R32](rd07/trim.md)）。R34 の軸振動案は `artifacts/rd07/r34-ideas`。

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
