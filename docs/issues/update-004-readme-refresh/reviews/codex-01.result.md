**レビュー結果**

**高: Wide-Angle の歪み係数順序が実装と矛盾**
[design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-004-readme-refresh/design.md:97) の `k1〜k6,p1,p2` は誤り。実装は OpenCV 順の `k1,k2,p1,p2,k3,k4,k5,k6` です（[calibration_engine.py](/home/sakagawa/git/SynchroCap/src/synchroCap/calibration_engine.py:55), [calibration_engine.py](/home/sakagawa/git/SynchroCap/src/synchroCap/calibration_engine.py:121)）。Exporter も `flatten()` した順序をそのまま出します（[calibration_exporter.py](/home/sakagawa/git/SynchroCap/src/synchroCap/calibration_exporter.py:71)）。README にこのまま入ると係数解釈を誤らせます。

修正提案: `Wide-Angle: Rational 8係数 k1,k2,p1,p2,k3,k4,k5,k6` に直す。CHANGELOG 側にも既存の同種誤記があります（[CHANGELOG.md](/home/sakagawa/git/SynchroCap/docs/CHANGELOG.md:55)）が、README 更新範囲を狭く保つなら README では順序を書かず `Wide-Angle: Rational 8係数` に留めるのが安全です。

**高: セットアップ手順がまだ実行不能・重複状態で残る**
設計は Step4 を `bash setup_env.sh` に置き換えていますが（[design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-004-readme-refresh/design.md:47)）、Step2 の IC4 pip install は保持対象にされています（[design.md](/home/sakagawa/git/SynchroCap/docs/issues/update-004-readme-refresh/design.md:154)）。現 README の Step2 は仮想環境作成前に `pip install imagingcontrol4>=1.2.0` を実行する形で、かつシェル上では `>` がリダイレクト解釈され得ます（[README.md](/home/sakagawa/git/SynchroCap/README.md:78)）。実体は `setup_env.sh` が micromamba 環境内で IC4/opencv/numpy を一括導入します（[setup_env.sh](/home/sakagawa/git/SynchroCap/setup_env.sh:30)）。

修正提案: design.md に Step2 の削除または置換を追加する。例: 「IC4 Python パッケージは `setup_env.sh` で導入される」と明記し、README から生の `pip install imagingcontrol4>=1.2.0` を消す。必要なら Step2 は micromamba の事前準備に差し替える。

中/低の瑣末指摘は省略しました。上記2点は反映前に直すべきです。