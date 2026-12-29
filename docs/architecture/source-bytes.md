# 計測コードの改行を含めた復元

原記録は実行したファイルそのものの SHA-256 を使う。Git の `.gitattributes` はテキストを LF に揃える。一部の当時の作業ファイルは末尾や追記位置などに CRLF を含む。記録を取り直すことなく、[改行位置と元のハッシュ](../../research/measurements/rd07/byte-map-6de8663.json)から、Git の同じコミットとその時点の作業ファイルを区別できる。計測後に編集した過去の版まで復元する機能はない。対象は記録した時点で実在した追跡済みファイル。

2026-12-27 05:00 UTC。6de8663 から以下を再構築。CMakeLists.txt と applications、benchmarks、docs、engine、research、tests、tools の計1,018ファイルのうち109件に改行差があり、復元と作業場所の全バイト照合に成功した。R41k の6検算は復元した trace41 ディレクトリを読み込ませても全て成功。Git への保存時には元の改行を表現する差分だけを追加し、既存の計測ハッシュは維持した。演奏例、録音、ビルド、測定結果、未追跡の作業はこの復元の範囲外。

[R45c と R46b の記録時の追加台帳](../../research/measurements/rd07/byte-map-fbc7479.json)は fbc7479 の1,042ファイル、改行差120件。以下の $m を差し替えて使用する。R46b の新規試行先を分離する前の実装を含むため、原本のある作業場所で古い check.py は実行しない。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$m = 'research/measurements/rd07/byte-map-6de8663.json'
& $p -B -m unittest discover -s research/tests -p source_bytes_analysis.py
if ($LASTEXITCODE) { throw 'tests' }
& $p -B -m research.framework.source_bytes verify $m
if ($LASTEXITCODE) { throw 'verify' }
# 必要な場合は未作成の出力先を指定
& $p -B -m research.framework.source_bytes export $m artifacts/rd07/byte-map/next
if ($LASTEXITCODE) { throw 'export' }
~~~

verify は指定コミットを Git から読み、保存された差分をメモリ上で適用し、パス順のファイル名と各ファイルのダイジェストをまとめて照合する。export はこの確認後、新規ディレクトリにだけ書き出す。出力は当時のコードを取り出すための資料。元の計測で入力や作業場所を固定している場合は、その実験の指示に従う。

原本が保存済みの R41k を検算する場合、下記は上の出力を使用する。再生も再ビルドも行わない。R41d と k1 の保存物、共通ツールと当時の検算環境を使う。

~~~powershell
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
@'
import sys, runpy
from pathlib import Path
from research.framework import provenance
root = Path('artifacts/rd07/byte-map/next').resolve()
# Keep the current artifact root while loading the original benchmark modules.
sys.path.append(str(root))
from benchmarks.attack.trace41 import collect
if root not in Path(collect.__file__).parents:
    raise RuntimeError('wrong study code')
for mod, flags in [('study','verify'), ('roots','--verify'), ('recount','--verify'),
                   ('seed_analysis','verify'), ('seed_analysis','verify --individual'),
                   ('replay_math','verify')]:
    name = 'benchmarks.attack.trace41.' + mod
    sys.argv = [name, 'k1', *flags.split()]
    runpy.run_module(name, run_name='__main__')
'@ | & $p -B -X utf8 -
~~~

次回新規の台帳には `record` と未使用の JSON 名を渡す。対象の追跡ファイルが当該 HEAD のテキストと改行以外で異なる場合は停止する。改行が同じなら追加記録自体不要。原則として新規の計測器を初めて動かす前に改行を統一する。実行後のファイルはそのまま保管する。
