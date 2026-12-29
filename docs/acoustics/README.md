# 音響モデルを調べる

[文書一覧](../README.md)　·　[現在の音源実装](../../engine)　·　[0.7 系の実験](../rd07/README.md)

ここには音の仕組みと、各時点で検討した案を収録しています。現在の処理順は[構成と信号経路](../architecture/components.md)、配布版の採否は[検証記録](../README.md#配布と検証)から確認できます。

| 聴こえ方・現象 | 仕組みと測定 |
| --- | --- |
| 鍵盤を押してから音が立ち上がるまで | [楽器のモデル](model.md)・[最初の50 ms](onset.md)・[打鍵直後の低い響き](keybed.md)・[高音の打撃](impact.md) |
| 伸ばした音の変化 | [保持音の減衰](evolution.md)・[中音の余韻](aftersound.md)・[部分音の間の響き](strain.md) |
| 音域ごとの個性 | [低音の巻線](wound.md)・[高音のうなり](voicing.md) |
| ペダルと離鍵 | [共鳴](sympathetic.md)・[ハーフペダル](../dampers.md)・[ダンパーが戻る音](return-modes.md) |
| ピアノから客席に届くまで | [グランドの設計](grand.md)・[響板](../plate.md)・[放射](radiation.md)・[定位](spatial.md)・[残響](room.md) |
| 実録音との比較 | [測定方法](../acoustics.md)・[未調整の鍵](holdout.md)・[多声演奏](ensemble.md)・[別個体](../second_piano.md) |
