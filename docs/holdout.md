# 未調整の鍵による音響比較

第7版までに確認した A・B・C・F の結果を参考にして音源を変更する場合、新たに D1〜D7 と G1〜G7 を比較用に取っておく。[アイオワ大学のピアノ単音](https://theremin.music.uiowa.edu/MISpiano.html)から各鍵 pp・mf・ff の3強度、合計42件を選んだ。[測定値とハッシュ](../measurements/acoustic-iowa-test.csv)を記録し、合成用データからは分離した。鍵は既存の2群と重複しない。同じピアノ、同じ収録環境の中での汎化をみる試験で、別個体への適合性は測れない。

## 比較の手順

1. 比較結果を見る前に採用候補のソースとビルドを固定する。音響設計、定数の調整には従来の2群だけを使う。
2. [測定手順](acoustics.md)と同じ Python 環境で次のコマンドを実行する。例の `previous` と `candidate` は未使用の実行名に置き換える。前版の実行ファイルと候補版の実行ファイルを区別し、同じ音源を2回比較しないよう注意する。

~~~powershell
python tools/acoustics.py --test-set --fetch
python tools/acoustics.py --test-set --run previous --exe dist/Atelier/atelier.exe
python tools/acoustics.py --test-set --run candidate --exe build/Release/atelier.exe
python tools/acoustics.py --test-set --report previous candidate
python tools/acoustics.py --test-set --listen candidate listener2
~~~

3. `measurements/acoustic-<実行名>-test.csv` に全件を残す。従来の方法と同じく録音の音程が推定できない場合や平均律から55セントを超えて外れる場合は集計しない。部分音と非調和性の推定ができないケースもあるため、指標ごとに件数を添える。特定の鍵や強度の問題を平均値だけで判断しない。
4. 試聴は D1、G1、D2、G2、D3、G3、D4、G4、D5、G5、D6、G7 に pp、mf、ff を順に4回割り当てた12組。鍵と強度の組合せは固定し、出題順と実録音の位置だけを無作為化する。回答は `build/reference/listen-listener2/responses.csv` に記入し、`python tools/acoustics.py --score listener2` で採点する。事前に正解ファイルを開かない。暗騒音やマイク特性で区別できる場合があり、聴取条件と判断者が人か AI かを記録する。
5. この結果を受けて調整した版では、D・G 群も開発データになる。未調整の鍵として再利用せず、追加の音名や別のピアノで再度確認する。
