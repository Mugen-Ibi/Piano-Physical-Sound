# A12　筐体と鍵の励振を分離した版の機能検査

2026-12-27 06:38 UTC。[計画](frame-plan.md) と [計時計画](frame-performance-plan.md) のうち機能と再現性の検査。**構造だけを変えた候補の検査に合格。** 性能と採否は別に決める。実録との差や聴覚による判定にこの結果を加算しない。

## 分離した責務

|対象|変更前|変更後|
|---|---|---|
|4本の減衰回転|物理層の Frame が経験的な損失も所有|DSP 層の RadiatingModes が係数と状態だけを所有|
|筐体の規則|Action の周波数列と Frame の1,200 Hz 分岐|parameters/mechanism.h の frameHz と frameResponse|
|鍵ごとの係数|KeyProjection 内に8つの値と曲線|ActionDrive に値と初期化をまとめた。所有者は同じ鍵|
|励振と時間発展|Action の連続する8群と下側6群|Action が同じ順で更新。鍵への投影と戻り機構の動作を維持|

[親 9bba692](frame-plan.md) は R31p 3433956 と同じエンジンツリー。候補 a2ad0fc のエンジンツリーは `92f813f20af6f04a45fd6bbe84e24802458aa834`。処理中のポインタ経由の呼出し、リスト、確保、設定読込み、コピー、ゲイン補正の追加なし。打鍵では作用レールの速度、筐体の変位にそれぞれ係数が掛かる。着鍵では下側24モードのうち先頭4本を除く。上側の8本は旧来の持続を与える近似であり、実測した非発音弦との連成は扱っていない。

## 実測した不変条件

- [Windows](../../research/measurements/architecture/frame12/windows/proof.json) と [Ubuntu](../../research/measurements/architecture/frame12/linux/proof.json) それぞれで、変更前後の2,155,064個の単精度値が全バイト一致。4レート、21群×4本の1024回の単位変位応答、各鍵4初速、打鍵、離鍵、再打、リセット後を含む。減衰回転と周波数の独立検算あり。異なる環境同士の一致までは要求していない。
- [数値台帳](../../research/measurements/architecture/frame12/catalog.json) のファイル数40、分類83、出力60量。2,674個の数値表記、うち浮動小数点表記1,359個は親の数と同じ。既存の3表は [R32](../../research/measurements/rd07/r32-integration.json) の署名と一致。筐体32行、励振88行を追加。旧モデルを指定した係数抽出ではこの2表を要求できない。
- [全体の検証記録](../../research/measurements/architecture/frame12/integrated.json) は親も新規にビルド。MSVC の4,928条件（68,080,320ステレオフレーム）、生バッファー76件、9組の WAV と MIDI（音声38,141,103フレーム）を各々 R32 の基準と照合。生バッファーでの C++ new は0回。打弦力は91,344イベント、42,067,349フレーム、正荷重3,339,430フレーム。幅間の力、終了時刻に差なし。
- 候補の Release で Windows CTest 24/24、Ubuntu 20/20。インストール先から C++ と C の消費者試験を両 OS で各3件と1件実行して成功。Python の初回369件中4件はネイティブの環境変数がなく未実施。候補の CLI と DLL を指定して全369件成功。研究用の係数と frame_trace、rigid_contact、hereditary も Windows でビルド成功。

## 旧検査の不一致と切り分け

最初は別作業ツリーの外へ snapshot を出そうとして、計測器が開始前に拒否した。親リポジトリ側の計測器と候補がハッシュ一致するのを確認し、親内の保存先へ候補の実行物から記録した。Linux SDK は Windows SDK と同じログ名だったため事前に止め、別のログで成功した。初期の照合には [A05 の旧検証器](../../research/benchmarks/equivalence.py)を使い、A06 の接触結果と合わず停止した。旧基準や判定は変更していない。

1. A06 の接触結果を R32 の直前 87ddf3e で再現した。次の 28792b5 のエンジン差分は `engine/parameters/regulation.h` のみ。この時点で12件とも異なるのは4レーンと8レーンのバスの差を dB で記した列だけだった。変化は −0.055～+0.174 dB。これは比較指標の変化で、楽器全体の音量差ではない。
2. R32 の後の 3433956 相当の親と今回の候補の各 Release で、その列を含む全12件が R32 と完全一致。A06 の力のトレース、別法による積分、終了記録の全ファイルハッシュは両版で一致。出力とデモは音響変更時の [R32 の基準](../rd07/trim.md)と照合した。P31 の手元の既存結果とも一致した。
3. 技術レビューで、旧 R33 の測定用 C++ が型名を直接参照し、変更後は従来の署名と異なることを確認。旧測定値を変更せず、[復元して照合](../rd07/frame-result.md)した。旧 R45d の専用プローブは従来どおり 3433956 のみを対象にする。

## 追試

試験中は `artifacts/architecture/frame12` に親を `before`、候補を `tree` として別々の Git worktree に用意し、ビルド先を `trial0` と `trial1` にした。変更したファイルと出力の混同を防ぐため、既存原本を上書きしない。ローカルの全証跡があるときは次で再検算できる。linux1 の検証は当該 Linux 環境で実行する。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$d = 'artifacts/architecture/frame12'
& $py -B -X utf8 research/benchmarks/mechanism/compare.py "$d/win1" --verify
& $py -B -X utf8 research/benchmarks/mechanism/integrated.py $d --verify
~~~

新規には [比較器](../../research/benchmarks/mechanism/compare.py)で `--verify` の代わりに `--candidate a2ad0fc` を指定する。各作業ツリーで Release の通常ビルドに `perf` を含め、[旧手順](components.md)の出力先を `trial0` と `trial1` に読み替える。接触は `trace/sse` と `paired/avx`、生波形は `signals`。計測器は親のルートから使用し、各版の examples を明示する。新しい比較には `research/measurements/rd07/r32-grid.json` と `r32-signal.json` を用いる。追加2版の接触は `research.framework.variant.checkout` で 87ddf3e と 28792b5 をそれぞれ `anchor-<短いID>` へ展開し、戻り値を各 origin.json に保存する。対応する `engine/physics/strings.cpp` に `research/tools/contactsolver.py --source` で `--paired --check --avx` を実行する。新規構築ではバイナリ自体のハッシュと時刻は変わり得る。
