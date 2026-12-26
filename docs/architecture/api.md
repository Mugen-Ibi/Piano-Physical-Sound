# A06　単体音源の組み込み

[公開 C ヘッダー](../../engine/include/atelier/atelier.h)・[C++ ヘッダー](../../engine/include/atelier/piano.h)・[外部プロジェクト](../../tests/sdk)・[構成と復旧手順](migration.md)。

| CMake ターゲット | 提供する機能 | 利用側 |
|---|---|---|
| Atelier::Core | C++20 静的ライブラリ。piano::Piano と Params | 本体のアプリ、CPU モデルの測定器。コンパイラーと C++ ランタイムの整合が必要 |
| Atelier::Static | C ABI 1 を静的にリンク。Core と同じ状態・計算 | 組み込み。C でコンパイルし、リンクには C++ ランタイムを使う。CMake で ATELIER_STATIC を継承 |
| Atelier::Engine | atelier_engine.dll または libatelier_engine.so.1 | C11 のみのホスト、Python、FFI。データ所有権と関数名は ABI で固定 |

単独のソースは engine 以下で完結する。OS の音声・MIDI・ファイル API は不要。CPU は x86-64、整数の標本化周波数は 44,100〜96,000 Hz。CMake で ATELIER_BUILD_SHARED=OFF とする場合にも静的版は利用できる。MSVC の静的リンク時は Release で /MT、Debug で /MTd を合わせる。共有版は呼び出した側とメモリをやり取りする際に相手が確保した領域を解放しない。

~~~c
#include <atelier/atelier.h>
int chord(float *stereo) { /* caller provides 2048 float elements */
    atelier_engine *p = 0;
    atelier_config c = { sizeof c, ATELIER_ABI_VERSION, 48000, ATELIER_AUTO };
    if (atelier_abi_version() != ATELIER_ABI_VERSION) return ATELIER_ABI_MISMATCH;
    int status = atelier_create(&c, &p);
    if (status) return status;
    const atelier_event ev[] = {
        {0, ATELIER_CONTROL, 64, 65},
        {12, ATELIER_NOTE_ON, 48, 73},
        {12, ATELIER_NOTE_ON, 55, 66},
        {89, ATELIER_NOTE_ON, 64, 82}
    };
    status = atelier_process(p, stereo, 1024, ev, 4);
    atelier_destroy(p);
    return status;
}
~~~

上はオフラインの最小例。実時間再生では作成・周波数変更・破棄をオーディオスレッドの外で実施し、同一インスタンスの操作を直列化する。別インスタンスは並行実行できる。UI からの読み書きも同一ハンドルに直接並行して呼ばない。ホストがイベントの受け渡しと時刻変換を担当する。

## 契約

- バージョンはライブラリ自身の文字列と整数の ABI 世代を分けた。Windows は cdecl。文字列は静的な ASCII。整数は32ビット、時刻カウンターは64ビット符号なし、実数は IEEE 754 binary32。イベントは16バイトの固定長。レイアウト変更は ABI 世代を上げる。config、state、parameter_info は先頭の size に呼出側の sizeof を渡す。出力は既知の先頭部分だけを書き、実際に書いた構造体のサイズを返す。
- 構成時は CPU 自動選択、SSE2 固定、AVX2 固定のいずれか。使えない固定指定をエラーにする。自動選択は負荷に連動しない。AVX2 を選んでも受動弦に8フレーム未満の入力が来たときは同じ式を SSE で計算する。
- 入力イベントを offset の昇順に渡す。単位は今回の先頭を0とするフレーム数。等時刻は配列順。offset は frames 未満で、そのフレームの計算前に適用する。直ちに鳴らす note_on、note_off、control、set_parameter と同じ処理。1回の上限は 1,048,576 フレームと 4,096 イベント。長い録音では分割し、各回のオフセットを先頭から付け直す。大量の同時操作も受け付けるが、期限内完了は別途計測する。
- process は連続した左右交互の2チャンネル、2×frames 個の float を置き換える。既定でフェード、ディザーや量子化は加えない。イベント、ハンドル、出力は互いに重ならない有効な領域とする。長さが0の配列は NULL 可。C では所有権を移譲しない。動作中、入力配列を他のスレッドで変更しない。
- MIDI 鍵番号21〜108、整数ベロシティ0〜127、0は離鍵。明示的な離鍵の value は0。サステイン CC64、ソステヌート CC66、ソフト CC67、全消音 CC120、コントローラー初期化 CC121、全離鍵 CC123 の整数値0〜127に対応。C++ の stopCourse は研究専用で公開 C プロトコルに含めない。
- state の held_keys は押鍵数、latched_keys はソステヌート保持数。発音中の全振動体の数とは異なる。sustain は目標、rail は実際のレールの高さ、sostenuto と soft は制御値。いずれも 0〜1。frames、events は最後に明示的な reset か周波数変更に成功してからの累積値。CC120 もイベントに数える。
- reset は振動、ペダル、乱数、保持、フィルターと遅延状態を初期化し、現在の6つの制御値を維持する。sample_rate の変更は状態を引き継がず、同じ値を指定した場合も reset する。異なる周波数なら新しい状態を構築してから所有権を切り替える。確保失敗時は従来の音源を保持する。
- 戻り値0は成功。ヘッダーのエラー番号を atelier_error で文字列化できる。入力の検証をイベント実行・音声書き込みの前に完了する。検証エラーでは出力も内部状態も更新しない。呼出側はバッファー再生を止めるか無音にする。予期しない内部エラー時はインスタンスを作り直す。無効ポインターや解放後のアクセスは検出できない。

## 浮動小数点環境

ホストが非正規化数の入力をゼロとして扱う DAZ や、計算結果をゼロにする FTZ を有効にしていても、イベントの妥当性は受け取った binary32 のビット列から判定する。正負のゼロは同じ扱いとし、MIDI の最小正値は1。連続値の gain には正の非正規化数を指定でき、取得した目標値も同じビット列になる。DSP 内での極微小な寄与はホストの演算設定の影響を受け得る。

独立レビューで、DAZ 下の最小正値による打鍵が離鍵になり、同じバッチの先行イベントまで実行される問題を確認した。[回帰試験](../../tests/api_fp.cpp)は修正前の Windows の静的版・共有版で失敗し、修正後は Windows と Ubuntu で両方合格した。SSE2 と AVX2、DAZ と FTZ の全4組を使い、非整数、負の連続値、非有限値を与えた場合に状態・出力の両方が不変であることを調べる。通常の有限範囲内の指令、ABI のレイアウトと番号は変更していない。

## 制御値

[一元化した範囲](../../engine/parameters/controls.h)と atelier_describe_parameter で照会する。全て無次元で初期値1。C++ の setParams は範囲外を飽和し非有限値を既定に戻す。C ABI では不正な更新を拒む。

| ID | 名称 | 範囲 | 作用点 |
|---|---|---|---|
| 1 | gain | 0〜2 | 出力ゲイン。制限器の前で平滑化 |
| 2 | brightness | 0.5〜1.5 | 次の打弦からフェルトの応答に作用 |
| 3 | resonance | 0〜2 | 共鳴弦の放射を平滑に変える |
| 4 | room | 0〜2 | 室内からの戻り量 |
| 5 | dynamics | 0.6〜1.4 | 次の打鍵で指令値を写像する傾き |
| 6 | plate | 0〜1 | 事前に計算した板の放射経路 |

## 回帰試験

[ABI の C 試験](../../tests/api.c)を静的版と共有版で実行する。[音声の対照](../../tests/api_audio.cpp)ではネイティブ C++ と18イベントの同じ列を処理する。21・108鍵、同時操作、短時間の再打鍵、ペダル、離鍵、パラメーター変更を含む。各条件で全区間、1、7、32、127、192、1024 に分割し、それぞれの CPU 実装のネイティブ出力とのバイト一致を要求する。異なる SIMD 幅同士、異なるコンパイラー間の一致を要求する検査ではない。

Windows MSVC と Ubuntu GCC の各環境で、4周波数 × 2実装 × 7分割の56条件に合格。グローバルな C++ の new/delete を通常と拡張アラインメントで監視し、作成で検出できたことを確認してからイベント・合成・リセット中は0回。C の malloc を直接検出する検査や、OS の録音・再生バッファーを含む検査は行っていない。周波数を切り替える際に最初、2回目、6回目の確保を失敗させ、部分構築した領域の解放と従来の音源での再発音を確認した。
