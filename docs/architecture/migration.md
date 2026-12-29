# Atelier　音源の独立化と研究環境の移行

2026-12-26 07:40 UTC、[音響研究07](../rd07/plan.md)に追加。最終目標は新しい録音群に対する GPT 6.3 Astra の聴覚的な識別能力が[事前規定の範囲](../rd07/eartrial.md)にあること。音響、再現性、実用性、独立審査をすべて必要とする。以下の刷新の成否は別に管理する。学習済みモデル、実録音の再生、ファイル入力に依存する合成は行わない。評価音声へのアクセスは各凍結規則を継承する。

## A00　復旧点

| 項目 | 固定値 |
|---|---|
| 開始時の版 | 539016d、v0.6.0 |
| 最初の外部検証に使った版 F1 | c7eb5db、[結果](../rd07/b1-result.md) |
| 構造変更の基準 A0 | 3d23db6335c78e36b7970b272bfe7355a397a8d8、ローカルブランチ research/atelier-before-architecture |
| A0 の src ツリー | cc5e221f02f98a52dac793fc25bda3a645a17324、最後の音源実装変更は d2d21c0 |
| 保管した A0 の CLI | out/rd07/voicing20.exe、SHA-256 649226222d10555c5ec39987e3efb5a924c0a17a467e8c95356dd3059cfb2727 |
| A0 の展開元 | git archive --format=tar、SHA-256 3f5acd53d2587572c3c4002d77051595ea3703ef887d0a437594eca72ebb9b58 |

開始基準と A0 の間には物理・音響変更と CPU 最適化がある。A0 は 14/14 CTest。構造移行中は A0 に音響パッチを混ぜない。Windows x64 Release、同じコンパイラーと命令セットで、同じイベント・バッファー境界の float32 出力と書き出した PCM の**全サンプル一致**を目標とする。差が出れば調査し、安易に閾値を広げない。新しいプラットフォーム間での数値差、最適化による差、音響設計の意図した変更は別々に報告する。

復元は作業ツリーの外から上書きせず、リポジトリ内の新しい空ディレクトリに展開して行う。ローカルの実録音、既存の配布物、保存済み測定は消去しない。過去の試作のパッチは記録ごとに基準のコミットが異なる。

~~~powershell
$d = 'artifacts/recovery/A0'
if (Test-Path -LiteralPath $d) { throw 'Select a new folder' }
New-Item -ItemType Directory -Path "$d/source" | Out-Null
git archive --format=tar --output="$d/source.tar" 3d23db6335c78e36b7970b272bfe7355a397a8d8
tar.exe -xf "$d/source.tar" -C "$d/source"
cmake -S "$d/source" -B "$d/bin" -A x64
cmake --build "$d/bin" --config Release -j 4
ctest --test-dir "$d/bin" -C Release --output-on-failure
~~~

## 既存研究の扱い

- R23 の巻線高次案は高負荷、後期に反例があり保留。R29 は B1 末尾を用いる事後の感度分析。元の成績は維持する。
- R25 は弦の偏極結合と有効長、R26 は同一鍵ペダル差・低い構造振動、R27 は高音機構と短い連打、R28 は指令とレットオフ、R30 は多数の発音時の SIMD 最適化。各自の基準、試作、陰性結果、比較波形のハッシュを保管する。移植時は新しい境界に対する対照を再度走らせる。
- B1 は反復用。B2 は配布ファイルの分割取得・整合性検査まで。新候補の凍結までは音響分析を禁止する。MAPS の予約群も未開封を維持。上記のどの開発比較も本試験の試行には数えない。

## 実行単位と判定

| ID | 作業 | 必要な確認 |
|---|---|---|
| A01 | 依存、複雑性、重複、資産、実行時間の監査 | 再実行できる計数、実測と推定の区別、旧構成図 |
| A02 | 同一カーネルの C、C++、Rust、別ツールチェーン | 事前の精度条件、単体と組込み、変動と導入コスト、独立レビュー |
| A03 | 参照波形、イベント、長時間・過負荷試験 | 共通の入力、CPU・メモリ、期限超過、末尾分位点 |
| A04 | ビルドと資産を分けて独立ライブラリ化 | 既存アプリの維持、OS 境界、SDK の外部消費、移植試験 |
| A05 | 弦、接触、駒、放射、機構と補正の責務分離 | 状態・単位・出典・制約の明示、個別検査、A0 と照合 |
| A06 | C ABI とイベント処理 | C からの動的・静的利用、境界、失敗時の状態、実時間経路 |
| A07 | 共通研究環境 | メモリ内合成、分割・照合、実験台帳、旧評価・製品出力との一致 |
| A08 | 音響・最適化の段階的な移植、感度分析 | 個別差分、対照、負荷、副作用、撤退条件 |
| A09 | 統合、配布、回帰、独立監査 | 新構成図、負荷の適用範囲、残課題、復元・利用・再現手順 |

この表は作業範囲であり合格記録ではない。音響設計の進捗と区別し、実行した内容をリンクで追記する。技術選定では言語変更のためだけの移行を避け、同等条件で主要処理の20%以上の安定した改善を性能投資の判断材料とする。負荷に応じた無断の低品質化は禁止する。

## A04　ライブラリと実行環境の分離

[照合記録](../../research/measurements/architecture/library.json)。A0 に対する構造変更だけを含む段階。物理式の変更はない。C++20 と CMake 3.24 以上、64ビットの x86、SSE2 を下限とする。AVX2 対応時は CPU と OS の拡張レジスター対応を確認し、初期化時に命令セットを選ぶ。CPU 判定とレーン操作を engine/platform にまとめた。MSVC 固有の SIMD メンバーを使う分岐はヘルパー内だけ。GCC のビルドは積和の縮約を無効化する。ARM と32ビットは未対応。

| 旧配置 | 現在の責務 |
|---|---|
| src/piano.h、piano.cpp | engine/include/atelier と engine。演奏イベント、状態の所有、合成 |
| src/strings、passive | engine/physics。打弦、弦と受動弦 |
| src/radiation、board.inc、room.h | engine/acoustics。板の放射、聴取位置、空間 |
| src/plate.cu | research/soundboard。設計時のみ。既存の係数ファイルの由来を示すコメントとハッシュを保存 |
| src/app、host、cli、score、render | applications/desktop、windows、cli、score、renderer |
| tests/performance、fastaction、receiver_perf | benchmarks。receiver_perf は R24 用で、旧実装の計測用コピーにだけ挿入 |

リンクは新配置に変更した。旧実験のコード片や当時のコマンドは記録として維持する。ソースを書き換える R21・R24 の実験は必ず各報告書の時点のアーカイブを別に展開して実行する。R16 の接触力の計測器は新配置と旧 --source の両方で実行。6つの標準ケース、別途 RK4 で積分した結果と集計を含む8ファイルが一致した。

~~~powershell
cmake -S engine -B artifacts/core -A x64
cmake --build artifacts/core --config Release -j 3
cmake --install artifacts/core --config Release --component SDK --prefix artifacts/sdk
cmake -S tests/sdk -B artifacts/client -A x64 "-DCMAKE_PREFIX_PATH=$((Resolve-Path artifacts/sdk).Path)"
cmake --build artifacts/client --config Release -j 2
ctest --test-dir artifacts/client -C Release --output-on-failure
python -X utf8 research/tools/contactsolver.py --out artifacts/contact --check --reference
~~~

Windows の A04 全体ビルドで CTest 14/14。インストール済みのライブラリを別プロジェクトからリンクし発音を確認。Python の *_analysis.py は実行時のツリーで207/207。進行中の研究の試験も含むので、総数の固定はしない。厳密比較では手元の prism.piano の改行が CRLF、A0 の Git アーカイブは LF で、入力ハッシュだけが違い一度失敗した。楽譜・比較器は変えず、A0 の examples を --scores で指定した。入力、全9曲の WAV と MIDI、76条件の全38,180,928バイトが一致。測った範囲内で new の呼び出し0。経過時間の値は他の研究プロセスの影響を受けるため速度比較には使わない。

Ubuntu 26.04 上の WSL、GCC 15.2.0 と Ninja でもアプリを除く Release 構成をビルドし CTest 11/11。room 試験の標準出力をバイナリに切り替える処理を Windows に限定した。別コンパイラー間のビット一致や Linux のデバイス再生までは確認していない。通常の Linux 開発環境での手順は以下。

~~~sh
cmake -S . -B artifacts/linux -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build artifacts/linux -j 3
ctest --test-dir artifacts/linux --output-on-failure
~~~

## A06　公開インターフェース

[API の契約と実行例](api.md)・[照合結果](../../research/measurements/architecture/api.json)。物理コンポーネントの分割に先立ち、外部から参照できる波形対照と再利用可能な計測経路を確保した。A05 の前後はこの API と A03 の両方で測る。Windows の A06 ビルドで17試験に合格。ソース、パラメーター、出力の既定値は A04 と同じ物理モデル。A0 の入力で再度76条件と全曲を厳密照合し一致した。

## A07　研究用のメモリ経路

[実験方法と結果](research.md)。既存の評価処理と製品の WAV 経路を残し、3系列でメモリ上の合成と共通の台帳を使用。各系列の開発・反復検証の両方で照合した。容量試験の任意ターゲット capacity を benchmarks に追加した。[事前の独立査読](method-review.md)は設計時点を対象にし、本計測の結論とは分ける。

## A05・A08　構造移行、演算の最適化、アプリの分割

| ローカル版 | 差分 | 検証 |
|---|---|---|
| e8249c8 | [音源の責務を分離](components.md) | [構造変更の単独試験](../../research/measurements/architecture/a05.json) |
| dd45ea7 / b5df9d8 | [記譜、再生制御、アプリの描画](apps.md)を分離 | [操作・描画の検証](../../research/measurements/architecture/apps.json) |
| aaebd9c | [R30 の広幅経路](../rd07/widebank.md) | [R30 の対照](../../research/measurements/architecture/a08-r30.json)と[本体の波形](../../research/measurements/architecture/a08-main.json)。当初の本体の Windows 20件には後の layout は含まれない |
| c78b7cd / 5c74228 | [DAZ 下の入力分類](api.md)、末尾ペダルと MIDI 量子化後の上限を修正 | [独立レビュー](independent-structure.md)後に両 OS で対象試験を再実行 |
| f32ccf6 | 中断点からクリーンなソースを再展開 | [A08-u0](../../research/measurements/architecture/a08-u0.json) は同じ入力・演算幅で A0、A06 と一致。Windows 23件、Ubuntu 20件で失敗なし |

A08-u0 は 2026-12-26 20:50 UTC に git archive で f32ccf6 を新しいディレクトリに展開した。ソース tar の SHA-256 は 97abfd1a7cc45531842feee0664f19fc7d9ee77463a09d09d764e85163af511a。Win64 の MSVC Release と WSL 上の Ubuntu の GCC Release でビルドした。各 OS のインストール済み SDK に対して外部プロジェクトから C++、C 静的リンク、C 動的リンクの3件と、C コンパイラーのみの動的リンク1件を再実行し合格。実機上の音声供給やレイテンシーは測定していない。

## A09　演奏への拡張

[測定経路と照合](research.md)を実機への注釈に拡張した。記録は c83b30b。比較の前後とも同じ PCD の録音を使い、旧版の holdout を既知の反復用とした。

## A08 追試　Windows の指示キューと操作対象

9fe6d13 の[修正と繰り返し試験](apps.md)後、記録を含む d2ece2d を別の空の作業場所に展開。Windows Release の CTest は追加した host_queue を含む24件に合格し、[A08-u1](../../research/measurements/architecture/a08-u1.json)で76条件の浮動小数点出力と9曲の WAV・MIDI を再照合した。f32ccf6 と d2ece2d の engine ツリーに差はない。A08-u0 の接触力測定と全鍵試験は新たに実行した数に加えていない。
