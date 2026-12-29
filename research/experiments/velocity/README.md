# R37d 初打の強弱幅と明るさ

[事前計画](plan.md)・[結果と限界](results.md)・[主集計](summary.json)・[補助集計](steps.json)。R32 28792b5 のみ、Windows x64、Release、AVX2、標準設定、C ABI 48 kHz。製品変更、音響係数の探索、機器出力は行わない。

## 対象と再現

MAPS 0.5 ENSTDkCl（Emiya、Badeau、David）の既知開発NO90件、BiVib 0.9.1（Papetti、Avanzini、Fontana、[配布元](https://zenodo.org/records/2573232)、CC BY-NC-SA 4.0）の既知B1蓋全開グランド880件。非営利研究のみ。各楽器を独立に記述した。個別音声・MIDI・個票・バイナリは配布しない。research/tools/maps_study.py、research/tools/field_study.py、research/tools/cohort_report.py のあるリポジトリ直下で、元の既知資料および out/rd07/mapsdevr32 のNOファイル名リストが必要。新しい作業先を用い、移動後は $pack を変更する。

~~~powershell
$pack = 'research/experiments/velocity'
$work = 'artifacts/rd07/dynamic37/repeat'
$py = 'artifacts/research-env/Scripts/python.exe'
& $py -B "$pack/model.py" $work
& $py -B "$pack/study.py" $work
& $py -B "$pack/summary.py" $work
& $py -B "$pack/steps.py" $work
~~~

B1は配布ブロック6〜11の順序付き既知ハッシュと各録音のSHA-256を確認する。MAPSはNOと開発用鍵を開く前に照合し、単一打鍵のMIDI・CCを使う。元資料の指紋は各集合内の処理順にWAVのSHA-256小文字と、MAPSのみMIDIのSHA-256小文字を1件ごとに連結し再ハッシュ。モデルと事前計画のハッシュには改行が含まれる。

## モードと検査量

文字順 B S K C T D A G L。Bは基準、Sは初速だけを同鍵64基準の指令比例に変更、Kは硬さだけ同鍵64に固定、CはKに加えて押し込み量を初速比で規格化し接触力をその比で戻す。Tは弦の高域放射係数 tint だけ同鍵64固定、Dは room 戻りなし、Aは機構・近接のみ、Gは発音弦と受動弦のみ、Lは保護器前。AとGはそれぞれ保護器を通る。音量・明るさを揃える追加処理なし。Cでも弦・機構・損失等の依存は残る。Sで初速を変えると後続の初速依存処理も変わる。既定のユーザー操作では出せない識別用の対照を含む。

summary.json の集合別 P-F は強−弱、12-111 は111−12。all、bass、mid、high、ped0/1（MAPSのみ）。delta のみ先頭に実録、続くモデルの順は modes。指標は20–200 ms dB、同窓の2 kHz以上電力割合 dB、重心 log2 Hz、0–20 ms対20–200 ms dB、220–400 ms dB、ピーク対20–200 ms dB。最後はデータ長に左右されるため基準Bと実録以外の比較には使わない。各鍵ごとの差の中央値。error は対実録差、absolute は絶対誤差、both は最初の2項の絶対誤差が同時にBより小さい鍵数。erb は40帯域の組成差の強弱間変化の絶対誤差平均（各帯域−55 dB床）、highErb/lowErb は各端単独の組成誤差平均を鍵間で中央値化。motion は B S K C の初速比・実効硬さ比・力積比（20 log10）と等価持続時間の差 ms。timing は強・弱順のA−Gの各12%ピーク到達差 ms。alt は時刻感度の最初の2指標の絶対誤差、extreme は鍵・強弱の指令・最悪例の符号付き差。

noise は背景が取れた組数とその組での絶対誤差2項、仮想加算後の同2項。各録音の初打を1とした背景電力を合成の初打にも加える感度分析。高域は背景RMSに同じ窓のHann高域割合を掛けた近似。clean、cleanHi は両端が全域または高域で背景を20 dB以上上回る組数と絶対誤差2項。steps.json は事後の層別確認。音域の最低鍵を見出しに使い、指令の最小・中央値・最大、実録/B別の初打dBFS・高域割合・クレスト・立ち上がりの各中央値、A−G時刻差、各モデルの高域割合の絶対誤差中央値、B1の隣接層での実録/Bの初打・高域変化と初打逆転件数を記録。

## 後続試験との共有

[observations.py](observations.py) の開発録音と測定関数を R37d、[R38d](../../../docs/rd07/coupled-audio-plan.md)、[R40a](../harmonics/README.md) で共有する。元の全970個票の [R37d 再現](../../measurements/rd07/release-observations.json) と [R40a 再ビルド](../../measurements/rd07/harmonic-rebuild.json) を確認した。R40a の original_binaries は旧ビルドとの照合であり、新しいビルドでの false は想定したもの。個票の照合からはバイナリや計算条件に関する項目を削除していない。

後続の打弦比較は [compare.py](compare.py) で既知の個票と入力の全ハッシュを確かめ、新しい候補を同じイベントで合成する。背景や検出時刻を基準から借りる部分と、候補ごとの検出による感度比較は別々に返す。[contrasts.py](contrasts.py) は単一の鍵とペダルに対応する強弱を作り、[field.py](field.py) は R32 の共通処理で他機種への影響を検査する。対照と各処置は独立 DLL。各モデル・各実験で入力、実装識別、集計法、採用判定は別に保存する。
