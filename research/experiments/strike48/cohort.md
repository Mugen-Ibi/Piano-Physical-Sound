# R48a　現行音源の聴取用再生成と照合

2026-12-27 07:39 UTC。各奏法1件の疎通後、全体の再生成前に固定。これは旧データの再検査で未知群の試験ではない。

- 音響基準は 343395634626770e59993156249754617a36f763。[R45f](../velocity/compliance45/plan.md) の無変更対照ビルドを初期化し直し、同一タイムラインを AVX2・48 kHz・両チャンネル・標準設定でレンダリングする。既知の [MAPS ENSTDkCl](../../../docs/rd07/maps.md) 開発演奏を読み、通常90、短打90、同音連打28、同時打鍵194を網羅。配布物に実録音を含めない。
- MIDI note-off と CC64 を別に使う。実録と合成それぞれ初打だけで整列。20 Hz の処理、アタック、実録の信号強度による窓選択、ERB、離鍵と再打の立上りは旧 M1 の定義。フラグを保持する。初期の音量差を保存し、打鍵間の強弱を変えない。各演奏は R32 保存値と全指標・全長 PCM24 ダイジェスト一致が必要。無変更対照での不一致や欠落は保留、原因を確認する。
- 旧 06・F1・R32 の402件の測定原本は、既知の M1 聴取時点の照合値で固定。同じ録音・MIDI・強度・ペダルを検査し再集計。順序逆転の過去回答を独立刺激とは数えない。新しい聴取は [R48b](listen.md) の別計画で行う。機構、音響モデル、評価定義はこの比較のためには変更しない。
- エンジンと旧版設定は R45f の model・start・finish を参照。新しく生成した連打は量子化後のまま可逆の float32 配列に保存する。分割、録音・シミュレーションの識別と照合、原本、失敗ケースは Git の外の専用ディレクトリに保つ。

~~~powershell
$env:OPENBLAS_NUM_THREADS=$env:OMP_NUM_THREADS='1'
$py='artifacts/research-env/Scripts/python.exe'
& $py -X utf8 -B -m research.experiments.strike48.cohort artifacts/rd07/strike48/a1
& $py -X utf8 -B -m research.experiments.strike48.cohort artifacts/rd07/strike48/a1 --verify
~~~

追試は新しいディレクトリを選び、上書きしない。
