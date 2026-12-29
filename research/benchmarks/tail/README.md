# A10 再現手順

[実験報告](../../../docs/architecture/tail.md)・[集計](../../measurements/architecture/tail.json)・[測定前の計画](snapshot/A10/PLAN.md)

### ファイルの由来

- snapshot 以下は実験で保存したファイルの原文。Python、C++、CMake の原文には .in を付加した。snapshot-sha256.json のキーは当時のファイル名。snapshot/A10/lock.json は正式測定に入る前の固定情報で、A10 の入力列と DLL の SHA-256 を含む。監査用や初期実験用のスクリプトで事前ロック外のものは、事後保存した原文のハッシュとして区別する。
- replay.py、collect.py、この README、Git 属性、集計用 JSON と報告書は引き渡し時に追加した。replay.py は原文を新規作業ディレクトリにコピーし、可変のリポジトリの場所、現行の作業ツリーを見ない差分検査、選択した論理 CPU の監査用に restore-local.py、verify-local.py、audit-local.py を作る。再実験の lock はローカル用で、当時の lock は original-lock.json に別置きする。計時ループ、音源の式、事前に固定した入力・版順は変更しない。
- 対象は Git オブジェクト f32ccf6de9d8c4d16df9b05492e1e71bb0553101 の engine 42ファイル。A0用の別のソースツリーや製品の現在の実装、実録音、配布用アプリには依存しない。浅いクローン等で対象コミットがない場合は履歴のある作業コピーを --root に指定する。保存した差分を現行の製品ツリーに適用しない。

### 環境

Windows x64、AVX2対応CPU。測定時は Windows 11、Ryzen 7 260、MSVC 19.52.37032 / Visual Studio 18 2026、CMake 4.5.2、NumPy 2.4.6。Git、tar、CMake、Visual Studio C++ x64 ツールを用意する。Python 3.11 以上と NumPy を利用し、最適化オプション -O を無効にする。計測用のカウンタは Windows API を使用。別 OS や別コンパイラーでのバイト一致は確認していない。

以下はリポジトリ直下からの例。各行が正常終了することを確認してから次へ進める。新しい実験では未使用の作業名を選ぶ。既存の実験ディレクトリを上書きしない。複数の再現処理を同じ作業領域で並行実行しない。

~~~powershell
$py = 'python'
$tool = 'research/benchmarks/tail/replay.py'
$work = 'artifacts/architecture/tail-replay-01'
& $py $tool sources
& $py $tool prepare --work $work
& $py $tool build --work $work
~~~

sources は保存した原文の整合性のみを照合する。prepare は Git アーカイブの展開、保存した3差分のコンテキストとハンクの検証、160条件の位置検査を行う。build は base、off、clock36、sample36 の差分を build.py の source 関数から再生成し、保存した差分に一致することを確認する。CMake Release で4 DLLとネイティブ呼出用 DLL を作り、入力と版順を照合する。出力パスやビルド時刻が違えば DLL のバイト列も変わり得る。

### 分割検証

~~~powershell
& $py $tool partitions --work $work
~~~

追加の閾値違いと計装用 DLL は作業ディレクトリ内で生成。matrix、長い保持・ペダル・全鍵、再打鍵、閾値、低振幅での浮動小数点検査、補足分割を再実行する。結果は作業ディレクトリ直下の各種 JSON、JSONL、bin と hashes.json。重要な入口は matrix-summary.json、extended-summary.json、supplement-*.jsonl、late.jsonl、peak.json。先行の非専有時間の参考値は正式 A10 と異なるため、この手順では timing.py を実行しない。

### 正式比較の再実験

再実験用の独立した時間帯に限って実施する。デバイス出力は行わない。測定時は論理CPU 2を使用した。利用可能な単一グループ内の論理CPUを指定し、事前検査と正式測定で同じ番号を使う。

~~~powershell
& $py $tool preflight --work $work --cpu 2
& $py $tool formal --work $work --cpu 2
& $py $tool report --work $work
~~~

preflight は元の smoke を走らせ、通常 C ABI 経路とネイティブ計測経路の波形を照合する。formal は同一入力・版で4周の出力が一致しなければ停止する。report は新しい作業ディレクトリの A10/formal に下記を生成する。

- summary.csv は全コール、イベントあり、イベントなしの各絶対値。id は標本化周波数、1=SSE2／2=AVX2、長さ、位相、入力名をハイフンで結合。
- comparison.csv は同じ id の base に対する変化率（%）。pair_ は対応周の変化率の中央値。misses.csv は期限超過の周とコール位置、audit.json は独立再集計。raw.jsonl の times は順に QPC ticks、スレッドサイクル、イベント数。
- CPU固定は他のOS処理を排除しない。小差をそのまま性能改善と解釈しない。時刻計測の前提と停止条件は snapshot/A10/PLAN.md を参照。

### 当時の集計の照合

collect.py はローカルに保持した当時の実験ディレクトリを読み、指定した新しいファイルに集計を再構成する。引き渡したファイルだけで当時の生計時の再監査はできない。実験ディレクトリには保存した DLL、原文、A10/formal、A10/preflight、hashes.json、各波形試験の集計・ログが必要。後日再ビルドした別のディレクトリは当時のハッシュに一致しない。

~~~powershell
& $py research/benchmarks/tail/collect.py artifacts/architecture/tail artifacts/architecture/tail-a10-recheck.json
Get-FileHash -Algorithm SHA256 research/measurements/architecture/tail.json, artifacts/architecture/tail-a10-recheck.json
~~~

改行の変換でファイルのハッシュが異なる場合は JSON を読み込んで内容を比較する。集計用スクリプトは入力ディレクトリを変更しない。
