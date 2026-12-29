# A10b・A10c・A10d 受動弦の停止判定と2鍵処理

固定した位相で受動弦を停止する方式と、AVX2 の2鍵処理の変更を検討した記録。A10b と A10d は基準コミットが違う。同じ実験内で比較する。

| 実験 | 基準 | 判定と限界 |
| --- | --- | --- |
| A10b / r1 | f32ccf6 | phase は clock36 の出力を維持。期限超過は base 1,979件、phase 2,005件。AVX2 の中央値悪化もあり採用保留。 |
| A10c / c1 | 3433956 | route は探索4条件のいずれも対 phase で5%を超える短縮に届かず、正式計測なし。 |
| A10d / d1 | 3433956 | direct は探索4条件すべてで短縮基準を通過。正式計測の AVX2 休止時24条件では対 phase の変化率中央値 −8.33%、対 base は +1.61%。全条件の期限超過は base 1,673件、direct 1,630件だが、11条件で新規超過。波形も base と43/160条件で異なり、採用判断は保留。 |

原版の [A10b ZIP](snapshot/r1-portable.zip) と [A10c・d ZIP](snapshot/c1-d1-portable.zip) に、事前計画、REPORT.md、手順、生成器、入力、照合ログ、集計表を収録。[phase の編集リスト](snapshot/phase.py.in) は ZIP 外の原本から追加した。ZIP は合計1,034,192バイト。内部の相対パス・改行・重複した照合用入力を保持し、同じ表を別途展開して登録していない。SHA-256 は変更検出用で署名はない。

## 検証手順

リポジトリ直下から実行する。Python の -O は使わない。以下のコマンドはコンパイル、モデル実行、音声再生、計時を行わない。

~~~powershell
python -B -X utf8 research/benchmarks/receiver/archive.py
python -B -X utf8 research/benchmarks/receiver/archive.py --sources
python -B -X utf8 research/benchmarks/receiver/archive.py --originals
~~~

- 引数なしは Python 標準ライブラリのみ。ZIP 全体と A10c・d の original-sha256.txt を照合し、波形比較ログ、保存表の超過合計、探索用の生サイクルから32条件ずつの中央値と選抜判定を検査する。正式計測の全コールは ZIP にない。
- --sources は Git 履歴、tar、NumPy、[A10 共通ソース](../tail/README.md)、[分割入力](../../measurements/architecture/partition-inputs.json) が必要。A10b・c は原版生成器の CMake 呼出直前で停止する。画面に cmake と表示されるのは原版のコマンド予告。A10d は c1 の3版と phase から、direct.py の specialized を用いてソース部分だけを生成する。3実験の各4版×42ファイル、ドライバー、差分、各160条件の inputs.json を照合した。phase.py.in からも phase.diff を再生成し一致を確認した。
- --originals は NumPy と元の artifacts/architecture/receiver-phase/lab/r1、receiver-c/c1、receiver-c/d1 の完全な作業領域が必要。ZIP 内の原本、各 identity、計測器、波形検査結果、事前選抜を確認する。元の集計スクリプトは複製して入出力先だけを変更する。生ログ、実行物、その他の原本は元の場所から読み、集計は毎回新しい artifacts/architecture/receiver-archive/audit-* に出力する。検査が失敗した場合も既存のディレクトリを再利用しない。
- 移設時は Windows x64、Python 3.13.14、NumPy 2.4.6 で --sources --originals を併用した。A10b・d とも事前16試行と正式2,560試行の出力ハッシュを照合。各1,001,472呼出の時刻差、サイクル差、イベント数から summary.csv 各1,728行、comparison.csv、misses.csv、audit.json、paired.csv、paired.json、さらに A10d の idle24.csv と idle24.json が元の全バイトと一致した。4版合計の超過数は A10b が7,922件、A10d が6,682件。
- 別途、元の A10b model-proof.json の168条件を r1 の照合ログと突き合わせた。生成前のモデルの start.json・finish.json、ソース、DLL、[検査スクリプト](../../experiments/partition.py)、分割入力と照合し、A10 の保存記録から golden.json・extra.json の内容も確認した。後者は次節の展開後に python -B -X utf8 artifacts/architecture/receiver-archive/lab/extract.py artifacts/architecture/tail で確認できる。

## 新規実験の準備

~~~powershell
python -B -X utf8 research/benchmarks/receiver/archive.py --stage
~~~

この操作は下表の場所に ZIP 直下の実験用ファイルと当時の文書だけを展開する。既存の同名ファイルがあれば同一性を確認し、相違時は停止する。過去の r1・c1・d1 は展開しない。--sources もこの準備を行い、専用の audit-* という名前で検証する。展開先の REPORT.md の相対リンクをたどる場合は、元 ZIP を別の閲覧用領域で開く。

| 実験 | 当時の README.md の $lab に代入する値 |
| --- | --- |
| A10b | artifacts/architecture/receiver-archive/lab |
| A10c・d | artifacts/architecture/receiver-archive |

再実験には Windows x64、AVX2、MSVC 19.52、Visual Studio 18 2026、CMake、Git、tar、NumPy を用いる。上記のパスに読み替え、原版手順の r2、c2、d2 は必ず未使用の名前にする。A10d は同じ再実験の c2 から生成する。各工程で終了コードを確認する。check.py と check_d.py は探索用の計時を含み、preflight も実測する。正式計測は選抜条件を満たし専用 CPU 枠を確保した場合に限る。移設時はこれらの実行、ネイティブ再ビルド、再計時を行っていない。

原本の約39 MBの正式生ログ、空計測、全超過一覧、ビルド領域、実行物、逆アセンブル原文は Git に含めていない。A10b の事前空計測ファイルには対応する事前固定ハッシュがなく、原本監査では件数・中央値を検査する。波形の全バイト、未記録の試行の有無、当時の時計自体の真正性や他機種の性能は検証できない。
