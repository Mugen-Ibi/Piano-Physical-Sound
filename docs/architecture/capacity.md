# A03　エンジン全体の処理時間と容量

2026-12-26 の[事前計画](capacity-plan.md)と[正式測定の結果](capacity-result.md)。以下は個別の実行方法と測定範囲。

[移行計画](migration.md)の追加試験。Windows x64、MSVC Release。1スレッドで既定の音響設定を最後まで維持し、待ち時間を挟まずに合成する。WASAPI、GUI、実機の発音遅延、音切れ、温度の測定は含まない。通常優先度、CPU固定なし。周波数、電力、OS の設定は変更しない。

## 再実行

リポジトリ直下で Python 3.10 以上、CMake 3.24 以上、Git と tar.exe を使う。各名前は artifacts/architecture/capacity 内の**未使用のフォルダー名**を指定する。途中で停止した結果も上書きしない。

~~~powershell
$b = "research/benchmarks/capacity"
python -B "$b/test_capacity.py"
python -B "$b/build.py" 3d23db6 a0
python -B "$b/build.py" 8962d46 a6
python -B "$b/run.py" daily daily-avx a0 a6 --repeats 12
python -B "$b/verify.py" artifacts/architecture/capacity/daily-avx
~~~

日常の確認だけなら daily の既定値は2対。包括試験と補助対照は次のとおり。

~~~powershell
python -B "$b/build.py" ede6633 a4
python -B "$b/build.py" 3d23db6 a0s2 --a0-sse
python -B "$b/run.py" compat compat-avx a0 a4 a6 --repeats 1
python -B "$b/run.py" compat compat-sse a0s2 a6 --backend sse2 --repeats 1
python -B "$b/run.py" grid grid-avx a0 a6 --repeats 6
python -B "$b/run.py" long long-avx a0 a6 --repeats 4
python -B "$b/run.py" cache cache-avx a0 a6 --repeats 6
python -B "$b/run.py" daily daily-sse a0s2 a6 --backend sse2 --repeats 6
python -B "$b/run.py" grid grid-sse a0s2 a6 --backend sse2 --repeats 2
~~~

[ビルド](../../research/benchmarks/capacity/build.py)は git archive のツリーを別々に構成。同じ外付けの [C++ 計測器](../../research/benchmarks/capacity/capacity.cpp) から Piano を呼ぶ。A0 と A04 は当該版と同じ CPU 判定を照合。A0 の SSE2 固定時だけ展開先の src/piano.cpp で AVX2 照会の真偽式を false に置換する。差分と置換後のハッシュを記録。A06 以降は公開 API で SIMD 幅を指定し、診断値で確認する。指定と合わなければ終了コード77。A06 以降の比較版は新しい名前でビルドし、run.py の末尾に追加できる。異なる幅間の同一性は要求しない。

## 入力と検査

- [シナリオ](../../research/benchmarks/capacity/cases.py)の compat は [旧スナップショット](../../research/measurements/architecture/before-signal.json) から全エンジン48条件を再現。AVX2 の場合は保存済み SHA-256 と照合。既存の弦・響板単体とファイル出力試験は [監査](audit.md) の経路を維持する。
- daily は無打鍵から88鍵まで10条件。無入力対照は48 kHz・64フレームと96 kHz・32フレーム。grid は4レート×7バッファー長に連続8鍵と同時88鍵の2種を組み合わせ、各レート内で総フレーム数をそろえる。さらに48 kHz・64フレームに6段階の鍵数と4入力を掛け合わせ、人工負荷を加えた計81条件。
- chord は MIDI 21 + (37 × i mod 88)、速度82で同時保持。0鍵なら無入力。half と wet は最初に CC64 を64、127にする。moving は [R12](../rd07/performance.md) と同じ50 ms ごとの打鍵・4打前の離鍵・CC64/67/66の変化。鍵数は打鍵対象の範囲を表し、響き続ける弦の数と一致しない。
- rapid は全対象鍵を50 ms周期で押し、周期の75%で離す。burst は96 kHz・32フレームで88鍵を1 ms周期で押し直す人工負荷。人間の演奏能力は想定しない。
- long は moving の120秒、96 kHz で88鍵を500 ms周期で再打鍵する repeat の60秒、自作の [Echo](../../examples/echo.piano) 全曲。Echo は各版の楽譜処理で48 kHz のイベントに丸め、4秒の余韻を加えて最後を64フレーム単位に切り上げる。フェード、ディザー、量子化は含めない。
- [実行器](../../research/benchmarks/capacity/run.py)は各条件で版の順番を乱数で決め、次の反復で逆順にする。各回を新しいプロセスで実行。楽譜とイベント列を照合し、計時後に各条件の全反復・全版でステレオ float32 を直接バイト比較する。同じ入力と長さの別バッファー分割、干渉量の違いは SHA-256 で照合。非有限値、絶対値0.991超、無入力の非ゼロバイト、打鍵時の完全無音、演奏中の捕捉対象の確保・解放は失敗とする。

## 値の読み方

[集計](../../research/benchmarks/capacity/stats.py)の配列の列名は各 capacity.json 冒頭に含めた。外れ値を除去しない。

- 計時範囲はイベント配列の走査、打鍵・離鍵・制御、イベント時刻で分割した render。音源構築、イベント生成、ファイル入出力、信号検査を除く。R12 と同様に QPC で QueryThreadCycleTime の2回の取得を挟む。QPC には割込みや待ち時間を含み、スレッドサイクルは経過時間に直線換算しない。hz は QPC の毎秒 tick 数。
- [事前査読](method-review.md)を受け、演奏・メモリ計測後の同じスレッドで QPC → QueryThreadCycleTime → QueryThreadCycleTime → QPC の空計測を各回1024組記録する。empty は全反復の空計測の分布、empty_mean_pct_of_all_us は平均空計測時間 ÷ 平均呼出時間 × 100。連続して測るため個々の呼出での負担と同じとは限らない。時間の差し引きや超過数の補正を行わない。
- init_ticks は初回構築と版ごとの CPU 選択確認を合わせた QPC tick 数。A06 は available と diagnostics の照会も含む。演奏は C++ Piano を直接呼び、公開 C ABI の検査・変換や DLL 境界を通らない。別の計測範囲を持つ A02 と絶対値を比べない。
- groups は全反復を合算。all は初回込み、warm は冒頭0.3秒にかかる呼出を除外、strike は打鍵を含む呼出。boundary と ordinary は発音試験の warm でイベントを含まない呼出を、通算1024フレーム境界をまたぐかで分けた。192フレームでも途中の境界を数える。無信号時に響板が停止・リセットするため、これは後段畳み込みの集中を調べる代理指標。実行回数の直接計測ではない。
- p50 は中央値、他の分位点は昇順で ⌈p × N⌉ 番目。標本数が1000未満なら p99.9 は最大値。delta_pct は同じ反復同士で基準版に対する増減率を求めた第1四分位、中央値、第3四分位。少数反復から信頼区間や小差の有意性は推論しない。
- 期限はバッファー長 ÷ レート。厳密に超えた回数・率、連続回数、最大時間の位置（0起点）とそのサイクルを記録。max_backlog_us は1回ごとに前の残り時間に処理時間を足し、期限分を引いて下限を0とする仮想待ち行列の最大残量。100 ms と1秒の移動窓は呼出数を切り上げて実際の音声長に対する QPC 合計の最大割合を計算。長時間の推移は完全な10秒区間ごとの割合で示す。窓を満たさないときは null または省略。
- cpu100 はループの GetThreadTimes のカーネル＋ユーザー時間（100 ns 単位）。loop_cpu_pct は全反復の CPU 時間 ÷ 音声長 × 100、1論理CPU相当を100%とする。短い区間ではゼロになるほど粒度が粗い。output_MB_per_s は書いた信号バイト数 ÷ 各呼出の QPC 合計で、内部のメモリ帯域を表さない。
- before、ready、done はプロセスの構築前・構築直後・演奏直後のワーキングセット、最大値、プライベートコミットのバイト数と累積ページフォルト数。計測用の配列、出力バッファーを先に確保。construction、playback、destruction は同一スレッドの通常・配列・整列指定の C++ new の呼出数、要求量、非 null delete の回数。直接の malloc、OS 内部、他スレッドは対象外。初回に静的に保持する響板係数の確保を含む。
- cache は呼出の直前に0、256、2048、32768 KiB の独立配列で64バイトごとに1バイトを読み書きする。個別の計時からは除くが、ループの CPU と QPC には含まれる。感度の比較には呼出ごとの値を使う。ハードウェアのキャッシュミス率や DRAM 転送量は測定していない。

各実行フォルダーの samples.bin は条件順・order 順に各呼出の QPC tick とサイクルをリトルエンディアンの符号なし64ビット整数で格納。形式2では各プロセスの演奏分の直後に空計測1024組が続く。trace_offset は条件先頭のバイト位置。[再集計](../../research/benchmarks/capacity/verify.py)でチェックサム、入力、集計値を検証できる。信号を独立に検査する場合は合成を再実行する。計測器単体の標準入力は rate、block、blocks、kib、イベント数に続き、各イベントのフレーム、種別（離鍵0、打鍵1、制御2）、番号、値を空白区切りで与える。引数は avx2 または sse2。標準出力は JSON 1行、呼出の記録、空計測の記録、全出力試料の順。
