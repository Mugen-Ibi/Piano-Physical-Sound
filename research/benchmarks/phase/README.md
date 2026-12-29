# A11 の追試

[事前計画](plan.md)、[結果](result.md)、[A03 の再点検](review.md)、[保存集計](a11.json) は元の計時時点のもの。旧配置は `artifacts/architecture/a03-review`。スクリプトと計画を保管用にこのフォルダーへ移した。以下は保管後の呼び出し例。各出力先は新しい名前を使う。

[A03](../../../docs/architecture/capacity.md) の a0v2、a05、a08 と formal 一式を先に用意する。Git に保存した集計とバイト比較できるのは、同じ原計時記録を再集計する場合に限る。新しいビルドで取り直した計時は元と混ぜない。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$src = 'research/benchmarks/phase'
$d = 'artifacts/architecture/a11-new'
& $py -B "$src/test_a11.py"
& $py -B "$src/a11.py" a03 "$d/check" --prefix formal
& $py -B "$src/a11.py" measure "$d/measure"
& $py -B "$src/a11.py" replay "$d/first" --src "$d/measure" --historical "$d/check/a03-detail.json"
& $py -B "$src/a11.py" replay "$d/second" --src "$d/measure" --historical "$d/check/a03-detail.json"
& $py -B "$src/publish.py" "$d/check" "$d/measure" "$d/first" "$d/second" "$d/summary.json"
~~~

各段階が正常終了したことを確認して進む。元の生データがない環境では `measure` と `replay` だけを実行できる。後者の `--historical` を省略する。計時には専用の時間を確保し、再ビルドや別の合成を重ねない。`publish.py` は過去の超過数などの出所を照合するため、別の計時を登録する汎用集計器には使わない。
