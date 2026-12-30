# Atelier の文書

[プロジェクト概要](../README.md)　·　[ソースからビルド](../README.md#ソースからビルド)　·　[研究の入口](../research/README.md)

## 演奏と編集

| やりたいこと | 読む場所 |
| --- | --- |
| Windows で鍵盤を弾く、MIDI を使う | [配布版の操作ガイド](../distribution/windows/MANUAL.md)・[機器設定と遅延](guide/windows.md) |
| グランドの内部を観察する | [全体図と1鍵の断面](../distribution/windows/MANUAL.md#グランドの中を見る)・[音源の状態](architecture/api.md)・[Windows での表示検査](../tests/desktop_probe.md) |
| 連打をコマ送りで見る | [2秒の動きの履歴](guide/windows.md#連打やペダルを見直す)・[部品どうしの動き](../tests/action_motion.md) |
| ガイドを見ながら曲の途中へ移動する | [F9 と Tab の操作](guide/windows.md#曲の構成と見どころ)・[対象曲と画面の検査](../tests/desktop_probe.md#見どころと曲の構成) |
| 同じ鍵の弦のうなりを見る | [F11 と部分音の選択](guide/windows.md#弦のうなりを観察する)・[振幅と位相の計算](../tests/desktop_probe.md#弦の重なり) |
| 打弦とペダルの効果を比べる | [弦から弦へ](../distribution/windows/MANUAL.md#ペダルと共鳴を観察する)・[打弦力の読み方](../distribution/windows/MANUAL.md#一打を残して強弱を比べる)・[《月光》全曲の打弦力](../research/experiments/touch72/README.md) |
| 譜面を書く、強弱やペダルを調整する | [楽譜の仕様](guide/score.md)・[GPT と演奏を作る](guide/composition.md)・[11曲の譜面](../examples) |
| 指を離す速さとダンパーを比べる | [操作手順](../distribution/windows/MANUAL.md#指を離す速さを比べる)・[実験と計測](../research/experiments/release152/README.md) |
| デモの解釈を聴き比べる | [0.7 の9曲の選定と聴きどころ](releases/performances-07.md)・[《月光》第3楽章の原譜と演奏](moonlight.md)・[雨上がりのホーム](guide/platform.md) |

## 製品の開発

| 変更する箇所 | 設計とテスト |
| --- | --- |
| [音源](../engine) | [全体構成と依存関係](architecture/README.md)・[物理モデル](acoustics/model.md)・[状態の受け渡し](architecture/components.md)・[係数](architecture/parameters.md) |
| [ライブラリの公開 API](../engine/include/atelier) | [C ABI と C++ の組み込み](architecture/api.md)・[SDK 利用例](../tests/sdk) |
| [Windows アプリと CLI](../applications) | [楽譜・編集・再生の境界](architecture/apps.md)・[製品の回帰テスト](../tests/README.md) |
| 音響設計 | [グランドピアノ](acoustics/grand.md)・[響板の計算](plate.md)・[放射と畳み込み](acoustics/radiation.md)・[室内反射](acoustics/room.md) |

## 配布と検証

[開発版の ZIP を作る](../distribution/README.md)　·　[公開済みのリリース](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases)

| 版 | 実装・検証記録 |
| --- | --- |
| 0.13.0 | [指を離す速さ、ダンパーの履歴、レールとの接触](releases/validation-0.13.md) |
| 0.12.0 | [同音の弦の干渉、低音のタイ、余韻付き再生](releases/validation-0.12.md) |
| 0.11.0 | [途中再生の余韻と中央ペダルの保持](releases/validation-0.11.md) |
| 0.10.0 | [見どころの案内と区間の移動](releases/validation-0.10.md) |
| 0.9.0 | [内部の履歴、受信間隔と再現性](releases/validation-0.9.md)・[音声の区切りと共鳴弦の休止](../tests/receiver_partitions.md) |
| 0.8.0 | [打弦力と共鳴、MIDI 入力、配布物の照合](releases/validation-0.8.md)・[「弦から弦へ」の観察手順](../distribution/windows/MANUAL.md#ペダルと共鳴を観察する) |
| 0.7.0 | [正式版の音源、演奏と内部表示](releases/validation-0.7-stable.md)・[11場面の聴き比べ](../research/experiments/recital07/listen/README.txt)・[連続再生と一時停止](../tests/host_continuity.md) |
| 0.7.0-beta.2 | [《月光》の新演奏、内部機構の表示と負荷](releases/validation-0.7-beta2.md)・[書き出しの照合](../distribution/README.md) |
| 0.7.0-beta.1 | [変更点](../distribution/windows/CHANGELOG.md)・[配布時の再現手順](releases/distribution-07.md)・[検証とハッシュ](releases/validation-0.7.md) |
| 0.6.0 | [弦の改良と《月光》の改訂](releases/validation-0.6.md) |
| 0.5.0 | [実録音との比較、GPU、演奏負荷](releases/validation-0.5.md) |
| 0.1.0〜0.4.0 | [初期評価](releases/results.md)・[音質と演奏応答](releases/sound-0.2.md)・[ペダルとタッチ](releases/expression.md)・[強弱編集](releases/velocity.md) |

## 音響研究と過去の記録

- [現在地と次の試聴](RESUME.md)から[研究方針](rd07/listen-first.md)、[実験計画](rd07/plan.md)、[最終試験の条件](rd07/eartrial.md)を確認できます。
- [実験の再現方法](architecture/research.md)と[研究用のファイル配置](../research/README.md)には、実験コード・測定値・テストの対応をまとめています。
- [実録音の測定方法](acoustics.md)・[グランドの出典](reference-d.md)・[別の録音での検証](second_piano.md)・[離鍵とハーフペダル](dampers.md)は計測器からも参照されます。
- [音響のテーマ別記録](acoustics/README.md)・[0.7 系の実験記録](rd07/README.md)・[構造移行](architecture/migration.md)・[以前の再開メモ](archive/RESUME-20261227-1210.md)では、保存時点のバージョンと判断を確認できます。
