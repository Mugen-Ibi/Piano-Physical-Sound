# 0.7 系の音響研究

[現在地と次の試聴](../RESUME.md)　·　[研究用コードとテスト](../../research/README.md)　·　[測定原本](../../research/measurements/rd07)

現在のツリーでは計測器と測定原本は `research/` の下にあります。当時のパスや計測コードのハッシュを使う場合は、[過去の実験を再現する手順](../../research/README.md#過去の実験を再現する)を参照してください。

## 最初に読むもの

- [試聴を起点にした研究方針](listen-first.md)を優先します。[当初の計画](plan.md)には当時のブランチ名やデータ分割が残っています。
- [開発・反復検証・未使用データの区別](freeze-1.md)と[最終試験の条件](eartrial.md)を確認します。実験の保存と製品への採用は個別に記録しています。
- [第1期](phase-1.md)・[第2期](phase-2.md)・[第3期](phase-3.md)は初期の判断をまとめた記録です。後期の結果は[再開メモ](../RESUME.md)から各実験フォルダーへ辿れます。

## 研究テーマから探す

| テーマ | 主な記録 |
| --- | --- |
| 録音と比較条件 | [MAPS](maps.md)・[BiVib](bivib.md)・[B1 初回結果](b1-result.md)・[ペダルの対比較](paired-pedal.md) |
| 打鍵と弦の接触 | [ハンマー](hammer.md)・[接触計算](contactsolver.md)・[強弱と初速](velocitylaw.md)・[弱打](weak-response.md) |
| 連打と離鍵 | [再打鍵](restrike.md)・[離鍵](release.md)・[2打の試聴](weak-listening.md)・[再打直前の低音](../../research/experiments/carry60/README.md) |
| 音色と響き | [低音](bass-detail.md)・[近接反射](room.md)・[ペダル](pedal.md)・[響板](flexplate.md)・[音圧補正](trim.md) |
| 計算精度と負荷 | [測定方法](performance.md)・[初回ブロック](first-block.md)・[倍精度の範囲](precision-result.md)・[SSE2](sse-result.md) |
| 公開デモの比較 | [選定計画](../../research/experiments/demo07/plan.md)・[比較記録](../../research/measurements/demo07)・[配布した9曲の判断](../releases/performances-07.md) |

過去の実験を再現する場合は、各記録で指定したコミット、パッチ、入力履歴を使用します。旧版の `src/` やビルド先は当時の構成を指します。[現在の製品ビルド](../../README.md#ソースからビルド)と[実験記録の再現手順](../architecture/research.md)も参照してください。
