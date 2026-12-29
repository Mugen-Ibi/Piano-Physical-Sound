# A05　音響モデルの境界と移行試験

2026-12-26 08:20 UTC。構造変更の基準は A06 の 8962d46（A07 の 002d694 と同じ engine ツリー 512c3622401f1cbe6f2cff9bf2d5278f242359e7）。既定の音響モデルは [A0](migration.md) と同じ。構成変更だけの結果、物理モデルの変更と実行性能をそれぞれ別の版で比較する。

## 判定の前提

[全鍵の対照](../../research/measurements/architecture/grid-a06.json)は4,928バッファー、68,080,320ステレオフレーム。[接触力の対照](../../research/measurements/architecture/contact-a06.json)は速度、反復、入力の違いを含む。

- 同じコンパイラー・オプション・CPU と同じ演算幅で、処理順、イベント処理、乱数、離散化も同じなら、出力の全バイト一致を求める。A03 の 76 条件、全9曲の WAV・MIDI に加えて、[全鍵の直接検査](../../research/benchmarks/engine_grid.py)で C ABI の浮動小数点出力を比較する。比較前後でスクリプト自体のハッシュも合わせる。
- 直接検査では MIDI 21〜108、各200 ms の中で最初の打鍵後に離鍵し、速度を128から引いた値で再打鍵する。サステイン・ソフトペダルの位置、離鍵後のレール移動、極弱と最強を含む7条件。44.1、48、88.2、96 kHz と SSE2、AVX2 を独立に扱う。各条件は同一の88鍵順で連結してハッシュを記録する。単音の長い後期、持続和音は従来の試験で補う。
- [接触の独立検査](../../research/tools/contactsolver.py)では力が働く時刻、打ち切り、力のトレース、別法で積分した結果も比較する。比較用の SSE2 と AVX2 の現行走行は 12条件、91,344イベント、42,067,349フレーム中3,339,430フレームで力が正。力の差は0。演算幅間の4本のバスの差エネルギー比は −128.43〜−116.76 dB。演算幅間の差と、同じ幅の変更前後の差を混同しない。
- 既存の不一致で合格にできないケースを除外しない。CPU 機能を利用できない場合は結果に表示する。移行実験で差が出れば原因を分離し、構造変更の段階ではまず元の計算を維持する。同時に比較している新しい物理モデルやパラメーターはこの対照に混ぜない。

## 代替案

| 案 | 判断の理由 |
|---|---|
| ファイル単位の移動だけ | A04 でビルドの分離を実証。巨大な Key::init、モデルの状態、呼出順の問題が残る |
| 発音中の各モードを仮想オブジェクト化 | 1標本内で繰り返す状態遷移が分散する。現在の列ごとの一括演算を保つ方が検証しやすい |
| 打弦や板を別のプロセス、GPU に分離 | サンプル単位の反力をブロックのやり取りにすると、接触解法と遅延が変わる。設計時の並列計算に用途を分ける |
| 初期化時の設計と補正を物理量ごとに分離し、演算時はまとめる | この方針で検証する。係数を作る段階で依存関係を明示する。発音中の状態は連続した領域に置き、演算幅を生成時に選ぶ |

~~~powershell
python research/benchmarks/engine_grid.py artifacts/build/Release/atelier_engine.dll artifacts/sweep.json --compare research/measurements/architecture/grid-a06.json
python research/tools/contactsolver.py --out artifacts/contact-sse --check --reference
python research/tools/contactsolver.py --out artifacts/contact-avx --check --avx --paired
~~~

最後の行は AVX2 を備えたマシン向け。A05 の後で意図して音響を変更した版は、対応する対照版と比較する。

## A05 の統合結果

[音源本体 e8249c8 の照合記録](../../research/measurements/architecture/a05.json)と[アプリ側 dd45ea7 の記録](apps.md)。音の変化を伴う実験は別途扱う。構造の変更だけでは強弱の問題、音響放射や実録音との差は解消しない。

| 試験 | 判定 | 調べた範囲 |
|---|---|---|
| 音源・単体・API・CLI | Windows 18/18、Ubuntu 15/15 | MSVC Release と WSL 上の GCC Release。Ubuntu は当初の音源のみの試験群 |
| 直接出力 | 全バイト一致 | 4,928 測定、68,080,320 ステレオフレーム。比較は同じ ISA の MSVC 同士 |
| A0 の出力 | 全バイト一致 | 76/76 バッファー、9/9 WAV と MIDI。測定区間の operator new は0回 |
| 打弦 | 全トレース一致 | [SSE2・AVX2 の記録](../../research/measurements/architecture/traces-a06.json)と12組の力、独立積分器の CSV、接触・引退時点 |
| 再打鍵 | CSV 3本一致 | A0 と A05 の48 kHz、R10 の2位相、通常・70 ms・再励振の重み。全位相への外挿はしない |
| Python | 223件合格 | CLI、DLL を指定。実録音へのアクセスを要さない自動試験 |

接触試験では実装と独立な倍精度の二分法、力の上限、離脱、反復回数、計測追加による変化を検査する。コンポーネント試験の初版では受動弦の自鍵応答をゼロと仮定し失敗。仕様を確認すると、共通・勾配から自鍵を引いた後、解像できないモードへ 0.385 倍を加える。試験用の同じ長駒の初期応答について、他鍵からの係数 1.18 に対する比を独立に検査した。物理モデルは変更していない。0.385 自体の実機に対する妥当性は未確定。

## 発音までの経路

~~~mermaid
flowchart TD
  host["外部ホスト / atelier_engine"] --> piano["Piano / Model"]
  cfg["Scale・Regulation・HammerDesign"] --> compile["Key::init"]
  compile --> state["Key 88個 / モード群と打撃状態"]
  piano --> pedals["Pedals / レール、ソステヌート"]
  piano --> events["打鍵・再打鍵・離鍵"]
  events --> state
  events --> mech["Action / Keybed / DamperReturn"]
  pedals --> lift["標本ごとのリフト量"]
  lift --> state
  lift --> receivers["Receivers / 88鍵×8モード"]
  lift --> mech
  state -->|自由予測とコンプライアンス| impact["solveContact"]
  impact -->|力| state
  state --> field["BridgeField / 自鍵、共通、勾配、衝撃"]
  field --> receivers
  state -->|左右、低音駒、長駒| spatial["Field / 響板・筐体・室内"]
  receivers --> spatial
  mech --> spatial
  spatial --> near["打鍵機構の近接音"]
  mech --> near
  near --> out["ゲイン、ヘッドルーム、制限、出力"]
~~~

| 所有者 | 入力・出力と境界 |
|---|---|
| [Piano::Model](../../engine/piano.cpp) | 1つの楽器を所有し、発音単位は最大64標本。外部イベントで分割される。入力と出力はホスト所有。処理用の配列はブロック内だけ有効。 |
| [鍵盤設計](../../engine/parameters/keyboard.h)・[規整](../../engine/parameters/regulation.h) | Hz、m、N、kg、cent で表した弦と音域の補間を用意。実機から同定済みと断定できない設計値を含む。 |
| [接触の係数](../../engine/parameters/felt.h)・[初速と高域](../../engine/parameters/touch.h) | 指令、ソフトペダル、明るさを同一打撃中の初速、ばね力、放射利得へ変換。圧縮の状態と係数を分離。 |
| [偏極、損失、負荷](../../engine/parameters/coupling.h)・[圧力への投影](../../engine/parameters/projection.h) | 振幅の減衰率は秒の逆数。偏極の配分は接触点変位・放射に共用する。出力色付けだけを変更しても接触を変えない。共通の駒負荷やモード幅を変えると両方が変わる。 |
| [主弦](../../engine/physics/strings.cpp) | 状態は ωq と速度、どちらも m/s。[隣接する倍音をまとめた配列](../../engine/physics/modes.h)の各レーンは別の部分音。接触と自由振動には同じ状態を使う。弦本数はテンプレートで決定。|
| [力の解法](../../engine/numerics/contact.h) | 予測・現在の圧縮量 m、コンプライアンス m/N、時間 s、フェルト係数を受けて N を返す。最大7反復。観測付きでも同じ式を通る。|
| [4鍵の同時解法](../../engine/numerics/contact4.h) | AVX2 で支持と弦数などの条件が合う4鍵をまとめる。反復終了は鍵ごと。単独の `Key::run` を通る R16 の観測と、[4鍵の検査](../../research/experiments/budget07/README.md)を併用する。|
| [縦振動](../../engine/physics/axial.h) | 横振動の幾何学的な歪みから和周波数を計算する一方向近似。張力変動の完全な相互作用を解いていない。 |
| [終端](../../engine/physics/termination.h)・[ペダル](../../engine/physics/pedal.h) | CC、押鍵、ラッチを受ける。実際のレール高さとペダル目標は区別する。主弦、受動弦、離鍵機構はそれぞれ落下の状態を持つ。共通の落下則とレール列を参照。 |
| [駒](../../engine/physics/bridge.h)・[受動弦](../../engine/physics/receivers.h) | 減衰と投影を分け、受動弦から能動弦への二重帰還を避けている。駒の相互アドミタンスの完全解ではない。 |
| [打鍵と機構](../../engine/physics/action.h)・[離鍵の伝達](../../engine/physics/returns.h) | 鍵床の着地、フェルトの帰還、ハンマーの近接音、枠の状態を所有。主弦の計算終了後も動作する。 |
| [音場](../../engine/acoustics/field.h)・[分布響板](../../engine/acoustics/plate.cpp)・[収音](../../engine/acoustics/pickup.h) | モード応答と別の響板畳み込みを合成。室内への送出後に近接音と出力処理。音場・マイクから弦への帰還はない。 |

新規コンポーネントに継承や実行時プラグインを導入していない。SSE2 と AVX2 は同じ式から別々にコンパイルする。ISA 固有のレーン型・内部実装は翻訳単位の外に出さない。[Strings](../../engine/physics/strings.h) の既存の仮想呼び出しはイベント・楽器ブロック単位に限定する。鍵、部分音、標本ごとのディスパッチを増やさなかった。準備後に末尾の部分音を動的に削る機能はない。

## 保存した出力を調べ直す

A0 の examples は [移行記録](migration.md) の手順で展開して改行を固定する。ここでは同じコンパイラーでビルドした版を対象にする。音響変更の入った新しい版には新たな対照が必要。

~~~powershell
$d = 'artifacts/equivalence'
cmake -S . -B artifacts/build -A x64 -DATELIER_BUILD_BENCHMARKS=ON -DATELIER_BUILD_APPS=ON
cmake --build artifacts/build --config Release --target atelier perf atelier_engine
python research/benchmarks/snapshot.py artifacts/build/Release "$d/signals" --scores artifacts/recovery/A0/source/examples --compare research/measurements/architecture/before-signal.json
python research/benchmarks/engine_grid.py artifacts/build/Release/atelier_engine.dll "$d/grid.json" --compare research/measurements/architecture/grid-a06.json
python research/tools/contactsolver.py --out "$d/trace" --check --reference
python research/tools/contactsolver.py --out "$d/paired" --check --paired --avx
python research/benchmarks/equivalence.py rerun "$d/signals" "$d/grid.json" "$d/trace/sse" "$d/paired/avx" "$d/proof.json"
~~~

[照合器](../../research/benchmarks/equivalence.py)は保持した全 WAV・MIDI・生のバッファーを再読し、直接波形の集計と接触試験の結果を含めて検査する。生の波形を保存しない全鍵試験は実行時のハッシュのみを照合する。重複する音声は Git に追加せず、集計のハッシュと再生成手順を残す。ソースのハッシュは engine 以下のファイル名と内容（LF）で計算したもの。過去のバイナリがそのソースから作られたことを証明する電子署名ではない。
