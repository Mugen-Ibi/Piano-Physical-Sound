# R61　同音弦ごとにフェルトの接触を解く

**2案とも棄却。** [事前の仮説](plan.md)は再打時に各弦の接触のずれを解けば、速い反復での強弱と立ち上がりが実録に近づくというもの。[試作](contacts.patch)で音は変化した。同じ弦を続けて打つ場面での一貫した改善を確認できず、最も重い再打時には必要な計算時間が倍を超えた。[結果](../../measurements/unison61/results.json)

## 力と変位

S 本を一つのハンマーで打つ。単弦と休止状態からの初打は従来の接触。残振動があり、複数の弦があるときだけ、法線方向の変位に S 行の射影を使う。行 j は従来の重みと j 番だけを選ぶ重みを 1−p と p で混ぜる。full は p=1、half は p=0.5。柔らかさの程度が分からないため両端寄りの2案を比較した。ソフトの荷重は各片の剛性に適用。横振動と補助モード、ハンマーの慣性は共通。近い弦に合わせて開始位置を置き、連成した片側反力を同じ時間ステップの中で同時に解く。速度へは変位を読んだ行列の転置で戻す。力の和を使う色付けと打撃の補助経路は共通のまま。

幅ごとのフェルト内部のせん断変形や接触面積を測定したものではない。試作は収束不能や異常な荷重で比較プロセスを止める。製品にはリンクしない。

## 反復の観察

MAPS ENSTDkCl の既知の開発用連打28演奏（アップライト、各15打）。B2、未使用の予備群は不使用。初打を含む最初の1秒は全比較で標本一致。数値は [R48](../strike48/) の指標と終盤6打、実録に対する絶対誤差の平均（dB）。弱音の最高鍵1演奏は警告付きのまま含め、強さ60以上も別に確認した。

| 指標 | 3516f18 | full | half |
|---|---:|---:|---:|
| 打撃前後のレベル上昇 | 7.689 | 7.671 | 7.676 |
| 2打目以降の相対レベル | 3.612 | 3.597 | 3.612 |
| 終盤6打のばらつき | 1.945 | 1.937 | 1.946 |
| 時間包絡 | 3.756 | 3.747 | 3.751 |
| ERBスペクトル | 5.866 | 5.897 | 5.874 |

full の上昇誤差は10演奏で改善、14演奏で悪化、4演奏で同値。強さ60以上の18演奏でも 4.661 → 4.624 dB、6対9。ペダルを踏んだ F♯4 の強打1演奏に約0.74 dBの改善が偏る。F♯4 と F♯1 の強打を合成し、2.15〜5.57秒を順不同で直接比較した。F♯4 の終盤で急に飛び出す音、F♯1 の金属的な響きは双方に残り、中盤のうねりの違いに明確な好みは付かなかった。AI による短い試聴であり、実録の機種や奏者を識別する検査を含まない。

## 別の入力と計算時間

全88鍵それぞれ11打、強弱差、ハーフペダルとシフトの踏み替え、短い空白を組み合わせた。44.1 kHz SSE2 と 48 / 96 kHz AVX2 で初打は一致し、異常終了、非有限値、無音窓なし。48 kHz の2打目以降880窓で、基準とのレベル差の絶対値は full が中央値0.370、95%点2.077、最大5.866 dB。half は0.207、1.360、4.026 dB。差の大きさは音質の良否を示さない。

Ryzen 7 260、Windows 11、48 kHz、96フレーム。fastaction の連続96回中、初回を除く95回の同時打鍵と直後の1ブロック。QPC 時間の中央値は8鍵で0.133 → 0.266 / 0.256 ms、24鍵で0.338 → 0.738 / 0.699 ms、88鍵で1.156 → 2.568 / 2.464 ms。2 ms を超えた88鍵の再打は基準0、両案とも95。CPUサイクルの中央値も 436万 → 971万 / 930万。別作業と共存する端末でのストレス試験で、実演時の音切れの回数ではない。

## 追試

現行ツリーの研究環境と R48 の開発録音が必要。外部録音・MIDI を配布物や Git に含めない。ソースとバイナリは別ディレクトリで構築し、出力先は毎回新しくする。

~~~powershell
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
$root = 'artifacts/replay61'
New-Item -ItemType Directory $root
$patch = (Resolve-Path research/experiments/unison61/contacts.patch).Path
foreach ($id in 'base','full','half') {
    $src = "$root/tree-$id"
    $b = "$src/build"
    git worktree add --detach $src 3516f18
    $options = @()
    if ($id -ne 'base') {
        git -C $src apply --unidiff-zero $patch
        $p = if ($id -eq 'full') { '1.0f' } else { '0.5f' }
        $options += "-DCMAKE_CXX_FLAGS=/DUNISON_SHARE=$p"
    }
    cmake -S $src -B $b -DATELIER_BUILD_SHARED=ON -DATELIER_BUILD_BENCHMARKS=ON -DBUILD_TESTING=ON @options
    cmake --build $b --config Release --target atelier_engine fastaction -j 4
    $dll = "$b/Release/atelier_engine.dll"
    & $py -B -m research.experiments.unison61.compare "$root/$id" $dll
    if ($id -ne 'base') {
        & $py -B -m research.experiments.unison61.compare "$root/$id" --against "$root/base"
        & $py -B -m research.experiments.unison61.stress "$root/tree-base/build/Release/atelier_engine.dll" $dll
    }
    foreach ($n in 8,24,88) {
        & "$b/Release/fastaction.exe" measure 48000 96 $n 96 "$root/$id-$n.raw" > "$root/$id-$n.txt"
    }
}
~~~
