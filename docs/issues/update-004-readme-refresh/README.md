# update-004-readme-refresh

## 概要

ルートの `README.md` を現在の実装に追従させる案件。README の最終更新（2026-03-21、コミット `45e4633`）以降に完了した feat-016〜024・bug-009 の変更が反映されておらず、事実と食い違う記述・追記漏れが蓄積している。

- **反映先**: `README.md`（ルート）、`docs/CHANGELOG.md`（feat-022 記載の係数順序誤記の訂正1行のみ）
- **ステータス**: Closed（2026-07-29）
- **種別**: Update（運用ドキュメントの改訂。コード変更なし）
- **注記**: README 更新義務は update-001（2026-07-28）で導入したルールであり、3〜7月の案件はルール適用前に完了したため追従漏れが構造的に蓄積した。本案件でまとめて解消する

## 調査結果（README.md と現状の乖離）

### 事実と食い違っている記述（要修正）

1. **歪みモデルが feat-022 以前のまま**: 「主な機能」の「8係数歪みモデル」、キャリブレーション手順4の「8係数 Rational Model」。現在は Tab5 でレンズモデルを Normal（5係数）/ Wide-Angle（Rational 8係数）から選択制で、デフォルトは Normal。ボード設定表に「Lens」行もない（`board_settings.json` に `lens_model` として永続化。`board_settings_store.py` で確認）
2. **エクスポート形式の係数が古い**: TOML「歪み係数4パラメータ」→ feat-016 で8係数化、feat-022 でレンズ選択に追従（5/8可変。`calibration_exporter.py` で確認）。JSON「8パラメータ」→ 同じく5/8可変
3. **セットアップ手順が実体と不一致**: README は `python -m venv` + IC4 のみだが、実体は micromamba ベース（`setup_env.sh`。環境名 SynchroCap、Python 3.10、アプリ本体＋ツール類の pip インストールを一括実行）。Tab5 に必要な opencv / numpy が README の手順に含まれない

### 追従していない機能（追記漏れ）

4. **Tab4**: feat-023（Exposure (µs) 列 = 全カメラ AE=Off かつ値一致で OK）、feat-024（PTP 列・PTP Status 列 = 全 On かつ全 Slave で OK）が未反映
5. **Tab5**: レンズモデル選択（Normal / Wide-Angle）の記載なし
6. **feat-017**: 録画中もライブビュー継続という挙動変更が未記載
7. **CLI ツール**: `tools/offline_calibration.py` の `--use-spec-guess` / `--focal-mm` / `--pixel-pitch-mm` / `--fix-aspect-ratio`（feat-020）、`tools/raw_tool.py` の `--qp`（0〜51、デフォルト20。feat-018 で Constant QP 化）に言及なし

### 軽微な乖離

8. **ディレクトリ構成**: `src/synchroCap/` に `resourceselector.py`・`chktimestat.py`・`ptp_sync_check.py` が未記載。`docs/` に基準書4種（REQUIREMENTS / DESIGN / BUGFIX / REVIEW）・`TECH_STACK.md`・`requirements.md`・`feature_design.md`・`investigation.md` が未記載

### 乖離なし（確認済み・変更しない）

- 主な機能の録画系記述、技術スタック表、システム要件、PTP 環境構築手順（ptp4l / phc2sys のコマンド例）、録画の仕組み5ステップ、出力形式・出力先、ボード設定のデフォルト値（5×7, 30.0/22.0 mm, DICT_6X6_250）、エクスポートのファイル名・保存先、ドキュメントセクションのリンク

## 取り込み範囲の判断

- 上記 1〜8 をすべて修正・追記する
- Multi View タブの初期値（Start after 10秒、Output Format Raw）は README に既定値の記載自体がないため追記しない（記載を始めると保守対象が増えるため。必要になった案件で追記する）
- `setup_env.sh` 自体の内容（opencv-python と opencv-contrib-python の差異等）はコード側の問題であり本案件のスコープ外（README はスクリプトへの参照に留める）

## Codex レビュー

`reviews/` に結果を保存する（レビュー対象: 本 README.md と design.md）。
