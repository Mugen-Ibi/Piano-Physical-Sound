# R33b/c　枠の減衰を遅くすると実測に近づくか

**全処置を保留する。** [事前規則](frame-plan.md)で判断できる Plath、Iowa、MAPS 無踏みでは、重みを固定して減衰を遅くすると、開発・反復の全群で後半と初期の比の平均絶対誤差（MAE）が増えた。枠単独で後半のパワーが相対的に増えても、合成出力では逆方向に動く打鍵がある。R32 の係数を変える根拠は得られなかった。

## R33b　同じ打鍵での誤差

[R33a](frame.md)で選んだ打鍵を固定し、R32（28792b5）を基準に6処置を比較した。40〜160 Hz 未満の A（0〜100 ms）と B（110〜260 ms）について、主量は (B−A)合成 − (B−A)実測。表は dB、差は処置後の MAE から対照の MAE を引いた値で、正なら悪化。括弧内は鍵ごとに全速度をまとめて4,096回復元抽出した95%区間（種870264）。各打鍵を等しく重み付けし、開発と反復を分けた。探索的な比較で、多重性と選別の偏りは残る。

| 群 | 分割 | 全打鍵 → 共通打鍵/鍵 | 基準 MAE | loss − base | even − weight | weight − base |
|---|---|---:|---:|---:|---:|---:|
| Plath | 開発 | 35 → 35/35 | 3.799 | +0.780 [ +0.18, +1.36 ] | +0.836 [ +0.26, +1.40 ] | −0.353 |
| Plath | 反復 | 17 → 17/17 | 3.930 | +1.070 [ +0.32, +1.86 ] | +0.913 [ +0.26, +1.66 ] | −0.263 |
| Iowa | 開発 | 28 → 15/10 | 3.824 | +0.520 [ −1.16, +2.17 ] | +0.650 [ −0.82, +2.15 ] | −0.210 |
| Iowa | 反復 | 97 → 47/33 | 3.162 | +0.861 [ +0.19, +1.55 ] | +0.866 [ +0.25, +1.50 ] | −0.275 |
| MAPS 無踏み | 開発 | 25 → 18/11 | 3.456 | +1.379 [ +0.49, +2.23 ] | +1.002 [ +0.31, +1.80 ] | −0.078 |
| MAPS 無踏み | 反復 | 19 → 11/8 | 4.810 | +1.419 [ +0.02, +2.59 ] | +1.139 [ −0.50, +2.42 ] | −0.199 |
| MAPS 全踏み | 開発 | 29 → 6/5 | 3.064 | −0.324 [ −0.65, +0.05 ] | −0.110 [ −0.24, +0.05 ] | −0.074 |
| MAPS 全踏み | 反復 | 32 → 6/5 | 4.050 | +0.175 [ −0.76, +1.93 ] | +0.374 [ −0.29, +1.80 ] | −0.163 |

全踏みは両分割とも8鍵未満で記述のみ。C5 は反復15打鍵（5鍵）すべてで背景が欠測し、共通打鍵はゼロ。Plath 反復の loss は主量の符号付き平均が −0.983 から +0.216 に近づいても、絶対誤差は4打鍵で減り13打鍵で増えた。Iowa 反復では平均も +0.592 から +1.868 に離れた。

- **各窓の悪化限度は +0.10 dB。** MAPS 無踏み反復の B は loss − base で +0.856、even − weight で +0.447。重み単独は主量が改善したが、Plath の A は開発 +0.205、反復 +0.263、MAPS 無踏み反復の A は +0.328。いずれも限度を超えた。
- **残る比較。** 判断対象の反復で even − base は +0.592〜+0.940、even − loss は −0.479〜−0.269、bottom − even は +0.087〜+0.136。棚板も変えた flash − even は Plath −0.505、Iowa +1.072、MAPS 無踏み −0.634。Iowa では改善3、悪化21、不変23打鍵。異なる楽器に共通の改善は見られない。
- **同期と出力。** 主時刻が基準から動いたのは Plath 開発2打鍵と Iowa 反復2打鍵のみで最大1サンプル相当。6%、12%、基音、合成指令時刻、左右平均、分子・分母の各±10 ms は、分子−10 ms を除き表と同数。分子−10 ms は Plath と Iowa の合成側で前置きが足りず両分割とも0件、MAPS は表と同数。対応できた全条件で判断対象の減衰2比較は悪化した。分子+10 ms で重み単独は Iowa 反復 +0.020、MAPS 無踏み反復 +0.210 に反転し、Plath 反復の flash − even も +0.758 に反転した。
- **分母だけの移動。** Plath 反復の loss − base で B の MAE 差は主条件 −0.130 から分母+10 ms で +0.012 に変化した。各音の B−A では分母が消え、全群で変動は保存精度の 0.00001 dB 以内。保存値は全帯域基準の相対量で、絶対音圧は復元できない。

## R33c　合成出力で起きる干渉

10鍵 × 3速度の30条件に無踏み・全踏みを適用し、各6処置の計360出力を確認した。48 kHz、指令前100 ms、保持400 ms。以下は棚板を励起した各ペダル17条件の **合成 B−A の変化**（dB）。負は後半が相対的に弱くなった件数。反転は放射後の棚板だけを −5、−2、+2、+5 ms ずらしたいずれかで処置差の符号が0 ms と逆になった件数で、各条件を一度だけ数えた。遅延の最適化は行っていない。

| 処置差 | 単独成分の範囲 | 無踏みの合成範囲 | 負 / 反転 | 全踏みの合成範囲 | 負 / 反転 |
|---|---:|---:|---:|---:|---:|
| loss − base | 枠 +3.116〜+3.662 | −0.593〜+3.915 | 12 / 9 | −0.260〜+3.924 | 7 / 4 |
| even − weight | 枠 +3.118〜+3.655 | −0.558〜+3.748 | 13 / 10 | −0.244〜+3.754 | 9 / 6 |
| flash − even | 棚板 +5.316 前後 | 約0〜+5.370 | 0 / 6 | 約0〜+4.323 | 0 / 6 |

全6処置で、枠と棚板の交差項は各ペダル17件すべてで A が正、B が負。残りの経路との交差項は打鍵やペダルで符号が変わる。短窓での比を枠の損失率に一意に対応付けられない。この内訳は合成モデル内のもので、実機の各部の音圧や接触時刻は未観測。

- 全360件の最大ピークは0.45516、移動後も0.45525未満（保留境界0.68）。加算の最大絶対誤差は 2.254×10⁻⁷ 以下、残差 RMS 比の最大は −127.09 dB（基準 2×10⁻⁵ 以下かつ −80 dB 以下）。5時刻・両窓で自己3項と交差3項の和の誤差は自己項和の 9.61×10⁻¹⁶ 以下。0 ms の直接計算との記録上の最大相対誤差は 5.62×10⁻¹⁶ 以下。
- 棚板を励起しない13条件 × 2ペダルは鍵43、84の全速度を含み、保持時の even と flash の出力ハッシュが全件一致。鍵71以上の12条件は離鍵後1,728サンプル（36 ms）で戻り、他の18条件は戻りなし。ペダル支援時の kick は無支援の約0.57倍。再打鍵による取り消しと支援前後の衝撃一致は[元の単体検査](../../research/experiments/frame_trace.cpp)の実行時条件で、個別の試行値は JSON に残らない。ダンパー着地や離鍵音全体は未評価。

## 再検証の範囲

[集計 JSON](../../research/measurements/rd07/r33bc.json)の `inputs` に6入力の SHA-256 を収録した。`comparisons` の名前は対照‐処置の順で、`change` は A、B、主量の MAE 差。`methods.changes` は `pair_order` 順の主量の差で、0件は値を省いた。`cross_signs` は `cross_order` 順の負・正の件数。

[集計器](../../research/experiments/frame_report.py)は R26 移植記録（aaebd9c、5条件 × 開発36・反復18の計270出力）を R26 の報告ハッシュと照合した。R33b の全集計を保存行から再計算し、さらに主条件の MAE 差を整数単位で検算。R33c は保存済みの項、出力ハッシュ、残差記録を照合した。原音、DLL、波形からの再測定や聴取は実施していない。PCD、短打、連打、解除、初期衝撃の再現性、独立評価を含む後段の採用条件は未通過。

再検証にはローカルの `artifacts/rd07/r33/{port,dev,check,trace}.json` と測定時のソース・依存関係が必要。集計 JSON 単体から打鍵別の結果は再生成できない。リポジトリ直下で次を実行する。新規出力には `--verify` を外して未使用の保存先を指定する。

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
artifacts/research-env/Scripts/python.exe -B -m unittest discover -s research/tests -p frame_report_analysis.py
artifacts/research-env/Scripts/python.exe -B -m research.experiments.frame_report --verify research/measurements/rd07/r33bc.json
```

### A12 以降に旧試験を再現する場合

`frame_trace.cpp` の引数を共通の回転型でも使用できるようにしたため、新版を使うと旧 R33c の保存ハッシュ検査が正しく失敗する。逆に、現行ソースや保存値を上書きして通過させてはいけない。2026-12-27 に旧プローブを含む 9bba692 で次の手順を検査した。5テスト成功、R33b/c は `d0fdec66752ccfa97e0b1378123ab92b7db046141b77b130e686a106bc6e3578` に一致。旧開発・反復の既知の個票4本をコピーした。この復元手順は未使用データを必要としない。

~~~powershell
$ErrorActionPreference = 'Stop'
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
$old = 'artifacts/recovery/r33-prior'
if (Test-Path -LiteralPath $old) { throw 'Choose an unused directory' }
git worktree add --detach $old 9bba692529d84fd36135f8cb374e3213f2c48745
if ($LASTEXITCODE) { throw 'Checkout' }
$dst = Join-Path $old 'artifacts/rd07/r33'
New-Item -ItemType Directory -Path $dst -ErrorAction Stop | Out-Null
foreach ($name in 'port','dev','check','trace') {
    $from = "artifacts/rd07/r33/$name.json"
    $to = Join-Path $dst "$name.json"
    Copy-Item -LiteralPath $from -Destination $to
    if ((Get-FileHash $from).Hash -ne (Get-FileHash $to).Hash) { throw 'Copy' }
}
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
Push-Location $old
try {
    & $py -B -X utf8 -m unittest discover -s research/tests -p frame_report_analysis.py
    if ($LASTEXITCODE) { throw 'Tests' }
    & $py -B -X utf8 -m research.experiments.frame_report --verify research/measurements/rd07/r33bc.json
    if ($LASTEXITCODE) { throw 'Mismatch' }
} finally { Pop-Location }
~~~
