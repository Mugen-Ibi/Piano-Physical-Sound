# R34 正式計測結果

2026-12-26 22:52:17～22:52:38 UTC、Windows 11、AMD64 Family 25 Model 117 Stepping 2、MSVC 19.52.37032、AVX2、96 kHz・32フレーム。電源プランは事前確認時と同一。時計は QPC 10 MHz。主比較 screen と音域比較 band で計108プロセス、各7反復。全観測で出力ハッシュが準備時と一致した。

**両案とも選抜しない。** 基準は R31p。初回を除く各プロセス6回の打鍵＋初回 render 合計の中央値について、同一組の基準比変化率を取り、6組の中央値を求めた。主3条件の等重み平均は multi +1.16290%、all +1.66922%。両方とも負でなかったため事前規定で打ち切った。confirm、guard、long は未計測。製品には未適用。

次表の各時間は warm 36観測の中央値 / p95 / 最大（µs）。最近順位法の p99 は標本数のため最大と同値。変化率は上記の組ごとの比較であり、表のプール中央値の比とは異なる。

|条件|基準|multi|all|multi変化率|all変化率|
|---|---:|---:|---:|---:|---:|
|新規88鍵|419.75 / 452 / 517|421.50 / 505.8 / 541.1|436.85 / 514.6 / 719.1|+1.23%|+4.63%|
|同条件連打|409 / 450.4 / 469.4|420.40 / 525.1 / 537.7|407.65 / 445.3 / 450.9|+2.63%|−0.59%|
|強さ・ソフト変更連打|531 / 621.3 / 640.2|528.10 / 598.9 / 637.1|542.45 / 591.3 / 608.6|−0.38%|+0.97%|
|低域34鍵|196.15 / 210.3 / 215.5|202.50 / 230.7 / 233.7|200.50 / 227.3 / 229.6|+4.49%|+2.19%|
|中域23鍵|109.55 / 116.7 / 119.6|113.05 / 161.3 / 165.9|115.35 / 126.7 / 128.1|+4.47%|+3.47%|
|高域31鍵|115.80 / 122.8 / 128|115.30 / 122.9 / 141.5|115.15 / 128.5 / 158.5|−0.39%|+0.07%|

各案ごとに主3条件は108/108回で333.33 µsの予算を超過。音域別は各案0/108回。主比較の自由振動区間も各条件で multi +2.15～3.46%、all +2.91～4.47%。高域の負の対照は合計時間で±0.4%以内だが、打鍵単独は主比較で−6.05～+36.12%とばらつき、multi の変更対象外の中域でも合計+4.47%。コード配置、CPU周波数、OSのスケジュールなどの影響を分離できない。CPUカウンタは未取得。単一機の小標本であり、ストア転送の寄与や一般的な性能低下は断定しない。実音・既存録音・検証群・最終分割は未使用。

## 可搬版

このフォルダーでは audit.py と evidence/ を同じ階層に置いた可搬版を用いる。元作業場所からは python -B portable/audit.py。展開した可搬版内では python -B audit.py。標準ライブラリのみで保存ファイルの SHA-256、計画、実行順の網羅、反復数、波形ハッシュ記録を検査し、両比較の warm combined を生の時計値から再集計する。表示順は条件、案、件数、中央値、p95、p99、最大、超過数、対変化率（基準はNone）。末尾が STOP。波形そのものは保存していない。全区間と cold の統計は evidence/run-*/report.json、実行順とホストは plan.json、時計値は raw.jsonl。sha256.json は事故による変更を検出するためのもので署名はない。

再ビルドには同じプロジェクトの Git 履歴（28792b5）と benchmarks/attack、research/framework、tools/first_block.py、tools/widebank.py、tests/first_block*.cpp、measurements/rd07/first-block.json、Windows x64、Python 3.13、Visual Studio 18 2026、CMake、llvm-objdump が必要。可搬版の中身をリポジトリ直下から3階層の空フォルダー（例 artifacts/rd07/r34-repeat）に展開する。build.py のみ、旧 port31 ツリーへの参照を evidence/base/manifest.json に記録した全ソースハッシュとの比較に置換した。元の生成器は evidence/build.py。移設先での再ビルドは未実施。実行ファイルは再生成され、元のバイナリと同一になる保証はない。既存の証跡を上書きしない。

~~~powershell
python -B audit.py
python -B build.py
python -B inspect_code.py
python -B proof.py
python -B run.py prepare
python -B mock_check.py
python -B -c "import run; print(len(run.ready()),run.power())"
# 以降は専用枠を確保した場合のみ
python -B run.py record screen main --slot-confirmed
python -B run.py report screen
python -B run.py record band bands --slot-confirmed
python -B run.py report band
~~~

evidence/README.md は計時前の計画書。計時後の結論は本書を参照。audit.py は保存された元の計測だけを再集計する。再実験は新規 run-*/report.json を使用すること。
