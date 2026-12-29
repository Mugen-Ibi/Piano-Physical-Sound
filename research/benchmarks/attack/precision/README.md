# R41b　浮動小数点環境をまたいだ予測の検査

[検査条件と結果](../../../../docs/rd07/first-step-precision.md)。Windows x64、AVX2 対応 CPU、MSVC、CMake、Git を使用。リポジトリ直下で新しい出力名を指定する。

~~~powershell
artifacts/research-env/Scripts/python.exe -B -X utf8 research/benchmarks/attack/precision/check.py repeat01
~~~

指定先は artifacts/rd07/fp41 の直下。単一ビルドずつ並列数2で作成する。固定したコミットの engine だけを Git から取り出し、[R41 の差分](../next/build.py)と観測用の変更を適用する。refresh の変更は check.py の changes にあり、strike での初回予測を除き、接触中の各 Key::run の先頭に移す。次標本への繰越しは内部ブロック内でだけ利用する。

probe.cpp はモデル生成と交換時に MXCSR を通常設定に戻す。round は打鍵時の丸め方向。fixed は同じ丸めを維持し、strike は render だけを次の方向（最近接→下→上→ゼロ→最近接）に変更、split は再打後の2回目の render だけを次の方向に変える。flags は呼出側の DAZ と FTZ の指定。seed が api の場合、直接注入はない。subnormal と normal は最初の打鍵時に MIDI 21 の第1モード x にそれぞれ 0x007fffff と 0x01800000 を設定する。両幅を独立に基準と比べる。

バイナリの標準出力は比較用のメモリーにのみ渡す。各案の rows.json に render 呼出ごとの合計と不一致のある項目を保存する。cache は同じ実行内のその場の再計算と実際の予測、prediction は基準の予測と実際の予測。compression、force、output は基準との自由圧縮、接触力、左右出力の比較。length は鍵別接触数、sequence は呼出内の鍵の順序。first_ の付く項目は鍵番号順に見た最初の差で、鍵番号、当該呼出の鍵内の0始まりの番号、比較元と比較先のビット列。出力だけは左右交互に数えた0始まりの位置とビット列。summary.json の各差の単位は不一致があった呼出数。base は2回実行して自己照合する。自己照合または refresh が不一致なら失敗する。carry と both は反例を収集するための比較群であり、不一致は候補の棄却理由になる。
