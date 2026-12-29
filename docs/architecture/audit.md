# A01　Atelier 移行前の技術監査

[移行基準 A0](migration.md)を対象とする。2026-12-26 07:42 UTC の作業フォルダー容量は進行中の測定、別ビルド、ローカル参照音を含む。[静的な数値とローカル集計](../../research/measurements/architecture/before.json)・[計数器](../../research/framework/audit.py)・[比較用の音声署名](../../research/measurements/architecture/before-signal.json)。

## 境界と依存

A0 のビルド時の矢印は利用側から依存先へ向けた。破線はオフラインの生成。従来も model と host には別のリンク単位があり、単体検査でデバイスは不要だった。

~~~mermaid
flowchart LR
  desktop["Piano / Direct2D"] --> host["host / WASAPI, WinMM"]
  cli["atelier / CLI"] --> host
  host --> rep["repertoire / score + render"]
  rep --> model["model / piano + radiation + SSE strings"]
  model --> wide["wide_strings / AVX2 strings + passive"]
  model --> win["Windows processor feature query"]
  rep --> files["Windows file APIs"]
  model --> matrix["board.inc"]
  bake["plate.cu + bake_board.py"] -.-> matrix
  py["Python measurements"] --> cli
  py --> wav["WAV and local references"]
~~~

~~~mermaid
flowchart LR
  input["Note / CC / Params"] --> voice["Key / hammer + active strings"]
  input --> action["Rail + pedals + key bed"]
  voice --> force["BridgeField / local, common, contrast, contact"]
  force --> passive["Unstruck courses"]
  action --> passive
  action --> voice
  voice --> body["Local board + source field"]
  passive --> body
  voice --> plate["Two-input radiation"]
  passive --> plate
  body --> mix["Case / near field / stereo / room"]
  action --> mix
  plate --> mix
  mix --> out["DC rejection, gain, output limit"]
~~~

信号図は大まかな経路を表す。直流除去は室内残響の前で、高音の打撃の一部はその後に加わる。受動バンクから発音弦への逆向きの力は現在ない。個々のユニゾンの結合・打弦中のハンマーへの反力とは別の問題である。

| A0 の箇所 | 規模 | 分割の理由 |
|---|---:|---|
| src/strings.cpp | 1155行、分岐等169、数値1411 | 1個の Key::init に幾何、減衰、連成、補正、駒の放射が集まり、同じファイルに SIMD、縦振動、接触根、打撃の再配分、ブロック処理が同居する。 |
| src/piano.cpp | 919行、分岐等119、数値755 | 発音の入出力と、機構・受動弦・板・音場の所有や更新順が混在する。CPU 選択に Windows.h、レーンアクセスに MSVC 固有のメンバーを使う。 |
| src/app.cpp | 1593行、分岐等504 | 描画、編集、デバイス操作、入力が単一のウィンドウに集中。音源単体に描画を持ち込まない。 |
| src/score.cpp | 1386行、分岐等394 | テキスト記譜と MIDI、テンポ、書出し、声部・和声分析で理由の異なる変更が集中する。 |
| src/host.cpp | 687行、分岐等153 | 循環キュー、WASAPI、UI・楽譜・MIDI の保持状態、再生とエラー処理をまとめる。ホストと音源で時間軸と所有者を明示する必要がある。 |

行数はコメントを含む。分岐等は if、for、while、case、catch、三項式と論理演算子のおよその字句数。数値は数値リテラルの出現数で、独立な調整パラメーター数ではない。マクロ展開なしの簡易走査。MSVC 形式の SIMD レーン参照は strings.cpp と piano.cpp で31か所。コンパイル時分岐の両側も含む。

## 研究と配布

Git に488ファイル、15,453,359バイト。うち測定値249ファイル、12,485,164バイト。tools 以下の Python は14,631行。5行以上の関数で別ファイルにまったく同じ構文木の本体があるのは aftersound と impact の main の1組。より大きい負債は、目的が似た処理に別の前提が暗黙に入ることにある。例として field_study は左右別、ピークの12%、既定の全帯域窓、paired_pedal はモノ、6%、異なる時間窓を使う。共通化の際は各条件を明示的に引き渡す。後者は A0 の後に追加する計測器。

| tools の静的検索 | ファイル数 | 出現数 |
|---|---:|---:|
| 外部起動 | 23 | 30 |
| 一時ファイル・ディレクトリ | 14 | 14 |
| WAV 等の入力 | 34 | 46 |
| FFT と周波数軸 | 28 | 57 |
| 対数レベル | 31 | 46 |

単純検索のため、全起動が単音用という意味はない。実際に field_study のデータ経路には打鍵ごとの子プロセス、24 bit へのディザー、ファイル書出しと再読込がある。基準の測定はこの経路を保つ。探索段階にメモリ内での連続レンダリングを追加し、両経路の時間と数値差を別々に測る。

ローカルは .git を除いて210,552ファイル、206.90 GB中、音声の拡張子で集計すると177.89 GB。リンク追跡なし、読取エラー0。47個の build 接頭辞のあるフォルダーを検出。out に71.19 GB、build-grand に28.65 GB、build-rd-ref に19.74 GB。論理ファイルサイズの和であり重複ファイルやハードリンクを除いた占有量ではない。参照元、音声の識別子、復旧点の記録が異なるので、容量だけで整理対象を決めない。従来の CMake は利用者向けの配置先にも src、tests、measurements をまとめてコピーし、tools は手動の列挙から研究07の追加分が抜けていた。

## A03　移行基準の短い計測

Windows x64、Ryzen 7 260、Visual Studio 18、MSVC 14.52.37025、Release。Git から別フォルダーに展開して構成し、CTest 14/14、112.11秒。76条件の float32 バッファー38,180,928バイトと、全9曲・計38,141,103フレームの48 kHz 24 bitステレオ WAV、対応 MIDI のハッシュを保存した。バイナリにはリンク時刻等も入るため別ビルドの EXE のハッシュ一致は判定対象にしない。

| kHz・64フレーム | 負荷 | 平常平均 µs | 平常 p99 µs | 初回 µs | 全期間最大 µs | 超過 |
|---|---|---:|---:|---:|---:|---:|
| 48 | 1鍵 | 22.6 | 55.9 | 43.3 | 75.5 | 0/563 |
| 48 | 8鍵の打鍵・ペダル操作 | 70.3 | 144.5 | 48.6 | 161.3 | 0/563 |
| 48 | 32鍵、全踏み | 125.7 | 213.2 | 343.0 | 343.0 | 0/563 |
| 48 | 88鍵 | 307.2 | 500.0 | 1245.5 | 1245.5 | 0/563 |
| 96 | 88鍵 | 359.3 | 593.6 | 892.5 | 1669.8 | 5/1125 |

[比較プログラム](../../research/benchmarks/snapshot.py) は各0.75秒以上を1回ずつ測る。平常区間は最初の0.3秒を除く。実験中の他負荷もあり、期限保証や設計変更の優劣を判定するための単独データにはしない。C++ new の捕捉は各再生経路で0。スレッド外、直接 malloc、OS 内部まで検査したとはいえない。

同じ48 kHz の弦だけの32鍵では SSE 平均135.1 µs、AVX2 91.3 µs。響板単体は平均5.9 µsでも1024フレーム境界の更新では平均112,562 cycles、その他は14,868 cycles。打鍵直後は接触解法を含み、発音数が増えると弦の回転とメモリ負荷が増える。多数鍵では弦、少数鍵の最大遅延では一部の畳み込みと瞬間的な打鍵を優先する。[R12](../rd07/performance.md)と[R24](../rd07/receiver-perf.md)の知見は基準が異なり、数値を転用しない。

## 再実行

[復旧手順](migration.md)で A0 を展開・ビルドした後、現行のリポジトリ直下から実行。ディスク統計は撮影した時点の状態で変動する。基準の変更は音響・構造の差の検証が完了するまで禁止する。

~~~powershell
cmake --build "$d/bin" --config Release -j 2 --target perf
python research/framework/audit.py 3d23db6 "$d/audit.json" --local
python research/benchmarks/snapshot.py "$d/bin/Release" "$d/signal" --scores "$d/source/examples" --compare research/measurements/architecture/before-signal.json
~~~
