# R31　同時打鍵直後のハンマー接触と主弦の処理

2026-12-26 UTC。[R30](widebank.md) に [記録](../../research/measurements/rd07/first-block.json) の先頭の `patch` だけを適用し、同じ合成入力で比較した。[計測器](../../research/tools/first_block.py)・[コールの試験](../../tests/first_block.cpp)・[境界条件](../../tests/first_block_edges.cpp)・[集計の試験](../../research/tests/first_block_analysis.py)。

**AVX2 での同時打鍵の処理を軽くする変更として、統合試験に進めることを勧める。** 96 kHz の18条件すべてで、打鍵と最初の描画を合わせたスレッドサイクルが減った。通常の初打は8.22～10.27%、通常の再打鍵は6.60～10.42%、シフトを伴う強い再打鍵は3.84～4.81%減った。

**低遅延設定の既定値は据え置く。** 88鍵の通常再打鍵で192フレームは中央値が期限を下回ったが、84回中19回が超過した。32・64フレームでは全回で超過し、シフトを伴う強い再打鍵では192フレームでも全回超過した。定常時の悪化例もある。この結果は R30 単独に対する差分の測定であり、現在の統合版、別の CPU やコンパイラーでの性能、実機との聴覚的な同等性は未確認。

## 楽器全体で打鍵と最初の描画にかかった時間

96 kHz。ブロック長32・64・192フレームで使える時間は333.3・666.7・2,000 µs。各行は別の実験。時間は温まった状態の代表値、超過は各版の初回も含む84試行中の回数。変化率は対ごとのスレッドサイクルで求めたため、表示時間の比とは異なる。

|条件|鍵数|フレーム|R30 → 候補 (µs)|サイクル変化 (%) [第1, 第3四分位]|超過回数 R30 → 候補|
|---|---:|---:|---:|---:|---:|
|初打|64|32|334.0 → 304.7|-8.22 [-9.53, -6.67]|50 → 9|
|初打|64|64|609.7 → 556.5|-9.06 [-9.88, -8.35]|4 → 1|
|初打|64|192|1602.9 → 1440.2|-10.27 [-10.80, -9.26]|6 → 0|
|初打|88|32|465.0 → 424.8|-8.56 [-10.75, -7.01]|84 → 84|
|初打|88|64|857.5 → 776.0|-9.83 [-11.98, -8.97]|84 → 84|
|初打|88|192|2164.5 → 1950.6|-10.09 [-10.82, -9.10]|84 → 13|
|再打鍵|64|32|326.9 → 308.2|-6.60 [-9.14, -5.06]|24 → 7|
|再打鍵|64|64|614.2 → 561.8|-9.19 [-10.49, -7.92]|3 → 1|
|再打鍵|64|192|1590.1 → 1418.6|-10.42 [-11.01, -9.35]|1 → 0|
|再打鍵|88|32|438.9 → 403.6|-8.94 [-9.46, -7.82]|84 → 84|
|再打鍵|88|64|829.2 → 751.1|-9.36 [-9.91, -8.87]|84 → 84|
|再打鍵|88|192|2181.0 → 1967.7|-10.15 [-10.43, -9.70]|84 → 19|
|シフトあり再打鍵|64|32|398.6 → 377.9|-4.81 [-6.16, -3.94]|84 → 84|
|シフトあり再打鍵|64|64|747.5 → 717.7|-3.93 [-4.81, -3.71]|84 → 84|
|シフトあり再打鍵|64|192|1974.3 → 1881.8|-4.50 [-5.04, -3.70]|18 → 4|
|シフトあり再打鍵|88|32|536.0 → 512.6|-3.84 [-5.16, -2.43]|84 → 84|
|シフトあり再打鍵|88|64|1035.2 → 976.8|-4.46 [-5.60, -4.11]|84 → 84|
|シフトあり再打鍵|88|192|2670.4 → 2556.8|-4.17 [-5.32, -3.70]|84 → 84|

打鍵命令だけでは −16.53～+18.61%とばらついた。64鍵・64フレームの通常再打鍵は +18.61%（時間は20.75 → 22.48 µs）。描画の最初の1回で4.12～10.42%、続く384フレーム目の直前までの合計で3.95～11.44%、次の768フレームで2.00～5.66%減った。1,152～4,991フレームは −0.71～+1.22%、4,992～6,143フレームは −0.70～+0.89%。各区間は打鍵後を0とした。区間別の値は足し合わせていない。

## 変更した箇所と適用条件

- AVX2 の接触中も、ダンパーが全区間で完全に離れ、法線・接線の平滑化済み損失がともに厳密にゼロなら、R30 と同じ開放判定を使う。隙間が1で両目標損失がゼロのため、この区間に損失を再計算してもゼロが続く。鍵側の支持の落下、強打に伴う追加損失の減衰は従来どおり追う。接触の有無も各フレームで確認し、途中で離れれば自由振動に移る。
- 打鍵時に定まる同音弦の接触重みが**すべて正確に1**なら、予測と力積で1倍の乗算を省き、更新後の射影には既に同じ順序で加算した変位を使う。追加損失もゼロの場合はその乗算を省く。重みが異なる場合は従来の重み付けを残す。再打鍵時の音色の追跡はどちらでも続ける。ハンマー処理は AVX2 でインライン展開を指定した。
- レール移動中など開放を保証できない条件と SSE2 は一般経路を通る。予測・接触方程式・反復の打ち切り条件、同音弦や部分音の本数、加算順、声部寿命、音量、ペダル挙動、公開 API は変えていない。補助配列・別スレッド・動的確保は製品差分に加えていない。コンパイル後のコード量は増える。この構成で幅8の主弦オブジェクトファイルは250,490 → 388,764バイト、モデルの静的ライブラリは1,350,728 → 1,449,132バイト。ファイルサイズには命令以外の情報も含む。
- 比較した予備案は記録の `pilots` に個別の差分と結果を収録した。停止鍵での初期投影の省略、予測積の保存、重みが1の経路、インライン化などを探索し、正式計測前に `inline2` を固定した。各案を独立に R30 に適用し、各条件で基準先行と候補先行を交互に実行した。比較順、試行数、条件が異なる予備結果は正式結果に含めていない。入力波形の照合に加え、別実行で接触記録を元のイベント順で比較した。初期の予備案には鍵別ハッシュがない。

## 計測の設計

Windows x64、AMD Ryzen 7 260、MSVC 19.52.37032、Windows SDK 10.0.26100.0。Release、幅8の主弦は /arch:AVX2 /fp:precise。合成した入力だけを通常優先度の単一スレッドで処理し、実時間の待機や CPU 固定は行わなかった。重い処理と重ならない時間に実行した。OS の割込みや他の常駐処理は残る。実機出力、実録音、楽曲、保留評価用のデータは使用していない。

- 鍵番号は 21 + (37i mod 88) の先頭64鍵または全88鍵。初打は速度82。再打鍵ではまず速度82で1,152フレーム鳴らし、離鍵後960フレームを処理してから再び打つ。通常は速度82、シフトありは CC67 を90にして速度116。この2条件は速度も異なり、シフト単独の効果は分離できない。再打鍵前の描画は時間集計の対象外。各試行後は次の試行に向けてリセットする。主弦単体では同じ鍵と速度に相当する直接入力を使う。
- 楽器全体12対×7試行、直接 AVX2 10対×5試行、直接 SSE2 8対×5試行。別プロセスを起動し、2対ごとに順序を無作為化して次の対を逆順とした。各プロセスで先頭試行を別集計し、残りの中央値を計算。対の変化率を100 × (候補 / 基準 − 1) とし、両端を含む線形補間の四分位数を報告した。外れ値除去は行わず、四分位範囲は信頼区間とは区別する。
- `initial` は各試行の打鍵群と直後の1回の描画の計測値を足したもの。QueryThreadCycleTime の差を処理量、QueryPerformanceCounter の差を経過時間とした。両区間の間の処理は含まず、空計測16回分も記録し、本体の値からは引かなかった。経過時間がブロック長を厳密に超えた回数を数えた。演奏アプリのキュー、機器入出力や継続的なバッファー不足を検査する試験ではない。

## R30 のどこに時間がかかるか

直接 AVX2 で打鍵と描画の合計は3.78～11.42%減、直接 SSE2 は −1.21～+1.61%だった。以下の内訳は基準版だけを使った。計測器を挿入すると命令配置も変わるため、内訳から候補の速度を逆算することはできない。

- **処理を省いた差による推定**　楽器全体の初回描画中に主弦処理を別の時計で囲み、打鍵群、主弦、その他に分けた。さらに主弦単体で、無荷重の圧縮量を予測する処理と、接触力を解く処理の一方または両方を、同じ入力で記録した値の読出しに置き換えた。4通りとも記録値を読み、出力一致を確認した。両処理を実行した時間を A、予測だけ省いた時間を B、求解だけ省いた時間を C、両方を省いた時間を D とする。予測を (A − B + C − D) / 2、求解を (A − C + B − D) / 2、残りを D とし、各値を A で割って主弦の比率を掛けた。交互作用 A − B − C + D は両者で等分した。D には弦の更新以外に、記録の読出し、ループ、駒への出力、ダンパー処理なども含む。8組、各5試行のうち初回を除いた。各項目の中央値の和は丸めと集計順により100%からずれる。
- **区間を直接測る照合**　AVX2 の主弦のうち、打鍵直後の1ブロックで1鍵1フレームの更新を31回に1回ずつ RDTSCP と LFENCE で囲んだ。初回を除く31試行で開始位置をずらして全更新を1回ずつ測り、4組繰り返した。圧縮量の予測、接触力の求解、残りの更新の間にも刻印を入れた。接触していない場合は更新だけを測る。同じ試行群の空計測1,024組（各3区間）の中央値を区間ごとに引き、補正後の合計を分母にした。TSC_AUX の不一致は時間から除き件数を記録。時刻は TSC の刻みで、スレッドサイクルとは直接比較できない。割込み、メモリー書込みや分岐の影響も残る。外側のダンパー処理や出力の投影が含まれず、先の D と測定範囲が違う。

88鍵・64フレームの通常再打鍵では、全体に対する打鍵群2.69%、主弦92.26%、その他5.08%。主弦単体での置換推定は予測12.56%、求解44.16%、残り42.16%。直接測定では順に16.16%、44.24%、39.62%だった。5,632回の更新のうち5,299回でハンマーの処理に入り、5,252回で正の接触力が生じ、反復回数は計15,681回。求解は両方で大きいが、予測と残りの境界には数ポイントの違いがある。

18条件の中央値の範囲では、楽器全体に対する予測は9.18～12.70%、求解33.19～41.47%、残り36.52～50.40%。交互作用は主弦単体の A の3.60～10.54%。内部時計による全体の変化は −0.75～+2.21%、記録値の読出しを加えた A と主弦単体の差は −0.55～+4.04%、直接測定での主弦の変化は +2.32～+4.15%。直接測定の全525,312件で TSC_AUX 不一致が1件あった。

最初の直接測定では192フレームを内部で64ずつに分けた後、接触を終えて開放経路に移った鍵が集計から漏れ、件数検査で停止した。開放経路にも開始・終了の刻印を追加し、この測定の全18条件を再実行した。修正前の値は集計に含めていない。正式な時間計測は21:51:30～22:00:45 UTC（中断を含む）。他の計測用実行ファイルや候補の製品コードはこの修正の影響を受けない。

## 波形・接触記録・境界条件

- 18条件で、楽器全体のステレオ出力、主弦単体の左右と駒の4出力、ハンマー処理ごとの予測圧縮量・接触力・鍵番号・反復回数を比較した。基準と候補は同じ分割で記録順も含めて一致した。分割が違うと鍵を巡る順序は変わるため、記録を鍵別に時系列を保って連結し、同じ幅の中で3分割法の一致を確認した。主弦単体の AVX2 と SSE2 は別々に判定した。最終区間は全条件でハンマー処理が0件だった。直接測定の全72組で更新数と、ハンマー処理に入った件数を独立の記録と照合した。
- 境界試験は18鍵、44.1・48・96 kHz、固定1・32・64・192・37と不規則な分割。初めの193フレームに打鍵なし、弱打・強打、半踏み、ソステヌート、CC67 の19と20、演奏中の強制停止、停止後の再打鍵を含む。各幅で主弦単体の6出力と接触記録、通常の CPU 選択による楽器全体のステレオを比較し、36条件で一致した。ゼロの接触力も記録した。境界試験の SSE2 という名前は主弦単体に適用する。

- 受動弦の記録と音声は、通常選択と SSE2 固定の各構成で、44.1・48・50.003・96 kHz × 6分割の24条件ずつ、版間で一致した。打鍵機構の検証4件と R12 の9件も両構成で一致。SSE2 固定は実行時選択だけを変えた検査用ビルドで、AVX2 非対応機の実機試験ではない。
- 主弦の状態は2幅 × 4レート × FTZ/DAZ 有無の16通りで各6分割、各12時点と出力を照合。版間と分割間で一致し、鍵と主弦バンクの構造体サイズも変化なし。リミター前後36条件で入力と出力が一致し、出力の最大ピークは −0.142 dBFS。長さの試験は計9件。主弦8鍵の約26秒間で末尾の無音、88鍵の離鍵では59,520フレームの出力を検査した。全件で分割間と版間の波形が一致し、コール中の計測対象の new 呼出しはゼロ。
- 候補の CTest はモデル、放射、結合、ハンマー、サステイン、ステレオ2件、部屋、表情、強弱、SIMD の11件が合格。強弱試験だけ作業スレッドを最大2本に制限した。集計と測定間の照合は Python の7試験に合格。

## R30 と同じ試験での追確認

[従来の測定器](widebank.md) でも同じ2版を比較した。打鍵直後の時間を測る action は1対につき各版13試行をリセットなしで連続実行し、打鍵群と最初の描画を一緒に計測する。10対、44.1・48・96 kHz、8・32・64・88鍵の計20条件で、打鍵時のスレッドサイクルは6.65～10.29%減。離鍵は −0.47～+1.99%、着地の測定区間は −1.09～+1.76%。上の試験とは反復前の状態も時計の入れ方も異なる。

|96 kHz・88鍵|打鍵 R30 → 候補 (µs)|スレッドサイクルの変化|超過回数 R30 → 候補（各130回）|
|---|---:|---:|---:|
|32フレーム|449.9 → 407.0|−9.96%|130 → 130|
|64フレーム|840.0 → 759.9|−10.00%|130 → 130|
|192フレーム|2,179.8 → 1,957.6|−10.28%|130 → 34|

定常時の repeat は各98,304フレーム、冒頭0.3秒にかかるブロックを除いた7条件。10対の平均サイクル変化は −0.72～+0.81%。96 kHz・88鍵・全踏みの64・192フレームで99パーセンタイルが +7.18%、+6.44%となった。192フレームでは初回を含む最長経過時間も2,608.1 → 2,804.6 µsに悪化した。この観察を受け、乱数種を変えて同じ7条件を24対追加した。結果は合算しなかった。

追加24対では平均サイクル変化は −0.22～+1.07%。96 kHz・全踏み88鍵の64・192フレームで平均は +0.48%、−0.22%、99パーセンタイルは +0.93% [−4.30, +6.09] と +2.44% [−6.06, +4.96]。最初の悪化幅は再現しなかったが、最長経過時間は192フレームで3,397.3 → 4,354.5 µs、48 kHz・8鍵・全踏み64フレームでも478.5 → 2,135.1 µsに延びた。後者の全36,864コールで超過は0 → 1回。最長時間の差をコード変更だけに帰することはできない。定常処理の短縮や期限内完了を保証する根拠はない。

## 再現手順

Windows x64、AVX2 と RDTSCP を使える CPU、Visual Studio 2026、CMake 4.5、Python 3.13、PowerShell 7。過去のディレクトリを再利用せず、新しい場所で実行する。R30 と同様に共通ドライバーを当時のアーカイブから取り出す。現在のソース配置に依存する補助ツールと混ぜない。

~~~powershell
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$env:PYTHONUTF8 = "1"
New-Item -ItemType Directory build-r31-replay
git archive --format=tar -o build-r31-replay/base.tar d2d21c054dc70cdc4f5ff7d01733733639eeea50 -- src tests tools CMakeLists.txt
git archive --format=tar -o "build-r31-replay/driver.tar" 4984af6861e6958a0e67e70dbc145360eee7cd2c -- tools tests/first_block.cpp tests/first_block_edges.cpp research/tests/first_block_analysis.py
Push-Location build-r31-replay
foreach ($t in "driver","base","dev") {
    New-Item -ItemType Directory $t
    tar -xf base.tar -C $t
    git -C $t init -q
}
tar -xf driver.tar -C driver
foreach ($name in "widebank","first-block") {
    python -c "import json,pathlib; p=pathlib.Path; d=json.loads(p('../research/measurements/rd07/$name.json').read_text()); p('$name.patch').write_bytes(d['patch'].encode())"
}
foreach ($t in "base","dev") {
    git -C $t -c core.autocrlf=false apply ../widebank.patch
}
git -C dev -c core.autocrlf=false apply ../first-block.patch
Get-FileHash base/src/strings.cpp,dev/src/strings.cpp
python driver/tools/first_block.py prepare base dev
foreach ($t in "base","dev") {
    cmake -S $t -B "$t/obj" -A x64
    cmake --build "$t/obj" --config Release -j 2 --target first_full first_bank first_narrow first_record first_sse_record first_edges first_sse_edges
}
cmake --build base/obj --config Release -j 2 --target first_split first_replay first_slices
python driver/tools/first_block.py full base dev final-full.json --pairs 12 --trials 7 --seed 3101
python driver/tools/first_block.py bank base dev final-bank.json --pairs 10 --trials 5 --seed 3102
python driver/tools/first_block.py narrow base dev final-narrow.json --pairs 8 --trials 5 --seed 3103
python driver/tools/first_block.py matrix base dev final-matrix.json --pairs 8 --trials 5 --seed 3104
python driver/tools/first_block.py slices base dev final-slices.json --pairs 4 --trials 32 --seed 3105
python driver/tools/first_block.py proof base dev final-proof.json
python driver/tools/first_block.py edges base dev final-edges.json
$env:R31_RESULTS = "."
python driver/research/tests/first_block_analysis.py
foreach ($s in "","_sse") {
    if ($s) {
        foreach ($t in "base","dev") {
            New-Item -ItemType Directory "$t$s"
            Copy-Item -Path "$t/src","$t/tests","$t/CMakeLists.txt" -Destination "$t$s" -Recurse
            python -c "from pathlib import Path; p=Path('$t$s/src/piano.cpp'); s=p.read_text(encoding='utf8'); a='IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE)'; assert s.count(a)==1; p.write_text(s.replace(a,'false'),encoding='utf8',newline=chr(10))"
        }
    }
    python "driver/tools/widebank.py" prepare "base$s" "dev$s"
    foreach ($t in "base$s","dev$s") {
        cmake -S $t -B "$t/obj" -A x64
        cmake --build "$t/obj" --config Release -j 2 --target perf fastaction receiver_perf
        if (!$s) {
            cmake --build "$t/obj" --config Release -j 2 --target bank_perf bank_wide bank_narrow bank_headroom
        }
    }
    if (!$s) {
        python "driver/tools/widebank.py" action base dev action.json --seed 3106 --repeats 10 --trials 13
        python "driver/tools/widebank.py" repeat base dev repeat.json --seed 3107 --repeats 10
    }
    python "driver/tools/receiver_perf.py" check "base$s" "dev$s" "check$s.json"
}
foreach ($mode in "state","headroom","long") {
    python "driver/tools/widebank.py" $mode base dev "$mode.json"
}
python -c "from pathlib import Path; p=Path('dev/tests/dynamics.cpp'); p.write_text(p.read_text().replace('hardware_concurrency(), 1u, 6u','hardware_concurrency(), 1u, 2u'),newline=chr(10))"
cmake --build dev/obj --config Release -j 2 --target model_test radiation_test coupling_test hammer_test sustain_test stereo_test room_test expression_test simd_test dynamics
ctest --test-dir dev/obj -C Release -j 1 --output-on-failure -R '^(model|radiation|coupling|hammer|sustain|stereo|stereo_hall|room|expression|simd|dynamics)$' --output-junit ctest-r31.xml
python driver/tools/widebank.py repeat base dev repeat24.json --seed 3108 --repeats 24
Remove-Item Env:R31_RESULTS
Pop-Location
~~~

展開後の `src/strings.cpp` の SHA-256 は基準が `d073483b…`、候補が `292e4a83…`。記録の `source_sha256` と照合する。補助計測器が出力する `baseline` は R30 の差分を当てる前のアーカイブを固定表示するので、収録時に `driver_archive` に改名した。補助分の実際の比較対象は各 `model_sha256` で確認できる。ビルドされた実行ファイルのハッシュは今回の実行記録で、再ビルド時の一致を前提にしていない。

### 保存した試験ソースの照合

実験時の tests/first_block_edges.cpp だけは最終行の改行が CRLF で、他の行は LF。Git にはプロジェクトの設定で全行 LF（SHA-256 63cff47b71f7498969c6976abc5ee1300d06a924dd09a5c7ca9230bac7e73612）を保存した。原実験の `sha256` 列には実行時の値を保持。次の読み取りだけの検査で、そのときと同じバイト列を確認する。

~~~python
from pathlib import Path
from hashlib import sha256
import json
f = "tests/first_block_edges.cpp"
data = Path(f).read_bytes()
assert data.endswith(b"}\n")
assert sha256(data[:-1]+b"\r\n").hexdigest() == json.loads(
    Path("research/measurements/rd07/first-block.json").read_bytes())["sha256"][f]
~~~
