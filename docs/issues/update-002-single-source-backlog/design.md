# update-002-single-source-backlog 反映設計書

## 0. 前提

- 反映先: `CLAUDE.md`、`docs/BACKLOG.md`（いずれも SynchroCap リポジトリルート基準）
- コード（`src/`, `tools/`, `tests/`）および各案件フォルダ・`docs/CHANGELOG.md` の過去記録は一切変更しない
- 本設計書だけを読めば反映作業ができることを目標とする

## 1. 変更対象ファイルと変更方式の一覧

| ファイル | 変更方式 |
|---|---|
| `docs/BACKLOG.md` | 表の再編（Closed 行の移動、備考列の追加、On Hold 理由の記載） |
| `CLAUDE.md` | セクションの削除・移動（§3） |
| `docs/CHANGELOG.md` | 案件管理上の完了処理のみ（完了時に本案件の記録を追加） |

`docs/BACKLOG.md` の本案件（update-002）行は案件作成時に Open 表へ追加済み。完了時は §4 手順4 のとおり Open 表から削除して Closed 表へ移動する（Open 表に Closed 行を残さない）。

## 2. docs/BACKLOG.md の再編

### 2.1 Open 表の再編

現在の「Open」表（3〜22行目）から **Status=Closed の行11件**（update-001, feat-009, feat-010, feat-011, feat-012, bug-008, feat-013, feat-016, feat-017, feat-018, feat-020, bug-009 ※update-001 を含めて12件）を削除し、§2.3 のとおり「Closed」表へ移動する。

Open 表は次の内容にする（Status 列の後に「備考」列を追加。On Hold 理由・補足を CLAUDE.md から移記）:

```markdown
## Open

| ID | Type | Title | Status | 備考 |
|----|------|-------|--------|------|
| [update-002](issues/update-002-single-source-backlog/) | Update | 案件進捗管理の BACKLOG 一本化（CLAUDE.md の二重管理解消） | Open | |
| [feat-014](issues/feat-014-wide-angle-calibration/) | Feature | Camera Calibration - Wide-Angle Lens Support (8-coefficient model) | On Hold | カメラ映像が撮れないため手動テスト不可。実装・自動テスト完了済み |
| [feat-015](issues/feat-015-export-improvements/) | Feature | Export Improvements - Naming Convention & Completion Notification | On Hold | feat-014 と同じ理由（手動テスト不可） |
| [feat-019](issues/feat-019-lens-model-selection/) | Feature | Offline Calibration - Lens Model Selection (Normal / Wide-Angle) | Open | |
| [feat-021](issues/feat-021-charuco-capture-guide/) | Feature | ChArUco Board Capture Guide（撮影ガイドのアプリ取り込み） | Open | 撮影ガイドは参考資料として整備済み（`issues/feat-021-charuco-capture-guide/capture_guide.md`）。アプリへの取り込み方は未定 |
```

注: update-002 の行が §2 実施時点で Status=Open のまま存在していることを確認して転記する（本設計書の実施前に案件作成で追加済み）。

### 2.2 Closed 表への移動行と Resolved 日付

「Closed」表の**先頭**（既存の feat-024 行の上）に以下12行を新しい日付順で挿入する。Resolved 日付は git 履歴（クローズコミットまたは案件への最終コミット日）から取得した:

```markdown
| [update-001](issues/update-001-adopt-dev-template/) | Update | DEV_TEMPLATE 最新版の運用ルール取り込み | 2026-07-28 |
| [bug-009](issues/bug-009-collinear-corners-crash/) | Bug | 共線コーナーのキャプチャでキャリブレーション計算がクラッシュする | 2026-06-10 |
| [feat-020](issues/feat-020-spec-intrinsic-guess/) | Feature | Offline Calibration - Spec-based Intrinsic Guess (--use-spec-guess) | 2026-06-09 |
| [feat-018](issues/feat-018-encode-quality-improvement/) | Feature | Raw→MP4 Encode Quality Improvement | 2026-03-27 |
| [feat-017](issues/feat-017-live-view-during-recording/) | Feature | Live View During Recording | 2026-03-23 |
| [feat-016](issues/feat-016-toml-8-coeff-distortions/) | Feature | TOML Export — 8-Coefficient Distortions | 2026-03-21 |
| [feat-013](issues/feat-013-session-save-resume/) | Feature | Camera Calibration - Session Save/Resume | 2026-03-18 |
| [bug-008](issues/bug-008-heatmap-overwrite/) | Bug | ヒートマップの高密度領域が低密度領域に上書きされる | 2026-03-18 |
| [feat-012](issues/feat-012-export-pose2sim/) | Feature | Camera Calibration - Export (Pose2Sim TOML + JSON) | 2026-03-18 |
| [feat-011](issues/feat-011-calibration-calculation/) | Feature | Camera Calibration - Calibration Calculation + Result Display | 2026-03-18 |
| [feat-010](issues/feat-010-coverage-heatmap/) | Feature | Camera Calibration - Coverage Heatmap | 2026-03-11 |
| [feat-009](issues/feat-009-manual-capture-calibration/) | Feature | Camera Calibration - Auto Capture (Stability Trigger) | 2026-03-09 |
```

注: 元の Open 表で feat-009 / feat-010 はリンクなしの素の ID 表記だったが、移動時に他の行と同様のリンク形式にする（リンク先フォルダは上記のとおり実在を確認済み）。

### 2.3 Closed 表の既存行

既存の Closed 表の行（feat-024 以下19行）は変更しない。

## 3. CLAUDE.md の編集

### 3.1 `## 完了済み案件` セクションの削除

見出し `## 完了済み案件` から、ファイル末尾（inv-002 の行）までを丸ごと削除する。ステータスの正は `docs/BACKLOG.md`、詳細の正は `docs/CHANGELOG.md` とする。

### 3.2 `## 現在進行中の案件` セクションの削除と「設計ルール」の昇格

見出し `## 現在進行中の案件` から `### 設計ルール（全案件共通）` の直前までを削除する。削除対象:

- feat-014 / feat-015 / feat-021 のステータス行3行（On Hold 理由等は §2.1 で BACKLOG の備考列へ移記済み）
- `### カメラキャリブレーション全体計画（feat-008〜013）` 全体（依存関係図と補足4項目。全案件完了済みの歴史的情報であり、各案件フォルダに記録が残っている）

`### 設計ルール（全案件共通）` は内容を一切変更せず、見出しレベルを `##` に昇格して独立セクション `## 設計ルール（全案件共通）` とする。配置は `## 重要な設計判断` セクションの直後とする（開発ルールとしての性格が近いため）。

### 3.3 案件参照の導線（新設）

`## 設計ルール（全案件共通）` の直後に、進捗の参照先を示す短いセクションを追加する:

```markdown
## 案件の進捗管理

- 案件の一覧・ステータス（Open / In Progress / On Hold / Closed）は `docs/BACKLOG.md` で一元管理する。CLAUDE.md には案件のステータスを記載しない
- 完了案件の詳細は `docs/CHANGELOG.md` と各案件フォルダ（`docs/issues/`）を参照する
```

### 3.4 保持確認

以下は本案件では変更しない: プロジェクト概要、技術スタック、ディレクトリ構成、アプリケーション起動方法、開発方針とフロー全体、Codex レビュー・サブエージェント委任ルール、ドキュメント管理ルール、Claude Code 運用ルール、コーディング規約、重要な設計判断。

## 4. 実施手順

1. §2 の BACKLOG.md 再編を行う（Open 表の再編 → Closed 表への12行挿入）
2. §3 の CLAUDE.md 編集を行う（完了済み案件の削除 → 現在進行中の案件の削除 → 設計ルールの昇格 → 案件の進捗管理セクション新設）
3. `git diff` で意図した変更のみであることを確認する（特に「設計ルール」3項目の内容が変わっていないこと、BACKLOG の全案件が Open 表・Closed 表のどちらかに漏れなく存在すること）
4. 完了処理: BACKLOG.md の update-002 行を **Open 表から削除し、Closed 表の先頭へ移動**する（`| [update-002](issues/update-002-single-source-backlog/) | Update | 案件進捗管理の BACKLOG 一本化（CLAUDE.md の二重管理解消） | 2026-07-28 |`。Resolved 列に完了日を記載。Open 表に Closed 行を残さないという本案件の目的に従う）。CHANGELOG.md に記録、案件 README のステータスを Closed に更新

本案件はドキュメントのみの変更のため、pytest 実行・実機テストは不要。実装（ドキュメント編集）は update-001 と同じ理由（転記・削除のみで委任オーバーヘッドに見合わない）で Claude Code 本体が行う。
