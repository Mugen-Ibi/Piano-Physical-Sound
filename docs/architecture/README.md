# 全体構成と保守

[刷新前の監査](audit.md)・[移行記録](migration.md)・[内部の状態と伝達](components.md)・[組み込み用 API](api.md)・[アプリ](apps.md)・[研究手順](research.md)

## 境界

0.5.0 から、[CUDA による響板設計](../plate.md) → [4経路の係数化](../../research/tools/bake_board.py) → [CPU での畳み込み](../acoustics/radiation.md) の順に処理する。最初の2段は楽器を設計し直すときだけ実行する。通常のビルドでは [board.inc](../../engine/acoustics/board.inc) をアプリに埋め込む。モデルと音響スレッドを分ける待ち行列は増やさない。

~~~text
演奏者 → Windows GUI / WinMM → 入力キュー ┐
GPT → .piano → 楽譜解析 → 秒単位イベント列 ├→ WASAPI スレッド → Piano → 出力
SMF → MIDI 解析 ──────────────┘
                      ├→ MIDI エンコーダー → SMF 0
                      ├→ 構造・表現検査 → JSON
                      └→ オフライン Piano → メーター / WAV
~~~

- [piano.h](../../engine/include/atelier/piano.h) が C++20 の音源境界、[atelier.h](../../engine/include/atelier/atelier.h) が C ABI 1 の契約。外部ホストが音声バッファーを供給する。単一インスタンスの所有者は常に1スレッドとし、構築時に88鍵と残響を用意する。音源に Windows SDK、音声デバイス、ファイルやネットワークへの依存はない。組み込みの範囲と単体ビルドの手順は [API 仕様](api.md) にまとめた。
- [score.h](../../applications/score/score.h) の Score は、拍・声部・記譜情報と、実時間用に並べ替えた Event を分離する。SMF に移すと声部名、元のゲートや意図は復元できないので、マスターは .piano で保管する。[score.md](../guide/score.md) を参照。
- [host.h](../../applications/windows/host.h) はイベント駆動の WASAPI ホスト。UI・MIDI・再生操作に別々の固定長キューを用意した。CLI の `play` は楽譜を借用し、破棄前にスレッドを停止する。GUI の `playSnapshot` は再生に渡した版を操作側が保持し、音声側が新たな再生指示の世代番号を通知してから古い版を解放する。音声側での参照カウント操作や楽譜のコピーはない。GUI は再生・保存と楽譜を共有中に編集する場合だけ楽譜を複製し、元のテキストは不変のまま共有する。WAV 書き出し用の Piano は演奏用と分ける。[機器制約と測定法](../guide/windows.md)も参照。
- [render.cpp](../../applications/renderer/render.cpp) は WAV と音響分析の共通処理。48 kHz、24 bit、ステレオに固定。イベント位置でブロックを切り、250 ms の終端フェードを含む 4 秒の余韻を確保する。差分乱数で三角分布ディザーを加えて量子化する。単音測定用 tone は指定時間で打ち切り、フェードと離鍵を入れない。実時間は機器のレート、鍵盤操作時刻、シーク直前の残響、ノイズの乱数位相で WAV と差が出る。
- [cli.cpp](../../applications/cli/cli.cpp) は呼び出しごとに終了する。アプリを起動していなくても検査・生成が可能。自然言語を処理するのはユーザーが既に利用している GPT 環境。モデルを更新しても楽器・音声処理の変更は不要。GPT 側に外部ツール実行機能が必要で、チャットのみの環境ではファイルを手渡しする。既存の作曲 Skill を読み込む処理、API キー、クラウドサービス、常駐サーバー、自己更新機構はない。

## ローカル連携と安全性

[Codex のローカルツール](https://developers.openai.com/blog/openai-for-developers-2025/)のようにプロセス実行権限がある環境では、コマンドと UTF-8 テキストで一通り操作できる。[MCP の stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) も選択肢だが、この用途でサーバー登録・プロトコル状態を維持する必要がなかった。TCP ポート、認証トークン、GUI への命令受信口を増やしていない。リモートからの自動操作には対応しない。

実行権限は Windows ログインユーザーの権限。CLI は起動したディレクトリを基準とし、外側の入出力、親参照、UNC、代替ストリーム、下位の再解析ポイント、既存の出力を拒否する。楽譜からスクリプト、パス参照、コマンドを実行しない。GUI では利用者が明示して選んだファイルにアクセスする。ライブ書き出しも CLI も新規作成が条件で、失敗時には今回の書込みを取り消すよう試みる。

これらのチェックは OS レベルの隔離ではない。起動側に任意シェル操作を許可すれば別のプロセスは制限できず、同一ユーザーが操作中にディレクトリを差し替える競合も完全には防げない。GPT に渡す作業領域は自分が管理する通常のローカルフォルダーに限定する。楽曲のタイトル・セクション名や解析結果内の文字列はデータとして扱う。長い出力では空き容量を確認する。1 時間のステレオ WAV は約 1.04 GB。

## 依存関係

| 対象 | 用途・条件 | 保守、安全性、代替 |
|---|---|---|
| Windows 11 / Windows SDK | Win32、Direct2D、DirectWrite、WASAPI、WinMM、COM、MMCSS、標準ダイアログ。Microsoft の OS・SDK ライセンス | 標準システム DLL を利用。OS と SDK の更新時にはデバイス一覧、再接続、実時間試験を行う。他 OS はホスト、UI、出力の作成処理を移植 |
| MSVC Build Tools / C++ ランタイム | コンパイラと /MT。Microsoft の Build Tools 利用条件・[ランタイムの再頒布条件](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files) | ビルド環境にインストール済みのツールを使用。有償の音響 SDK は不要。静的リンクなのでランタイムの修正時は再ビルド。clang-cl への変更は浮動小数点と性能の再測定が前提 |
| [CUDA Toolkit と NVIDIA ドライバー](https://docs.nvidia.com/cuda/eula/index.html) | 無償の開発基盤。NVIDIA の利用条件に従い、差分法・放射の自作カーネルのコンパイルと設計時の計算に使う | nvcc とドライバーの更新時には[固有モードと出力の検査](../plate.md)を再実行。汎用の4列の数値表に変換後は生成器を置換可能。CPU 版のビルド・演奏・配布に NVIDIA のバイナリは不要 |
| [PCD・Plath ほか](../reference-d.md) | 音響検証だけに使う録音と注釈。各配布元の条件に従う | 取得操作は任意。保存データを検査し、原録音と編集物は配布しない。別の同条件の録音と差し替え可能 |
| [CMake](https://cmake.org/licensing/) | BSD-3-Clause。生成、テスト、配置。ビルド時のみ | ネットワーク取得なし。MSBuild のプロジェクトを直接管理する構成に交換可能 |
| [Python](https://docs.python.org/3/license.html) | PSF License。任意の統合試験と測定用。実行本体には不要 | Python 3.10 以上。テストは標準ライブラリ中心、ディレクトリリンク試験のみ Windows 固有。外部評価環境へ交換可能 |
| [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) / [SciPy](https://github.com/scipy/scipy/blob/main/LICENSE.txt) | BSD-3-Clause を基本とする。実録音比較と試聴素材の準備用。アプリにはリンクしない | 取得・実行時には個別配布物の条件も確認。評価の FFT 等を別の実装に置換可能。本体の合成、作曲、検証、音響計測、再生に不要 |
| [Iowa MIS](https://theremin.music.uiowa.edu/MIS.html) | 比較用録音。公開元の利用条件に従う。サンプル音源への利用なし | 取得範囲の形式・ハッシュを確認。録音は Git と配布物から除外。再取得ができなくても比較 CSV と本体は独立 |
| Git / GitHub CLI / GitHub | 開発上の版管理と配布。GPL-2.0、MIT、GitHub サービス規約 | 本体から使用しない。ソース取得後のローカルビルドと演奏に GitHub は不要 |
| 既存の GPT 実行環境 | 自然言語の解釈と楽譜の制作・修正。使用環境の契約条件 | モデルを同梱せず、外部サービスへの API 呼出しを実装していない。利用中の環境の料金・回数制限・機密性は別途その環境に依存。オフラインでも作成済み楽譜・手弾き・検査・書出しは利用可能 |

有料 API・有料ライブラリ・有料音源、専用プラグイン、外部の作曲サービスは使用しない。既存の研究とソース公開例は参照用で、実装コードをコピーしていない。プロジェクト自体の公開ライセンスは設定していない。配布用バイナリは個人利用向けの未署名ビルド。

[別個体との照合](../second_piano.md)に限り、Alexander Holm の Yamaha C5 録音（CC BY 3.0）と SoundFile（BSD 3-Clause）、CFFI（MIT）、libsndfile（LGPL）を使用する。FLAC デコードは比較用で、同一 PCM を復元できる他のデコーダーと交換可能。録音、デコーダーや比較用の音声は配布ファイルに含めない。

## CPU ごとの処理

[主弦](../../engine/physics/strings.cpp)を SSE2 の4レーン、AVX2 の8レーンで別々にコンパイルする。[CPU 判定](../../engine/platform/cpu.cpp)は MSVC では CPUID、OSXSAVE と XGETBV を検査し、GCC では組み込みの CPU 機能判定を使う。自動選択は構築時。音源を別のサンプルレートに変更するときも、演算幅を保ちながら新しい状態を確保する。この処理は制御側で行う。

[ダンパー](../../engine/physics/strings.h)の状態と演算の順序は両経路で共有する。自由振動でダンパーと打撃由来の損失が厳密にゼロなら乗数1の処理を省ける。[受動弦の広幅実装](../../engine/physics/passive.cpp)は2鍵を束ねて処理する。[SIMD 比較](../../tests/simd.cpp)では演算幅による加算順序の違いを検査し、AVX2 を使えない CPU ではこの比較をスキップする。

## 保守時の留意点

1. 音源変更は基準の 48 kHz の単音、複数レートでの全鍵、同一の演奏データ、実機の順で検証する。曲の自然さや人の感じる遅延は別に記録する。
2. 記譜変更時はバージョン識別と互換性を検討する。テストには未知命令、同音再打鍵、極端なテンポ、ペダル、初稿と改訂版、SMF 0/1 を含める。
3. GUI とオーディオの境界には無制限キューを足さない。音源の切替・設定変更中も音響スレッドで確保やファイル入出力が発生しないようにする。
4. GUI を別環境へ移す場合は最初に装置列挙と出力を差し替え、次に MIDI、描画とファイル選択を移植する。現行の音源は x86-64 で動作する。別の CPU 系統では SIMD、浮動小数点の処理環境、機能判定、ビルド条件と試験を移植する。
