# update-005-adopt-herdr-review

## 概要

開発ドキュメントテンプレート `~/git/DEV_TEMPLATE/template` の最新版改訂（update-001 取り込み時点以降の6コミット）を SynchroCap のドキュメントに取り込む案件。中心は Codex レビューの実行方式を「`codex exec` バックグラウンド方式」から「Herdr 対話方式」へ全面刷新する改訂で、その前提部品（AGENTS.md、HERDR_SETUP.md）と、独立した運用ルール改訂（BACKLOG ステータス凡例、実験・検証プロトコル、行き詰まり検出）を含む。

- **反映元**: `/home/sakagawa/git/DEV_TEMPLATE/template`（コミット `19e4977449eb534a328b6446cfcf2ec947942fb8`）
- **前回取り込み**: update-001（コミット `5b5569c3b28368946922849038275cf7832ed583` 時点）。本案件の差分範囲は `5b5569c..19e4977`
- **反映先（テンプレート取り込み対象）**: SynchroCap の `CLAUDE.md`、`AGENTS.md`（新規）、`docs/HERDR_SETUP.md`（新規）、`docs/BACKLOG.md`（凡例追加）、`.gitignore`
- **案件管理上の完了処理対象（取り込みとは別）**: `docs/BACKLOG.md`（行の表移動）、`docs/CHANGELOG.md`（完了時に記録追加）、`CLAUDE.md` ディレクトリ構成（ファイル追加の反映。取り込み内容に含めて実施）
- **ステータス**: Closed（2026-08-28）
- **種別**: Update（ドキュメント運用ルールの改訂。コード変更なし）

## 前提環境の確認結果（2026-08-28 調査時点）

Herdr 対話方式の前提環境は本マシンで整備済みであることを確認した。

- `HERDR_ENV=1`（Claude Code は Herdr 管理ペインで稼働中）
- `herdr 0.8.2` インストール済み
- herdr スキル導入済み（`~/.claude/skills/herdr/SKILL.md`）
- Claude Code 連携フック導入済み（`~/.claude/settings.json` に herdr フックあり）
- `settings.local.json` の allowlist に `Bash(herdr *)` を追加済み（本案件の準備作業として実施。ユーザー承認済み）

## ユーザー承認済みの方針決定

1. **Herdr レビューの先行適用**: 本案件のステップ4（Codex レビュー）から、取り込み対象である Herdr 対話方式を先行適用する（導入対象の方式を導入案件自身で実地検証するため）。現行 CLAUDE.md の `codex exec` 方式は本案件のレビューには使わない
2. **BACKLOG は 2表方式を維持**: テンプレートの「1表+ステータス凡例」構造には戻さず、update-002 で採用した Open 表 / Closed 表の2表方式を維持したまま、ステータス凡例セクションのみ適合させて追加する。Cancelled 案件は Closed 表に入れる

## 調査結果（テンプレートとの差分の全量）

`git -C ~/git/DEV_TEMPLATE diff 5b5569c..HEAD -- template/` の変更ファイルは以下の5つ（これが差分の全量。ほかの docs/ 基準書に変更なし）:

| ファイル | 変更 |
|---|---|
| `template/CLAUDE.md` | +165/-47 行の改訂（下記 1, 4〜7） |
| `template/AGENTS.md` | 新規 11 行（下記 2） |
| `template/docs/HERDR_SETUP.md` | 新規 179 行（下記 3） |
| `template/docs/BACKLOG.md` | ステータス凡例の追加（下記 8） |
| `template/.gitignore` | full.log 行の削除（下記 1 に付随） |

### 1. Codex レビュー方式の全面刷新（CLAUDE.md「Codexによるレビューの実行方法」節の書き換え + .gitignore）

`codex exec` バックグラウンド方式（`-o` + full.log 分離、`resume` 継続）を廃止し、Herdr の隣接ペインで対話モードの codex を稼働させ `herdr` CLI 経由でレビューを依頼する方式に全面変更。新方式の要点:

- **前提環境が必須・フォールバックなし**（Herdr + codex CLI。満たされない場合はレビューを実施せずユーザーに報告）
- **レビューストリーム**: 1ストリーム = codex 1体との1本の会話。命名規則 `rev-{プロジェクト略称}-{案件ID}`（細分化時は `-{細分化単位}` を付加し、識別子を案件ドキュメントに明記）。1ストリームに同時1依頼の排他規則。ストリーム間の並列は可
- **ライフサイクル**: 依頼前に `herdr agent list` で生存確認（idle/done は再利用、working は wait、blocked/unknown は画面確認）→ 不在時のみ `herdr pane split` + `herdr agent start --kind codex -- --sandbox read-only --ask-for-approval never` で起動 → 起動直後の画面確認必須（ダイアログ誤操作の実績あり）→ 収束後 `/quit` + `herdr pane close`
- **依頼の送り方**: `herdr agent prompt {ストリーム名} "{依頼文}" --wait --timeout 1800000` を Bash の `run_in_background` で実行。結果は `agent read --source recent-unwrapped` で回収。「[AGENTS.md適用]」マーカー無しの結果は不採用
- **レビューの進め方**: 高・中の指摘は全件まとめて反映 → 同一会話で解消確認 → 高・中ゼロで `/new` による全文ゲート（「新しい目」）→ ゲートも高・中ゼロで人レビューへ。回数上限なし、行き詰まり検出は常時適用
- **依頼文**: 一括型（対象ファイル全件を1回で指定）。定型指示（瑣末指摘の抑止・重要度分類・修正提案・マーカー）は AGENTS.md が供給するため依頼文に書かない。案件種別ごとの基準部分と全文ゲート用の追加文が定義されている
- **結果の保存**: `agent read` の回収内容を整形して `reviews/codex-NN.result.md` に保存（連番は案件で通し。並列時は親が事前採番）。冒頭メタに日付・対象・ストリーム名・フェーズ（/new 実施の明記）・指摘数・トークン実測（rollout jsonl から取得、パスも記録）。**過程ログ（full.log）は保存しない**（過程は rollout jsonl と Herdr ペインに残る）
- **サブエージェント委任**: 並列レビュー時、各ストリームの定型作業（生存確認→起動→依頼→待機→回収→保存）は委任可。指摘反映と収束判定は本体
- bwrap 対処メモ（`docs/codex-exec-ubuntu24-bwrap-fix.md`）への参照は存続

付随して `.gitignore` から `docs/issues/*/reviews/*.full.log` の2行+コメントを削除（full.log 廃止のため）。

### 2. AGENTS.md の新設（リポジトリ直下）

Codex CLI が起動時に自動で読む指示ファイル。レビューの定型指示（瑣末指摘の抑止、重要度(高/中/低)分類+修正提案、回答冒頭の「[AGENTS.md適用]」マーカー表示）を永続化する。AGENTS.md は起動時にのみ読み込まれるため、変更時は稼働中レビューストリームの再起動が必要（この注意は CLAUDE.md 側に記載）。

### 3. docs/HERDR_SETUP.md の新設

Herdr 連携を新しい PC で再現するためのセットアップ手順（2026-08-26 Ubuntu 実機検証済み）。インストール、Claude Code 連携フック（`herdr integration install claude`）、herdr スキル導入（npx / 非 npx 両手順）、動作確認、日常の使い方、注意点、内部コマンドの切り分け手順、アンインストール、出典。

### 4. 行き詰まり検出ルールの新設（CLAUDE.md「Claude Code 運用ルール」配下）

全作業共通・必須。「同じ指摘の再発、または同じ原因での失敗が2回続いたら、事前の想定自体が間違っている。3回目の試行に進んではならない」。発動時は解決案を取り下げ、前提に立ち返って代替案を挙げ方針を選び直す。再検討の結果同じ解決案への回帰は可。微修正を重ねて試行回数を積むことは禁止。新レビュー方式の「レビューの進め方」から参照される。

### 5. 実験・検証の進め方（予測→実行→照合）の新設（CLAUDE.md）

数値判定を伴う実験・検証に適用する4項目のプロトコル: (1) 実行前に criteria 文書（案件フォルダ配下）へ判定基準を数値で定義し、Codex レビューで高・中ゼロに収束させてから着手（criteria lock）、(2) 各フェーズ直前に予測を実験ログへ記録してから実行（全フェーズ一括の事前予測はしない）、(3) 実行後に予測と実測を照合し、乖離時は原因特定まで次フェーズに進まない、(4) 事後解釈での Go/No-Go 判定の禁止。対象外: 通常の実装・自動テスト・数値判定を伴わない調査。

### 6. Bash 実行時のルールの allowlist 例の更新（CLAUDE.md)

allowlist の例示を `Bash(codex exec *)` から `Bash(herdr *)` に変更（方式刷新への追従）。

### 7. Sonnet 実装委任「委任しない作業」の文言更新（CLAUDE.md）

「Codexレビューの実行と指摘反映」→「Codexレビューの指摘反映と収束判定」（レビュー定型作業のサブエージェント委任を新方式が許容するため）。

### 8. BACKLOG ステータス凡例の導入（docs/BACKLOG.md）

ステータスを Open / In Progress / Closed の3種から **Open / In Progress / Review / On Hold / Closed / Cancelled** の6種に拡張し、凡例セクションを追加。On Hold 化の際は備考に日付・理由・再開点を記録し、案件 README のステータスも更新する（README 未作成の案件では作成して記録する）。

## 取り込む / 取り込まない の選別

### 取り込む（上記 1〜8 すべて。ただし以下の適合を行う）

- **1（レビュー方式）**: 全面取り込み。SynchroCap 固有の適合: (a) ストリーム命名のプロジェクト略称は `sc` とする（例: `rev-sc-update-005`）、(b) 各開発フロー（feat/bug/update）のステップ4の参照文言を新方式に合わせて更新、(c) 案件ディレクトリ構成図の `reviews/` の注記から full.log の記述を削除
- **2（AGENTS.md）**: テンプレートをそのまま新規配置（プレースホルダなし・汎用内容のため無改変）
- **3（HERDR_SETUP.md）**: テンプレートをそのまま新規配置（無改変）。CLAUDE.md ディレクトリ構成に追記
- **4（行き詰まり検出）**: そのまま取り込み。挿入位置は「Claude Code 運用ルール」節の先頭（テンプレートと同じ相対位置）
- **5（実験プロトコル）**: そのまま取り込み。節内のレビュー方式参照はセクション名改称（Herdr 対話方式）に追従
- **6, 7**: そのまま取り込み
- **8（BACKLOG 凡例）**: **2表方式（update-002）を維持したまま凡例を適合して取り込む**。凡例に2表運用との対応を明記する: Open 表に置けるステータスは Open / In Progress / Review / On Hold、Closed / Cancelled になった行は Closed 表へ移動する（Cancelled も Resolved 列に日付を記録）。CLAUDE.md「案件の進捗管理」のステータス列挙（現行: Open / In Progress / On Hold / Closed）も6種に更新する

### 取り込まない

- **テンプレートの BACKLOG 1表構造への回帰** — update-002 で採用した2表方式（Open 表は進行中のみ、Closed 化で表移動）を維持する。ユーザー決定済み
- **テンプレートの update フロー ステップ6・7 の文言そのもの** — SynchroCap 版は update-003 で「Open 表から削除し Closed 表へ移動」と2表方式前提の文言に既に適合済みであり、テンプレート版（「ステータスを Closed に更新」）に戻すと update-002 の決定と矛盾する。ただしステップ4の参照文言（レビュー方式の要点列挙）は新方式に合わせて更新する（上記 1-(b)）
- **テンプレートの `{{ }}` プレースホルダとテンプレート利用ガイド** — 稼働中プロジェクトには不要（update-001 と同判断）

## 依存関係と実施順序

2・3（AGENTS.md / HERDR_SETUP.md）は 1 の前提部品（新方式の本文がマーカー検証とセットアップ手順参照を含む）、4 は 1 から参照されるため、**全項目を単一案件で一括反映する**（並列化しない）。反映先の8割が CLAUDE.md に集中し、分割・並列化は同一ファイル競合と整合性レビューの分断を招くため。

## 本案件のレビュー方式（先行適用）

本案件のステップ4は Herdr 対話方式で実施する（ユーザー承認済み）。ストリーム名は `rev-sc-update-005`。ただし SynchroCap リポジトリにはまだ AGENTS.md が存在しない状態でレビューを開始することになるため、**反映順の例外**として、レビュー開始前に AGENTS.md のみ先行配置する（AGENTS.md はテンプレート無改変コピーであり、設計の余地がなく、マーカー検証が機能しないと新方式のレビュー自体が成立しないため）。この先行配置は design.md にも明記する。

## テスト

コード変更がないため、pytest・実機テストは不要。
