# update-001-adopt-dev-template

## 概要

開発ドキュメントテンプレート `~/git/DEV_TEMPLATE/template`（コミット 5b5569c 時点）の最新版改訂を SynchroCap のドキュメントに取り込む案件。テンプレート側は lift2d-to-3d-keypoints での運用実績を反映した改訂（update-001-from-lift2d）が入っており、その汎用ルールを本プロジェクトに逆輸入する。

- **反映元**: `/home/sakagawa/git/DEV_TEMPLATE/template`（コミット `5b5569c3b28368946922849038275cf7832ed583`）
- **反映先（テンプレート取り込み対象）**: SynchroCap の `CLAUDE.md`、`docs/REVIEW_CRITERIA.md`、`docs/BUGFIX_STANDARD.md`、`docs/DESIGN_STANDARD.md`、`.gitignore`
- **案件管理上の完了処理対象（取り込みとは別）**: `docs/BACKLOG.md`（作成時に行追加済み。完了時に Closed へ更新）、`docs/CHANGELOG.md`（完了時に記録追加）
- **ステータス**: Closed（2026-07-28）
- **種別**: Update（ドキュメント運用ルールの改訂。コード変更なし）

## 調査結果（テンプレートとの差分）

テンプレート全10ファイルを SynchroCap の対応ファイルと diff 比較した。

### 差分なし（対応不要）

- `docs/REQUIREMENTS_STANDARD.md`
- `docs/codex-exec-ubuntu24-bwrap-fix.md`

### プロジェクト固有データのため取り込み対象外

- `docs/BACKLOG.md` / `docs/CHANGELOG.md` / `docs/TECH_STACK.md` — テンプレート側は `{{ }}` プレースホルダ入りの空雛形。SynchroCap 側は実データであり、雛形で置き換える理由がない

### 取り込み対象の差分

1. **CLAUDE.md**
   - 実装の Sonnet サブエージェント委任（新設セクション。指示6項目＋委任しない作業）
   - git 操作の Opus サブエージェント委任（新設セクション。指示5項目＋委任しない作業）
   - Codex レビューのバックグラウンド実行ルール（Bash ツールのタイムアウト上限10分に抵触するため）
   - 完了ステップ8への README.md 更新義務の追記（コマンド・CLIオプション・既定値等の変更時）
   - bug フロー ステップ1の README 記録先の明確化（案件フォルダ側であってルートではない）
   - bug フロー初回 Codex レビュープロンプトに「requirements.md / design.md を変更した場合はレビュー対象に含める」を追記
   - 案件ディレクトリ構成図への `reviews/` 追加
   - （注: テンプレート側のセクション構成の再編は**取り込まない**。SynchroCap 固有セクションとの整合コストに見合わず、並びの差は運用に影響しないため。design.md §4.1 参照）

2. **docs/REVIEW_CRITERIA.md**
   - 「1.10 重要度分類（ドキュメント）」の新設（高/中/低の定義。レビュー収束判定に直結）
   - GUI/カメラ固有文言の汎用化（1.2, 1.3, 1.4, 1.5, 1.6, 1.7）
   - （保持判断: 現行版にある「不具合修正時は investigation.md も対象」の一文はテンプレート版に存在しないが、CLAUDE.md / BUGFIX_STANDARD.md との整合のため置換後も残す。design.md §2 参照）

3. **docs/BUGFIX_STANDARD.md**
   - 1.1 現象への「エラーメッセージ: 完全なトレースバックを記録する」の追加
   - 1.5 確認方法の汎用化（プロジェクト固有のテストコマンド記述を削除。コマンドは CLAUDE.md「テスト」を正とする）
   - 再修正フロー ステップ4〜5 の文言を CLAUDE.md のレビュールール準拠に整合

4. **docs/DESIGN_STANDARD.md**
   - 例示の汎用化（micromamba → uv/pip、カメラ台数不足 → 入力数不足）、末尾空行の削除

5. **.gitignore**
   - `docs/issues/*/reviews/*.full.log`（Codex レビュー過程ログのローカル限定）の追加
   - `.claude/settings.local.json` / `.claude/handovers/` の追加（現状 `# claudecode` コメントのみでエントリがない）

### 取り込み対象外とする差分（SynchroCap 固有記述の保持）

- CLAUDE.md のテンプレート利用ガイド（HTML コメント）と `{{ }}` プレースホルダ — 稼働中プロジェクトには不要
- CLAUDE.md の以下の固有セクションは現状のまま保持する:
  - プロジェクト概要・技術スタック・ディレクトリ構成・アプリケーション起動方法
  - 重要な設計判断・コーディング規約の具体値・IC4 SDK 関連の記述
  - 現在進行中の案件・カメラキャリブレーション全体計画・設計ルール（全案件共通）・完了済み案件
  - テスト実行コマンド `micromamba run -n SynchroCap pytest -v`
- .gitignore の既存エントリ（Python cache、メディアファイル等）はすべて保持する

## 選別の理由

- サブエージェント委任・バックグラウンド実行・README 更新義務は、他プロジェクトで運用実績のある汎用ワークフロー改善であり、SynchroCap の開発フローと矛盾しない
- REVIEW_CRITERIA の重要度分類（ドキュメント）は、既に運用中の「高・中ゼロ収束」判定の基準を明文化するもので、欠落は判定のブレを招く
- 4基準ドキュメント（REQUIREMENTS / DESIGN / BUGFIX / REVIEW）はテンプレート方針上ドメイン中立を保つべきものなので、テンプレート版へ追従する
- BACKLOG / CHANGELOG / TECH_STACK は「構造はテンプレート、内容はプロジェクト」の関係であり、内容を持つ側を正とする

## Codex レビュー

`reviews/` に結果を保存する（レビュー対象: 本 README.md と design.md）。
