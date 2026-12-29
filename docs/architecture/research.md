# A07　音響実験を再現する

[研究用 Python](../../research) は音源やアプリから読み込まない。主な入口は [実験実行](../../research/study.py)、[C ABI バインディング](../../research/framework/native.py)、[連続レンダー](../../research/framework/render.py)、[互換性照合](../../research/verify.py)、[来歴](../../research/framework/provenance.py)。[従来の実験計画](../rd07/plan.md)のデータ分割と評価方法を継承する。開発、反復検証、最終評価の用途を変更しない。

## 環境と起動

作業ディレクトリはリポジトリのルート。通常のビルドとアプリの再現には Python も研究データも不要。Windows では CPython 3.13 x86-64、[直接依存](../../research/requirements.txt)から作った空の環境で試験した。[確認時の全依存](../../research/requirements-win-py313.txt)を再導入する例を示す。py7zr は BiVib アーカイブの一部の読み取りに使う。CMake に渡すオプションは [SDK](api.md) を参照。

~~~powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
uv venv --python 3.13 artifacts/research-env
$py = 'artifacts/research-env/Scripts/python.exe'
uv pip install --python $py -r research/requirements-win-py313.txt
cmake --preset verify
cmake --build --preset verify -j 3
$d = (Resolve-Path build-verify/Release).Path
$env:ATELIER_LIBRARY = "$d/atelier_engine.dll"
$env:ATELIER_CLI = "$d/atelier.exe"
& $py -X utf8 -m unittest discover -s research/tests -p '*_analysis.py'
~~~

参照データを持たない環境でも試験用の信号は生成できる。Windows の A06 ビルドで上記2つの環境変数を設定し、当時の216試験を実行した。環境変数なしではライブラリおよび製品を使う試験がスキップされる。数値音響の比較に使う録音は Git に含まない。[Iowa / Plath ほかの単音](../rd07/phase-1.md)、[MAPS](../rd07/maps.md)、[BiVib](../rd07/bivib.md)、[ペダル比較用の単音](../rd07/paired-pedal-plan.md)の入手範囲・条件を確認し、対応するローカルキャッシュを使う。自動で録音を取得したり、他のファイルで代用したりする挙動は実験ランナーにはない。

~~~powershell
& $py -m research.study run A07-field-new field dev $env:ATELIER_LIBRARY
& $py -m research.study run A07-cli-new field dev $env:ATELIER_CLI --cli
& $py -m research.verify artifacts/experiments/A07-cli-new/output/field.json artifacts/experiments/A07-field-new/output/field.json
& $py -m research.study decide A07-field-new control 'Same reported metrics and synthetic WAV hashes as the CLI'
& $py -m research.study run A07-room-zero maps check $env:ATELIER_LIBRARY --control room=0
& $py -m research.study run A07-pedal-dev paired dev $env:ATELIER_LIBRARY --backend sse2
& $py -m research.study list
~~~

- 実験ごとに新しい ID とフォルダーを使う。開始時に start.json、成功・失敗時に finish.json を作る。出力の上書きを拒み、例外の発生も記録する。強制終了後の未完了記録は unfinished として残す。別途、採用・棄却・保留・対照の理由を decision.json に追加できる。一度記録した判断を訂正する際は新たに実験を起こし、旧 ID と変更理由を記載する。
- 開始記録には実行時のチェックアウト、ソースファイルのハッシュ、実バイナリのハッシュ、取得できる CMake 設定、依存バージョン、環境、分割、指標、実装と制御値を記載。ソースと実体は別項目。コピーしたバイナリに手元の Git 版を誤帰属させない。別のツリーで作ったバイナリはビルド記録とハッシュを照合する。実行後にバイナリ自体を再検査する。
- 参照音と演奏の識別子、生成音声のハッシュ、測定窓、指標と各試行は output 以下の従来形式の JSON。エンジン ID と新しい render 欄以外は全フィールドで一致を検査する。単音の field.json には [従来の対比較と再標本化](../../research/tools/field_compare.py)を利用できる。事前に決めた集計を変更しない。起動後の計測時間には実行環境の準備や事前検査の全ては含まない。
- field の dev と check は楽器ごとの既存条件、b1 は既に検証で使用したグランドの反復組。maps と paired は dev と check のみ。B2 や MAPS の予約波形を指定する引数は設けていない。最終試験は[別の計画](../rd07/eartrial.md)に従う。
- 実行キーと出力ダイジェストの照合は事故を検出する仕組み。第三者が全ファイルを書き換えられないことを保証する仕組みではない。採否に使う結果、負の結果、再現条件は research/measurements と docs に記録し、容量の大きい再生可能な作業ファイルとは分ける。

## 浮動小数点のまま研究する場合

~~~python
from research.framework.native import Engine, Event
from research.framework.render import schedule

with Engine("build-verify/Release/atelier_engine.dll", 96000) as model:
    model.set_parameters(room=0.5, brightness=1.1)
    model.reset()
    events = [Event.on(0, 48, 91), Event.cc(4800, 64, 127),
              Event.off(18000, 48), Event.cc(36000, 64, 0)]
    stereo = schedule(model, 96000, events)
~~~

1ワーカーあたり1インスタンスを所有する。開始時に設定し、試行間は reset で振動と制御機構を初期化する。render/process_into は連続状態。tone は毎回リセットする。Python は実時間音声スレッドの外で使用する。自動正規化、残響の追加、後処理はない。

## 実証結果

[測定値](../../research/measurements/architecture/batch.json)・[性能比較器](../../research/benchmarks/batch.py)・[回帰試験](../../research/tests/framework_analysis.py)。A06 の DLL と既存 treble22 CLI の同一物理モデルを使用。48 kHz、左右、24 bit。ディザーのシードは 13579、1標本2回の32ビット線形合同更新。音源からは float を受け取って [NumPy で同じ整数値を復元](../../research/framework/pcm.py)する。ハッシュには RIFF ヘッダーを含める。演奏はイベント順と時刻の丸め、4秒の余韻と末尾250 msのフェードも合わせる。MAPS は当該データで検査済みの単一トラック形式に限る。

| 組 | 開発 | 反復 | 生成 WAV ハッシュの相違 | 測定結果の相違 |
|---|---:|---:|---:|---:|
| field | 103 | 198 | 0 | 0 |
| maps | 402 | 399 | 0 | 0 |
| paired | 36 | 18 | 0 | 0 |

計1,156出力。これは既存測定の再現性検査で、独立な音響試験の標本数ではない。次の比較は1ワーカーで12鍵、各条件10対。順序は交互、鍵の順番は同一対内で同じにする。CLI は起動、書き出し・フラッシュ、読込・ハッシュ化と一時ファイルの片付けを含む。メモリ版は事前にライブラリと状態を作り、準備時間を別記。全対でハッシュと復号値の一致を要求した。

| 長さ | 通常の割付での速度比 | CPU 6 固定の速度比 | 固定時の最小〜最大 |
|---|---:|---:|---:|
| 80 ms | 11.08 | 18.50 | 12.93〜19.11 |
| 500 ms | 2.59 | 3.91 | 2.20〜4.11 |
| 3秒 | 1.04 | 1.53 | 1.12〜1.76 |

速度比は各対の CLI 時間 ÷ メモリ版時間の中央値。通常の割付で3秒音の最小値は0.96。実行中の他の作業、電力管理、ファイルシステムの影響を含む。合成演算そのものの高速化を示す比較ではない。別途3秒音48件について平均を測ると、合成47.55 ms、互換量子化1.22 ms、ハッシュ1.30 ms、倍精度への変換0.71 ms。長い音について計算量削減の主対象は依然として合成部分。

~~~powershell
& $py research/benchmarks/batch.py $env:ATELIER_CLI $env:ATELIER_LIBRARY artifacts/batch-local.json --rounds 10
& $py research/benchmarks/batch.py $env:ATELIER_CLI $env:ATELIER_LIBRARY artifacts/batch-fixed.json --rounds 10 --pin 6
~~~

速度比較用の一時ファイルは実行ごとに新規フォルダーに作成する。製品版の CLI とファイル経路を通す回帰試験・デモ照合は継続する。研究用プロセス内の評価で代替できない WAV のヘッダー、実際の入出力や上書き防止も検査する。

段階別の計測は research/benchmarks/batch.py の --parts を使う。アーカイブの --pin は後から追加したオプションであり、通常割付と固定時の両方を保存した。

## A07 の B1 再測定

[同一録音による F1 との対比較](../../research/measurements/architecture/b1-A07.json)。開封後の再測定。88鍵の各10強度、F1 と A06 の差には F1 以降 A0 までの音響変更が含まれる。A0 と A06 の構造差は別途 A03 で固定した。平均 ERB 絶対誤差は 7.002 → 6.989 dB、帯域別 8.185 → 8.149 dB、強弱幅 10.221 → 10.210 dB。末尾は 7.782 → 7.787 dB と逆方向。鍵単位で4,096回の再標本化を行った記述的な区間は JSON に収録。幅と末尾の差は依然として大きい。聴覚上の同等性や別の楽器への適用の証拠には使わない。

~~~powershell
& $py -m research.study run A07-b1-control field b1 $env:ATELIER_LIBRARY
& $py research/tools/field_compare.py out/rd07/b1-freeze artifacts/experiments/A07-b1-control/output --out artifacts/b1-control.json
~~~

最初のフォルダーの準備は [F1 の手順](../rd07/freeze-1.md)。バイナリは新しいパスへ移しても同じ実行内容か確認する。旧版と同一の音を再現する場合は対応する Git 版を使用する。

## A09　演奏の注釈から長いイベント列を測る

[PCD R4](../reference-d.md) の既存10区間を [同じ指標](../acoustics/ensemble.md) で処理する。旧 holdout 5区間はすでに開封している。ここでは check として扱い、dev と合わせて最終評価から除く。使用するのは手元の録音と注釈のみ。製品には含めない。

[照合結果](../../research/measurements/architecture/ensemble.json)。Windows で f32ccf6 の未変更の tools/ensemble.py と同版の CLI を実行し、その結果を新しい CLI 経路・メモリ経路と比べた。各12秒の dev 535音、check 508音で、10区間すべての注釈・楽譜・実録音・書き出し WAV の SHA-256、切り詰めた重複数、採用フレーム、特徴と誤差が一致した。楽譜の改行コードは OS に依存する。この試験は同一ホストで行った。演奏の再現精度については注釈の時刻精度、欠落したペダルと強弱に制約がある。

- メモリ経路はCSVから作った60 QPM のイベントだけを対象にする。共通の時刻を小数12桁とし、同じ鍵が重なれば直前の音を新しい打鍵で切る。入力時刻が同じ場合は順序を維持する。記譜全体の検証には引き続き CLI を使う。
- 12秒を越す終端も発音し、4秒の余韻、末尾のフェード、ディザーを経た全体のハッシュを比較する。音響指標は先頭12秒に限り、44.1 kHz に変換する。ゲートは実録音から一度だけ決める。メモリ経路では合成音や楽譜を一時ファイルに出力しない。
- 以下の例は既存の実験に重ならない名前で実行する。旧版は [移行時の復元手順](migration.md) で f32ccf6 を別の場所に展開する。旧版の holdout を比べるときだけ旧コマンドの split を holdout と指定する。

~~~powershell
$cli = (Resolve-Path build-verify/Release/atelier.exe).Path
$dll = (Resolve-Path build-verify/Release/atelier_engine.dll).Path
& $py -m research.study run P1-cli-dev ensemble dev $cli --cli
& $py -m research.study run P1-mem-dev ensemble dev $dll
$mem = 'artifacts/experiments/P1-mem-dev/output/ensemble.json'
& $py -m research.verify artifacts/experiments/P1-cli-dev/output/ensemble.json $mem
& $py artifacts/recovery/f32ccf6/source/tools/ensemble.py $cli $cli --split dev --out artifacts/old-dev.json
& $py -m research.verify artifacts/old-dev.json $mem --old-ensemble candidate
~~~

## 2件の記録を対照する

`python -m research.compare <control-id> <trial-id> <new-json>` は測定時の台帳と結果のハッシュを確認してから比較する。例えば同じ dev で room のみを変えた演奏の指標差を調べられる。旧版と異なる指標・測定方法・分割、異なる演算幅、異なるエンコーディングはこの比較器では混在させない。処置によるパラメーター差やバージョン差は採否を判断する人が両方の記録で確認する。

- field と maps は従来の比較処理をそのまま呼び出し、再標本化単位と乱数シードを保持する。
- paired は速度ごとの全鍵、録音の一致、開放条件の組、窓と背景マスクを確認する。各指標の3数値は順に対照、処置、処置から対照を引いた差。
- ensemble の summary は旧比較器の出力を使い、by_id は区間ごとの対照値と処置値の組を返す。10区間から未知の演奏や楽器への等価性を推論しない。

本体内の異なる計測経路で**同一の信号が出るか**を調べる場合は research.verify を使う。比較器の一致を評価基準そのものの妥当性の根拠にはしない。

## 別の台帳で再現を調べる

同じ ID を使ったまま別の場所で一式を再実行できる。研究対象のバイナリを新しく作り、`research.study run` の末尾に `--root artifacts/replica/runs` を付ける。`decide`、`list`、`research.compare` も同じ指定を受け付ける。原本のフォルダーを複製しただけの場合は再試行に数えない。

~~~powershell
python -m research.reproduce capture artifacts/basis.json control01 trial01
python -m research.study run control01 field dev $control --root artifacts/replica/runs
python -m research.study run trial01 field dev $variant --root artifacts/replica/runs
python -m research.reproduce confirm artifacts/basis.json artifacts/replica/result.json --root artifacts/replica/runs
~~~

[照合](../../research/reproduce.py)では原本の実行・音源・結果のハッシュを残す。両側の台帳を読み出す際に開始・終了・出力の整合性を検査する。出力 JSON のトップレベル engine を除いた内容全体、試料順の WAV ハッシュ列、分割、評価実装、レンダラー、版、調整値、処置の元コミットと差分が一致した場合だけ成功する。設定から除外するのはワーカー数とビルドの完了記録のハッシュ。別ビルドや時刻、所要時間は異なり得る。実行の由来とハードウェアは各台帳で確認する。

同一 PC の同じ計算経路を主とした厳密な再現検査であり、同じ WAV を生成するインストゥルメント間のモデルの同一性や未知資料への汎化を証明しない。浮動小数点や乱数、ライブラリの差で一致しなければその差を残し、別の数値比較を実施する。実録音や WAV そのものはこの照合用ファイルに含めない。
