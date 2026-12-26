# R34 軸振動の隣接要素読み出し

本体に未適用。速度は未測定。計測枠が明示的に解放されるまで record は実行しない。解析用・性能用ともに生成した打鍵とペダルイベントだけを使う。録音・検証群・最終分割は参照しない。プロジェクトのソースや Git の登録は変更しない。

## 条件と結果

基準 base は 28792b5ffb145f3fac45e0058b59114240f156fc の engine を git archive で取り出し benchmarks/attack/replay.py の r31_edits を適用した R31p。3案の作成時に、変更前の全ファイルを ../port31/candidate/tree/engine と SHA-256 で照合した。各案は別のソースとビルド領域を持つ。multi は MIDI 21～54 の複数軸モード、all は 55～77 の単一モードにも適用する。変更は physics/axial.h のみ。axial-{multi,all}.patch と各 r34.diff が一致することも確認した。提案の原文は IDEA.md。MSVC 19.52、x64 Release、/fp:precise、wide にのみ /arch:AVX2。

* bits.cpp は x と v、groups 1～5 の各位置、オフセット 1～3 を検査。固有ビット列と ±0・非正規数・無限大・NaN を含む列を使用し、各案 1,440 要素で元のアドレスのバイト列と一致。最大読み出し位置はインデックス47で配列内。
* attacks.json は R31 の 18 条件（96 kHz、64/88鍵、32/64/192 フレーム、新規・同条件連打・強さとソフトペダルを変更した連打）×3 経路（全体ステレオと、AVX2/SSE直接バンクの出力・予測圧縮量・力・鍵・反復数）計54件。時計を無効化した複製を使用した。別途44.1/48/96 kHz × 2 経路 × 6 分割でエッジ試験36件。どちらも基準と両案で波形・接触記録が一致。分割間のイベント比較は鍵別、同一分割の案間は順序込み。
* proof.json は R30 の合成バンク試験。44,100/48,000/50,003/96,000 Hz × AVX2/SSE × FTZ・DAZ 同時オン/オフ × 6 分割（可変、1/7/8/31/64）の96条件。各条件の全88鍵の状態12時点と96列の出力をバイト単位で比較。各レート・SIMD・FTZ/DAZ の組内で全案・全分割が一致。SIMD幅間の一致は要件に含めない。
* asm.json は各 strings.obj の静的な集計。各フォルダーの wide.asm と core.asm が逆アセンブル原文。次表のカウントは実行回数を示さない。

|AVX2|コード bytes|命令数|vperm2f128|vpalignr|YMM と rsp/rbp 相対参照を含む命令|
|---|---:|---:|---:|---:|---:|
|base|224136|40951|0|0|545|
|multi|227247|41594|116|351|550|
|all|228404|41767|232|467|550|

VPERM2F128 は次の整列位置からのメモリオペランドを使用。VPALIGNR の前後9命令に上記スタック参照は各案0件。全体では5件増えており、退避が皆無とは断定できない。SSE側は全案で97,702 bytes、20,256命令、分岐先シンボル名を除いた命令列ハッシュも一致。SSEへのAVX混入・両経路へのFMA混入は検出なし。コード量の増加、シャッフルのコスト、ストア転送の影響は静的結果だけでは評価できない。

## 再構成

保存済みの証拠は上書きしない。再検証はリポジトリ直下から下記を新しい空の同階層相当の作業場所で行う。通常の計測では再ビルド不要。PowerShell の -B は Python のバイトコード出力を抑止する。

~~~powershell
Set-Location artifacts/rd07/r34
python -B build.py
python -B inspect_code.py
python -B proof.py
python -B run.py prepare
~~~

prepare は共通の main.obj を各案の既存 atelier_core.lib とリンクし、時計を読まない verify モードで12入力を2回ずつ繰り返し、全案のステレオハッシュを照合する。主3条件は R31 試験と照合。ready.json にバイナリとソース等のハッシュを固定。実測中も毎回波形を再照合する。ファイルの変更・電源プランの変更・時計周波数の不一致で中断する。ファイル名の衝突を避けるため run- 以下の試験名は毎回変える。

## 事前計画

主評価は 96 kHz、32フレーム、88鍵での打鍵＋最初の render の合計時間 combined。fresh は強さ82で新規打鍵、same は同じ強さでの再打鍵、changed は強さ82から116、CC67を0から90に変更する再打鍵。連打は最初の1152フレームで離鍵し960フレーム後に再打鍵する。CC67の操作は計測区間外。各ジョブは新プロセスで、最初の一回 cold と残り warm を区別する。連打時の cold は先行発音後の最初の観測を指す。

* press は打鍵単独の負の対照。first は最初の render、early はその後に開始する4 ms未満のブロック、transition は4 ms以上52 ms未満、free は52 ms以後。接触が終わる時刻は鍵ごとに異なり、early は接触が多い時間帯の代理指標。モデルの接触カウンタは最大50 ms。QPC による経過時間を記録し、最初の区間は打鍵直前から最初の render 終了までを通算。時計のオーバーヘッド補正はしない。
* bands は21～54、55～77、78～108の各音域。78以上は軸振動なしの負の対照。guard は8鍵・8鍵1フレーム・44.1/48 kHzの88鍵64フレーム・SSE強制。long は48 kHz、64フレーム、低域8鍵、5秒保持の補助試験。長期運転の保証には使わない。
* 3案選抜は種3401、各条件6組。3案の順序を回転し逆順も実行するので6通りを網羅。warm の各プロセス内中央値を求め、同組の基準に対する百分率変化を計算する。各主条件の中央値を等重みで平均した値の小さい案を追試、同点は multi を優先。平均が負でない場合は選抜を打ち切る。候補の確定後は種3419、基準と選抜案の対を正順・逆順で12組。シードは実行順だけに使い、入力は固定する。追試で主条件ごとの方向と差のばらつき、負の対照・補助条件の悪化、超過数を併記し、自動採用しない。
* report.json は各条件・各時期の中央値、p95、p99、最大、件数、予算超過数、組ごとの変化率・四分位・短縮組数。百分率は負が短縮。超過は ticks × rate > block × QPC周波数 で判定する。96 kHz / 32 フレームは333.33 µs。press と first の個別超過は参考、combined と二重集計しない。プロセス内観測は相関があり、少数標本の上側分位や最大は参考値。電源プランを固定し、別のビルド・測定・音声処理と同時に実行しない。CPUの割付・温度・周波数は強制しない。時間差だけでストア転送失敗の原因は断定しない。

~~~powershell
# 明示された専用枠でのみ実行
python -B run.py record screen main --slot-confirmed
python -B run.py report screen
python -B run.py record band bands --slot-confirmed
python -B run.py report band
# multi が選ばれた場合の例。all 選抜なら --variant all
python -B run.py record confirm main --variant multi --seed 3419 --repeats 12 --slot-confirmed
python -B run.py report confirm
python -B run.py record guard guard --variant multi --seed 3419 --repeats 6 --slot-confirmed
python -B run.py report guard
python -B run.py record long long --variant multi --seed 3419 --repeats 4 --count 3 --slot-confirmed
python -B run.py report long
~~~

## 引継ぎ

ready.json の12条件、無時計モードでの繰り返しと3案比較、主3条件の R31 との照合に合格。python -B mock_check.py により人工整数で順序・集計・超過数を検査済み。実機の計時経路はまだ未実行。準備済みのフォルダーで下記の読み取り検査を実施し、専用枠を確保してから上記 record に進む。

~~~powershell
Set-Location artifacts/rd07/r34
python -B -c "import run; print(len(run.ready()),run.power())"
~~~

2026-12-26 22:44 UTC 時点では12件、電源プランは 6fecc5ae-f350-48a5-b669-b472cb895ccf。主比較と音域比較が各54プロセス、追試72、補助60、長時間8の合計248プロセス。実時間換算の合成区間と起動負荷を見込むと主比較で約1分、全体で3～7分程度を暫定の予約目安とする。実測所要時間ではない。同じ枠で他の重い処理を動かさない。
