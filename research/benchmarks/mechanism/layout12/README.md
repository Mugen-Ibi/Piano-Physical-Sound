# A12c b1 の実行ファイルで差が広がる理由

対象は Windows x64 の保存済み `capacity.exe`。親は 9bba692、候補は a2ad0fc。[設計](../../../../docs/architecture/frame-plan.md)・[機能検査](../../../../docs/architecture/frame-regression.md)と同じ比較。音質を優先し、追加ビルドと計時は保留した。

## 同じファイル長でも関数が移動する

両方とも 724,992 B。PE の `.text` はディスク上で双方 433,152 B だが、有効長は 433,096 → 433,032 B。`.rdata` もディスク上で双方 272,896 B、有効長は 272,436 → 272,404 B。末尾の余白が増えたためファイル長は同じになる。

COFF の実行節を先頭シンボル名で対応付け、命令列と再配置の位置・種別・参照名を比較した。無名名前空間の識別子を除くと、対象14個のうち差があるのは `piano.obj` のみ。両版に同名で残る節では `Action::Action` と `KeyProjection::init` に限られる。PE 内で再配置欄を除いた全体一致を探し、初期化の直接呼出し先も照合した。

|関数|親 RVA / 長さ B|候補 RVA / 長さ B|
|---|---:|---:|
|Action::Action|11072 / 5855|11072 / 6287|
|ActionDrive::init|なし|36928 / 904|
|DamperReturn::init|36496 / 1916|37840 / 1916|
|KeyProjection::init|38416 / 1407|独立した一致なし|
|Room::late|39824 / 2008|39760 / 2008|
|Action::next|41840 / 2002|41776 / 2002|
|Action::strike|49088 / 2293|49024 / 2293|

候補のコンストラクターは鍵への投影を取り込み、旧 `KeyProjection::init` の代わりに `ActionDrive::init` を呼ぶ。16 B 境界までの余白込みで **+432 + 912 − 1408 = −64 B**。後続の `.pdata` 831 項目は開始・終了とも −64。親 RVA [39824, 437192) を同じ位置で比較すると 377,553 B が異なり、候補を −64 B ずらして比較すると 5,690 B に減る。残った全領域の意味までは分類していない。

## 描画関数に残る差

旧 `frameHz` は 4 個ずつ 8 組の定数として分散し、候補は RVA 439648 に 128 B の連続表を持つ。SSE2 3本と AVX2 18本の全関数で、開始 RVA は −64、長さとリンク前の関数本体は同一。581 件の REL32 参照先の移動は +128 が239件、移動なしが264件、−64 が78件。対応する関数間の差 755 B はすべてこの再配置欄に収まる。関数と参照先の RVA を64で割った余りは変わらない。配置差による速度への影響、音質の優劣はこの検査からは判断できない。

将来の再検討案は、係数の所有を parameters に残して `constexpr auto localHz = frameHz;` をコンストラクター内で使うことと、`ActionDrive::init` のみを既存の `ATELIER_FORCE_INLINE` で展開して旧投影関数の境界を戻せるか確認すること。どちらも未試行。最適化でコピーが消える場合や、投影処理まで展開される場合があり、旧配置の復元は保証できない。

## 再現

リポジトリ直下で以下を実行する。`artifacts/architecture/frame12/b1/images.json` と `artifacts/architecture/capacity/a12b-b1-{base,other}/bin` の当時の PE・OBJ が必要。既存の [images.py](../images.py) と [layout.py](../../attack/layout.py) の描画関数照合を再利用する。読み取り専用で結果は標準出力へ出る。

~~~powershell
& artifacts/research-env/Scripts/python.exe -X utf8 -B research/benchmarks/mechanism/layout12/inspect_b1.py
~~~
