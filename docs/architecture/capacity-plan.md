# A03　容量比較の事前計画

2026-12-26 UTC、正式計測前に固定。[計測方法](capacity.md)と[事前査読](method-review.md)を引き継ぐ。以前の a0p、a4p、a6p は空計測のない旧形式なので混在させない。同じコミットから形式2でビルドする。各プロセスの演奏後に同じスレッドで空計測を1,024組記録し、時間の補正はしない。

## 対照

- 総合比較は A0（3d23db6）→ A08（aaebd9c）。この後の MIDI やアプリ修正は対象外。
- 構造分割の比較は A06（8962d46）→ A05（e8249c8）、主弦処理の最適化は A05 → A08。各比較を独立に2版ずつ実行し、同一条件で奇数回の順番を乱数で選び、偶数回に反転する。別々の実験の変化率を単純に足さない。
- AVX2 の compat は中間版 A04（ede6633）を含む5版、SSE2 は A04 を除く4版を各1回照合。SSE2 の A0 は CPU 判定だけを固定。SSE2 は別系列として扱い、異なる SIMD 幅の間では比較しない。

## 判定

主要入力は AVX2 daily の 48 kHz・64フレームの moving 8鍵、chord 64鍵、chord 88鍵、96 kHz・32フレームの chord 88鍵。各20対。各条件で先頭0.3秒にかかる呼出を除き、反復ごとの QPC tick 合計とスレッドサイクル合計の両方が同じ対で減った数を数える。16対以上ならその条件で改善方向がそろったと記述する。逆向きも同様。20%以上の安定した削減は両方で `5 × 候補 ≤ 4 × 対照` を同じ16対以上で満たすことを条件ごとに求める。4条件すべてで通過し、波形が一致し、各条件の全呼出合算の p99 経過時間と期限超過数が増えない場合のみ、[移行計画](migration.md)の性能投資を広く支持する結果とする。外れ値を除かず、連続ブロックを独立反復と数えない。わずかな差を統計的有意性として解釈しない。

副次評価は他の daily、AVX2 の grid 6対・long 4対・cache 6対、SSE2 の daily 6対・grid 2対。全呼出と定常時の分位点、p99.9、最大、初回と打鍵、1024フレーム境界、期限超過と連続数、仮想残量、100 ms・1秒の最大負荷、10秒区間の推移、CPU、メモリ、空計測の相対量を併記する。96 kHz・32フレームは毎秒3,000回相当で予算333⅓ µs。1 ms周期の全鍵再打鍵と500 ms周期の再打鍵、演奏に近い moving を区別する。実時間の呼出間隔、WASAPI の供給可否や実機遅延はこの連続合成から推定しない。

## 実行

[固定行列](../../research/benchmarks/capacity/formal.py)は10組、合計3,168プロセス（事前確認を除く）。使用済みの名前は再利用しない。引数なしではビルドと配線を検査し、96 kHz・32フレームの短い単音だけを照合する。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$b = 'benchmarks/capacity'
& $py -B "$b/build.py" 3d23db6 a0v2
& $py -B "$b/build.py" ede6633 a04v2
& $py -B "$b/build.py" 8962d46 a06v2
& $py -B "$b/build.py" e8249c8 a05
& $py -B "$b/build.py" aaebd9c a08
& $py -B "$b/build.py" 3d23db6 a0s2 --a0-sse
& $py -B "$b/test_capacity.py"
& $py -B "$b/formal.py"
& $py -B -u "$b/formal.py" --measure formal
$dirs = (Get-ChildItem artifacts/architecture/capacity -Directory -Filter 'formal-*').FullName
& $py -B "$b/verify.py" @dirs
~~~
