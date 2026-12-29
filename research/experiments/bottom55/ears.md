# R55b〜f　弱打で残った違い

**初動の指標は動いたが、実際に聴いたときの改善は未確認。** [底付きの2案](README.md)はいずれも保留。12鍵、同一の開発用録音群・同じ評価モデル。逆順を独立の刺激に数えない。[事前の選択](listen.md) cacfac0。GPT 6.3 Astra 10セッションが20問ずつ直接音声の受信を申告。各セッションで事前6問と混合2問の対照を全問通過。発音−40 msから全帯域で聴取、合成は現行の時刻に固定。

|案と課題|試作 / 現行 / 差なし|両順一致の試作 / 現行 / 差なし|試作−現行の95%参考区間、ポイント|
|---|---|---|---|
|longer [自然さ81–82](../../measurements/rd07/bottom55-b.jsonl)|1 / 1 / 22|0 / 0 / 10|−12.5〜12.5|
|longer [近さ83–84](../../measurements/rd07/bottom55-c.jsonl)|0 / 0 / 24|0 / 0 / 12|全て同票で評価不能|
|railOnly [自然さ85–86](../../measurements/rd07/bottom55-d.jsonl)|2 / 0 / 22|0 / 0 / 10|0〜20.8|
|railOnly [近さ87–88](../../measurements/rd07/bottom55-e.jsonl)|3 / 1 / 20|0 / 0 / 8|−8.3〜25.0|

- [longer のABX 89–90](../../measurements/rd07/bottom55-f.jsonl) は7/12と6/12。13/24のうち5鍵は両順正解、3鍵は片方、4鍵は両順不正解。A9、B15。確信度1が22件、2が2件。鍵単位で2万回の復元抽出（種4907）による95%参考区間は29.2〜79.2%。表と同様にモデル自体の依存性は含まない。識別できないという証明でも、実録判別の試験でもない。
- railOnly は弱打33・36で低音の最初の厚みやざらつきへの言及があり、両課題とも片方の順で試作が選ばれた。逆順は同票。longer の自然さも36で打撃後の柔らかさ、81で高音の余韻が指摘されたが未再現。
- 36では **基準の中盤の揺れが合成2案では弱い** との指摘が j83・84 と j88 で繰り返された。これは同じ録音の再利用。主観的な初動の評価と分けて、実録と現行の低域の振幅変動と上の部分音の干渉を調べる。今回の記述を検証用の独立証拠として再利用しない。

## 再現

`python -B -m research.experiments.bottom55.listen b artifacts/rd07/r55/a1 <new> --seed <seed>`。c〜fも同様。集計は `python -B -m research.experiments.listening.votes research/measurements/rd07/bottom55-b.jsonl` 等。名称、種、提示、回答固定、採点記録の順。後3項はSHA-256。

- b55、64355607225871650770254219226152509959、9859f5e04cbae035e3bfd41dc06ac576da458cbd7e12d6f7f8e7ffe07bfbe1ed、1cefc274076ddcc222a264a274432d7e6d4f706df6148c8279b05e740ebba6ee、f66e8ebf0fad49b0b9671e100d41c36032496aebfe5d548b4ad2d4d8d66dc83f
- c55、36870801450524447729491447597843456688、2a1123137795180c2b6e29e45c310874416b44c6734cf24dd6af7d15ba4e6792、efd14e3fb8b4665ed88ebbec5cf86c72e28af50085435855549ce6e19e16bf9d、e163fec663e07dcde79fb45841a54648ac1a82a5161cf2e856de55ec703c01ac
- d55、73999254173259220918153689056219501664、14c9d54a0e9b0e3ff5ad8051e1196bab90bb8f433401e5ec56ad5436ac9acaf1、559a2ca628b7d60666471936119e554ce2f58b29a8058b9047b176717749cb5e、17e96cce6e2f981db9acbba752a62124747eac76f6f3f9d101c61d6a3655f671
- e55、180920275070611970024720343989777796067、e12fb6aaa001dbed598c40f0c234e00b869a23874034f76c03521f6bfc43623f、09ce384a8c4b63a5dceb3d5548a55634ee3f97ec0cda27493bb65f32ff5df38b、956b370a7ce22144326e45e23691bedcd6c08ef4385d68b7c39417e8257251c4
- f55、295202371241534550450942768105250240555、e1a20eb2c1250317fc3eeb307acb3816ffdd031eaadd8ec8ee71fbe0c5ab4e48、53a83973aeb9e54362ceaf0b6701965f7dfe7634cd1a374a20904c0b127be43f、28cc2cba085ab81c25b3aff674c096d4e818381bacd89f18d7810838f92f7fba
