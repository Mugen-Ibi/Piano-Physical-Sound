# R40a　弱打で残る線と広帯域成分

[事前計画](plan.md)・[開発結果](results.md)・[集計と同一性](summary.json)・[スペクトル計算](lines.py)。既知の MAPS 0.5 ENSTDkCl（Emiya、Badeau、David）開発用通常打鍵90件と、[BiVib 0.9.1](https://zenodo.org/records/2573232)（Papetti、Avanzini、Fontana、CC BY-NC-SA 4.0）B1蓋全開グランド880件。非営利の研究用。楽器間の集約はしない。元資料と音声・個票・ビルドは添付しない。

## 再現

リポジトリ直下、Windows x64、Release、AVX2、標準設定、合成48 kHz。既存の [R37d](../velocity/README.md) の作業先（baseline、probe、rows.jsonl、summary.json、steps.json）と同じ既知資料が必要。R37d を再実行した場合は `$prior` にその作業先を指定する。R40a の `$work` は毎回新規のディレクトリを使う。元の pack や R40a 個票は不要。

~~~powershell
$env:OMP_NUM_THREADS = $env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = '1'
$py = 'artifacts/research-env/Scripts/python.exe'
$prior = 'artifacts/rd07/dynamic37/run'
$work = 'artifacts/rd07/dynamic40a/port-repeat'
& $py -B -m research.experiments.harmonics.selftest
if ($LASTEXITCODE -ne 0) { throw 'Detector checks failed' }
& $py -B -m research.experiments.harmonics.probe $prior $work
if ($LASTEXITCODE -ne 0) { throw 'R40a reproduction failed' }
~~~

[selftest.py](selftest.py) は資料不要の検出器試験。[probe.py](probe.py) は R37d の個票・集計と隔離ビルドを照合し、同じ [打鍵と測定](../velocity/observations.py) で B・A・G を再計算する。[summary.py](summary.py) は主集計と事後の床の確認を行う。移植前の主集計と床の集計をこのディレクトリに保存した。計画と結果は改行を LF に統一し、末尾の空行を除いた。主集計の identity.sources は改行を含め原試験時の値。移植版のソースと実行時に使った DLL の SHA-256 は作業先の identity.json に記録する。

照合では Windows の元の個票形式（CRLF）の SHA-256、R37d 個票と資料の指紋、主集計の両機体全項目、床の集計全項目の一致を要求する。JSON はキー順と空白に依存しない。ソースとビルドの識別情報は数値比較から分け、DLL の原試験との一致を original_binaries に記録する。再ビルドや環境の違いで DLL や浮動小数点の結果が変わる場合がある。照合完了時のみ作業先に verified.json を作る。ここでの blind は同じファイルからの独立再検出を指す。評価対象は既知の開発資料に限る。

## 計算

R37dと同じ時刻合わせの後、初打20–200、220–400、420–600 msの各窓、別に0–40 ms。20 Hzハイパス、Hann、左右の二乗和を用い、長さ1秒にゼロ詰め。1 Hzは評価点の間隔で実効分解能ではない。H は2〜16 kHz、U は当該鍵の平均律基音の1.5倍以上16 kHz未満。どちらも初打20–200 msの20 Hz〜16 kHz電力で規格化。Bは標準、Aは機構と近接、Gは発音弦と受動弦。A・Gは各々の出力保護器を通し、開始時刻・規格化分母・強打のアンカーはBと共有。経路間の干渉を無視できないため単独電力の和は全体と一致しない。

[計画](plan.md)のとおり中心11ビン、両側計12ビン。局所床の予測量は両側の合計×11/12。強打の初窓の局所峰で、第2窓も同じ中心で6 dBを超えるものがアンカー。中心周波数は窓間で動かさない。選択した電力は中心から予測量を引く。対照は+37 Hz、同じ録音の弱打からも独立にピークを再検出する。位相検査は左右の複素ベクトルの内積の位相から窓間0.2秒の進みを引き±60度以内。周波数の推定誤差や複弦の干渉でも落ちる。低次の伸張モデルは公称基音±4%の101点と伸張係数0および10⁻⁶〜0.04の対数140点で、1〜16次の最近接中心との差が6 Hz以内のものを線形に重み付けし総和を最大にする。基音近傍で強い候補があればその±2 Hzに制限。5 Hz以内が2本以上の場合に6 Hz以内を対応ありとする。上位次数にも外挿する。強打上での整合は実測のモード番号を保証しない。

注入は2317〜7517 Hzの6箇所。各点ごとに左右同相の指数減衰（時定数300 ms、初窓で規格化）を複素スペクトル上で正負両周波数を含めて加算し、2窓とも6 dB以上か検査。原録音に上書きせず、独立に1成分ずつ試す。固定強度の静かな減衰正弦波についての感度であり、うなりや雑音の検出力とは異なる。

## 集計の読み方

summary.json は機体、強弱、音域、帯域の順。音域 bass 21–44、mid 45–75、high 76–108。各鍵を1件とする。通常の配列は実録、B、A、Gの順。時間配列はその内側が各窓。level、window、attack、floor、detected は相対電力dBの中央値。floor は帯域内のFFT電力中央値をビン数倍した参考量。decay は最後と最初の差、mech はA/BとG/Bの電力比。countsに対応する candidates は強打候補、2窓検出、位相条件も通過、ずらした対照数、その検出、独立再検出数、2〜8次候補、その検出の順に合計。occupancy は2窓検出が1本以上あるファイル数。share は2窓検出の初窓超過電力／帯域電力、fraction は初窓のみで検出、ownShare は独立再探索、brightLine は伸張モデルとも整合した2窓検出の割合。割合はファイルごとの中央値。

gap（帯域全体）、persistent（2窓検出）、stable（さらに位相条件）、blind（独立再検出）、adaptivePhase（独立再検出と位相条件）、harmonic（伸張モデルとも整合）、partial（同2〜8次）、newGap（窓ごとの検出）、remaining（初窓検出を除く残り）、excess（6 dB閾値なし）、blindDecay（最後の窓の帯域全体）は、実録とBで両方が正の件数、B−実録のdB中央値、負の件数。未検出を−∞として比較しない。excessCases は全体で実録のほうが強い件数、うち初窓検出の線形電力差が全体の差の半分を超える件数。extreme は不足最大、過大方向最大の鍵・両レベル・share。same はMAPSの強打とペダル一致。inject は中心一致・8 Hzずれごとに無添加、−40、−60、−80 dBの検出数。

事後の floor.json は中音の実録を各鍵ごとにR37dの初打RMSで近似換算した25、50、75百分位。列は初打全域、3窓の床、初窓と最終窓の高域全体。strongWeak は強−弱、mediumWeak は中−弱（B1は56−12）。
