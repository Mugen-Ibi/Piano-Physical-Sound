
# B1　未使用の実機による一回目の外部測定

## 収録と利用条件

出典は Stefano Papetti, Federico Avanzini, Federico Fontana, [BiVib 0.9.1](https://zenodo.org/records/2573232)、[DAFx 2018 の収録報告](https://avanzini.di.unimi.it/downloads/publications/papetti_dafx18.pdf)。[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) の下で、非営利のローカル研究に限定した。演奏曲を含まない単音データのうち、Padova の Yamaha Disklavier DC3 M4 の全開の蓋、奏者位置の KEMAR、24 bit / 96 kHz の両耳録音のみ。元の録音は振幅非正規化、開始点に自動カットと短いフェードあり。残響、耳介、頭部とマイクの応答を含む。速度フィールドの下限が打鍵指令で、上限は再生用マッピング。速度12から111まで11刻みの10段、各88鍵。録音は音源・ビルド・配布物に一切含めない。

## 事前決定

- 取得時に許可する処理は配布ファイルの構造確認、展開、WAV 識別子、CRC とハッシュ検証まで。最初の統合候補をコミットして固定した後にだけ信号を測定する。旧版 539016d と同一の鍵・実測指令速度で各3秒。全880件、後から除外しない。欠損、破損、検出不能は件数・理由を明示し全数比較の成立を保留する。
- [field_study.py](../../research/tools/field_study.py) と [field_compare.py](../../research/tools/field_compare.py) は c7c257c 時点の定義。両音源とも同じ 20 Hz 高域通過後、左右いずれかの絶対値の最大の12%を初めて越える時刻を原点とする。音源単位で固定ゲイン。20–200 ms のステレオ合算パワーを基準に相対音量を追う。RMS とスペクトルで窓が異なる。帯域・スペクトルは 20 Hz–16 kHz、Hann 窓。40本の ERB 尺度の三角フィルタで時刻ごとの総パワーに対する各帯域の成分比を取り、−55 dB で床を共通化。相対スペクトルだけで減衰を判定しない。
- 主に確認するのは、5時区間の平均 ERB 誤差、850–1050 ms と 2100–2450 ms の相対音量誤差、同一鍵の強弱幅（速度111と12の20–200 ms のレベル差）の誤差。880件の平均絶対誤差を用いる。強弱幅は88組。マイクゲイン未校正のため dBFS の差を得点に含めない。末期の暗騒音に注意。プリロールが足りない場合は背景推定値を欠測とする。
- 旧版に対する移植性の警報水準を事前に置く。平均 ERB で +0.15 dB、各相対音量または強弱幅で +0.5 dB を超える悪化が1つでもあれば、外部検証上の明確な懸念とする。この値は開発上の採用を再検討する幅。聴覚的な弁別閾や等価性の基準として扱わない。全指標の方向と大きさを併記し、改善を主張する場合は個別指標名と数値を示す。
- 補助指標は打撃初期、重心の対数比、2 kHz 以上の比、うなり、左右レベル差の変動、モノ合算、各帯域の左右差・側方エネルギー・複素コヒーレンス。音域別は21–44、45–75、76–108、速度別は45以下、46–89、90以上。全比較とも同じ参照波形とマスクを要求し、鍵単位で速度群を束ねて再抽出した4,096回の百分位区間を記す。個体差と空間の違いを含む。複数検定の成功判定には使わない。
- 結果閲覧後の再設計には B1 を反復検証用として扱う。B1 単独で最終目標を主張しない。ペダル、連打、和音はこの収録では検証できない。別の蓋や同じ鍵の重複を独立試行にしない。

## 再現

展開器だけ py7zr 1.1.5 を使用。7z の分割全体は約18 GB。必要な圧縮ブロック6–11と展開済みデータのために約15 GBを確保する。ローカルの確認時は --fetch を外す。--index は音響信号を読み込まない。

~~~powershell
uv venv build-rd-ref/env
uv pip install --python build-rd-ref/env/Scripts/python.exe py7zr==1.1.5
build-rd-ref/env/Scripts/python.exe research/tools/bivib.py --fetch --index
build-rd-ref/env/Scripts/python.exe research/tools/bivib.py --fetch
python research/tools/field_study.py build-rd06/Release/atelier.exe b1 out/rd07/b1-before
python research/tools/field_study.py build-rd07/Release/atelier.exe b1 out/rd07/b1-freeze
python research/tools/field_compare.py out/rd07/b1-before out/rd07/b1-freeze --out out/rd07/b1-change.json
~~~

両方を新規ディレクトリで実行する。後者の実行ファイルには必ず該当する凍結コミットのビルドを使うこと。
