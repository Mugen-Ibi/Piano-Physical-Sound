# R39u　AVX2 位相127におけるリンク配置の対応試験

[R39q・r・s](sse-result.md) の警報と統合保留を維持する。これは [R39t の静的検査](../../research/benchmarks/attack/layout/README.md) で分けた構成を、同じ時間帯と入力で比較する探索試験。計時前に [手順](../../research/benchmarks/attack/relocation/trial.py) と本計画を固定する。原記録との合算、再試行での判定変更、製品への採用判断は行わない。

## 問いと比較

同じ巡の各構成で、全90,000コールの期限超過数を B から A を引いて Δ とする。主対比 D は Δoriginal − Δpad。正なら参照先まで揃えた条件で超過の増分が小さい。正負とも報告する。観測単位は対、時間的なまとまりは隣接2巡。90,000個の独立試行とは扱わない。

|対|A と B|切り分ける内容|
|---|---|---|
|original|R39q・r で実際に使った 3433956 と 9508a84 の capacity.exe|当時の実行物での今回の差|
|archive|A の probe で各ライブラリを再リンク|元の .text を保持した再リンクの影響。wide render の位置差は 64,144 B|
|order|共通部と wide を先に直接リンク|18関数の RVA が一致。455参照中54箇所だけが同位置|
|pad|order の A に 64,128 B 追加|18関数の命令列と455直接参照先が一致|
|self|original の A を両側で起動|同一経路の順序差と変動|

D は original−archive、archive−order、order−pad の各 Δ 差に分解する。最後の項は (padA−orderA) − (padB−orderB)。この二つの水準差も巡ごとに保存する。A側は同じ計算で参照先などを動かした比較。B側はパスが異なり PE 全体の SHA-256 が同一の負対照。これらは同巡内の離れた起動で、同じデータを再利用する。独立な検証とは数えない。

## 配置と手順

- Windows x64、Python 3.13.14、MSVC 195237032、QPC 10 MHz。機器出力なし。専用時間に、ビルド、別の測定、重いバックグラウンド作業を避け、1プロセスずつ実行。優先度・CPU割当・電源設定は変更しない。専用状態の確保は実行者が行う。フラグによる自動制御はない。
- AVX2 のみ。R39q の repeat127、96 kHz、64フレーム、88鍵、60秒、120回の全鍵再打。A11 の合成イベントを A03 の run.execute に渡す。全起動で入力 SHA-256、PCM SHA-256、実行物、幅、タイマー、コンパイラ、再生時の割当・解放ゼロを検証。基準は [R39r long](../../research/measurements/rd07/r39r-long.json) と [R39t](../../research/benchmarks/attack/layout/evidence.json)。PCM は保存しない。
- seed 3959。5対を1巡、12巡で120起動、10,800,000コール。旧記録の約23.6秒/起動から入出力を含め約49分を見込む。各巡は全対 AB または全対 BA。隣接2巡で10起動の順を完全反転。6組中3組ずつ AB 開始と BA 開始。5対を乱順にして5種類の循環移動と無作為に重複させた1種類を乱順で割り当てる。各対は各向きで全5位置を通る。巡内の向きを揃え、共通の先行効果が D に及ぼす影響を抑える。直前の実行物の影響は残り得る。
- 計時の事前選別・途中集計・早期終了・外れ値除外・不足分の補充なし。完走1回を対象とする。中断や整合性エラーは未完扱いとし、記録を残す。やり直す場合は別名で全巡を取り直し、理由を明記する。

## 集計と解釈

1. R39q と同じく ticks × 96,000 が hz × 64 を厳密に超えた回数を全区間で数える。各対の総数、増減対数、各巡の符号付き差、AB・BA 別の分布を残す。主対比 D は隣接2巡ごとの平均6個とその中央値を中心に、12巡の合計・平均・中央値、両向きの値を併記。自己対照と B 側の揺れ、巡の偏りも確認する。
2. [R39s](../../research/benchmarks/attack/locations.py) と同じ打鍵・直後1～4・5～15・離鍵・その他と境界別の片側・共通超過を検算する。先頭打鍵は first。0.3秒以後の平均と p99 の経過時間・サイクルは R39q と同じ対応変化率で集計。各条件の flags は旧規則を参考表示するだけで、D の判定には使わない。
3. 両方向と複数組で一貫するか、どの分解項と窓に差が集中するかを記述する。方向が割れる場合や対照と同規模の差では切り分け困難とする。過去の差は1対当たり平均 +0.75件と +4件で、各対 −13～+9件。12対でも同等性や小差の検出を保証できない。共通コードの残差、ASLR、キャッシュ、周波数、OS割込みは分離できず、因果・機器の欠落率・他環境への一般化は主張しない。

## 実行

リポジトリ直下。旧ビルドと artifacts/rd07/layout39/final の実行物が必要。check と単体試験は計時しない。

~~~powershell
$trial = 'benchmarks/attack/relocation/trial.py'
python -B benchmarks/attack/relocation/test_trial.py
if ($LASTEXITCODE) { throw 'test' }
python -B $trial check
if ($LASTEXITCODE) { throw 'check' }
~~~

専用時間に空いている新規名で実行する。初回の集計結果は artifacts/rd07/relocation39/final.json。再集計は下記の Python 呼び出しで保存済み要約と照合できる。

~~~powershell
python -B $trial record final --exclusive
if ($LASTEXITCODE) { throw 'record' }
python -B $trial replay final
if ($LASTEXITCODE) { throw 'replay' }
python -B $trial verify final
~~~

plan.json に順序・環境・入力・実行物・スクリプト・計画の識別情報、runs.jsonl に各起動の時刻とメタデータ、samples.bin に各起動90,000件と空計測1,024件の tick・cycle を保持する。done.json は完走後の3ファイルの SHA-256。再集計には当時のハーネス、計画、実行物、ビルド情報が必要。原記録を上書きしない。
