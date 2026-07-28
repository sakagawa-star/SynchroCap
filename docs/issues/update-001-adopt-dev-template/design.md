# update-001-adopt-dev-template 反映設計書

## 0. 前提

- 反映元: `/home/sakagawa/git/DEV_TEMPLATE/template`（コミット `5b5569c`。以下「テンプレート」）
- 反映先: SynchroCap リポジトリルート（`/home/sakagawa/git/SynchroCap`）
- 本設計書だけを読めば反映作業ができることを目標とする（/clear 後対応）
- コード（`src/`, `tools/`, `tests/`）は一切変更しない

## 1. 変更対象ファイルと変更方式の一覧

| ファイル | 変更方式 |
|---|---|
| `docs/REVIEW_CRITERIA.md` | テンプレート版で置換後、`investigation.md` 対象行を復元（§2 の後処理） |
| `docs/BUGFIX_STANDARD.md` | テンプレート版で全置換 |
| `docs/DESIGN_STANDARD.md` | テンプレート版で全置換 |
| `.gitignore` | 末尾に3エントリ追記（既存エントリは全保持） |
| `CLAUDE.md` | セクション単位の編集（§4に詳細） |
| `docs/BACKLOG.md` | 案件管理上の完了処理のみ（update-001 の行は案件作成時に追加済み。完了時に Status を Closed へ更新する。行の再追加はしない） |
| `docs/CHANGELOG.md` | 案件管理上の完了処理のみ（完了時に本案件の記録を追加） |

## 2. 置換する3ファイル（REVIEW_CRITERIA は後処理あり）

以下は SynchroCap 版とテンプレート版の差分が「テンプレート側の改訂」のみであることを diff で確認済み。テンプレートの対応ファイルの内容をコピーして置き換える。ただし REVIEW_CRITERIA.md のみ、置換後に下記の後処理を必ず実施する。

- `template/docs/REVIEW_CRITERIA.md` → `docs/REVIEW_CRITERIA.md`
  - 主な効果: 「1.10 重要度分類（ドキュメント）」新設（高=実装不能・重大矛盾・参照切れ / 中=誤実装につながる曖昧さ・必須条件の記述漏れ / 低=表記ゆれ）、GUI/カメラ固有文言の汎用化
  - **置換後の後処理（必須）**: テンプレート版の「### 1. ドキュメントレビュー」の導入文「以下の観点でドキュメント（要求仕様書・機能設計書）およびコードをレビューする。」の対象に investigation.md を残すため、「### 1. ドキュメントレビュー」見出しの直後に次の1行を追加する（現行 SynchroCap 版 8行目の記述の保持。CLAUDE.md / BUGFIX_STANDARD.md が不具合修正時の investigation.md レビューを前提としており、欠落すると基準文書間で矛盾するため）:
    > 要求仕様書・機能設計書（不具合修正時は investigation.md）を対象とする。
- `template/docs/BUGFIX_STANDARD.md` → `docs/BUGFIX_STANDARD.md`
  - 主な効果: 1.1 現象に「エラーメッセージ: 完全なトレースバックを記録する」追加
  - **失われる記述**: 1.5 のプロジェクト固有テストコマンド `micromamba run -n SynchroCap pytest -v`。これは CLAUDE.md「テスト」セクションに引き続き記載されており、そちらを正とする（意図的な削除。復元しないこと）
- `template/docs/DESIGN_STANDARD.md` → `docs/DESIGN_STANDARD.md`
  - 主な効果: 例示の汎用化のみ（実質影響なし）

## 3. .gitignore への追記

ファイル末尾の `# claudecode` コメント行（現在エントリなし）以降を次の内容にする:

```
# claudecode
.claude/settings.local.json
.claude/handovers/

# Codexレビューの過程ログはローカルのみ（result.md は git 管理する）
docs/issues/*/reviews/*.full.log
```

既存エントリ（Python cache、環境、VSCode、OS固有、ログ、メディア、バックアップ、`.codex/`）はすべて保持する。

## 4. CLAUDE.md の編集

### 4.1 保持するセクション（変更しない）

- 冒頭〜「セッション引き継ぎ」「プロジェクト概要」「技術スタック」「ディレクトリ構成」「アプリケーション起動方法」
- 「コーディング規約」「重要な設計判断」
- 「ドキュメント管理ルール」（案件管理・案件ディレクトリ構成・命名規則。ただし §4.4 の構成図修正あり）
- 「現在進行中の案件」「カメラキャリブレーション全体計画」「設計ルール（全案件共通）」「完了済み案件」
- 「Claude Code 運用ルール > Bash 実行時のルール」
- 「テスト」セクション（`micromamba run -n SynchroCap pytest -v`、Subagent 実行、`tests/results/` 保存ルール）
- セクションの並び順は現状維持とする（テンプレートの並び再編は取り込まない。理由: 並びの差は運用に影響せず、既存の固有セクションとの整合作業のコストに見合わないため）

### 4.2 開発フロー（機能追加・不具合修正）の修正

「機能ごとの開発フロー」「不具合修正フロー（bug-XXX 案件）」の各ステップを以下のとおり修正する。

1. **ステップ6（実装）両フロー共通**: 文中に「実装は後述の『実装の実行方法（Sonnetサブエージェント）』に従い、Sonnet サブエージェントに委任する。」を追加する
2. **ステップ8（完了）両フロー共通**: 末尾に「`README.md` に記載済みの内容（コマンド、CLIオプション、入力/出力形式、既定値、実行環境・依存条件）に変更があった場合は `README.md` を最新に更新する」を追加する
3. **bug フロー ステップ1**: 「`README.md` に不具合の概要と再現手順を記録する」を「案件フォルダの `docs/issues/bug-{number}-{slug}/README.md` に不具合の概要と再現手順を記録する（ルートの `README.md` ではない）」に変更する

### 4.3 「Codexによるレビューの実行方法」の修正

1. モデル設定の段落の直後に、テンプレートの以下の段落を追加する:
   > **実行はバックグラウンドで行う**: Codex のレビューは reasoning effort の設定によっては1回10分を超えることがあり、Claude Code の Bash ツールのタイムアウト上限（最大10分）に抵触する。`codex exec` はバックグラウンド実行（`run_in_background`）とし、完了通知後に `codex-NN.result.md` を読んで指摘を確認する。`-o` による結果のファイル保存はこの運用を前提としている。
2. 「初回レビュー（不具合修正の場合）」のプロンプト文中、`investigation.md 。` の直後に「requirements.md / design.md を変更した場合はそれらもレビュー対象に含めること。」を追加する

### 4.4 案件ディレクトリ構成図の修正（「ドキュメント管理ルール」内）

構成図に `reviews/` を追加し、ファイル順をテンプレートに合わせる:

```
docs/issues/
└── {type}-{number}-{slug}/    # 例: bug-001-xxx, feat-002-yyy
    ├── README.md              # 概要、ステータス、再現手順
    ├── requirements.md        # 要求仕様書（機能追加時、REQUIREMENTS_STANDARD.md 準拠）
    ├── design.md              # 機能設計書（機能追加時、DESIGN_STANDARD.md 準拠）
    ├── investigation.md       # 不具合の調査・修正計画（BUGFIX_STANDARD.md 準拠）
    └── reviews/               # Codexレビューの結果（codex-NN.result.md のみ git 管理。full.log は gitignore）
```

### 4.5 新設セクション「実装の実行方法（Sonnetサブエージェント）」

「Codexによるレビューの実行方法」の直後に、テンプレート `template/CLAUDE.md` の同名セクションを以下の読み替えで追加する:

- 指示4「検証まで実施」の「（『テスト』のルールに従う）」はそのまま（SynchroCap の「テスト」セクションが対応する）
- それ以外はテンプレート本文をそのまま使用（指示6項目＋「委任しない作業」）

テンプレート本文（転記用・読み替え済み）:

> 機能追加・不具合修正フローのステップ6（実装）は、Claude Code 自身が直接コードを書くのではなく、Agent ツールで **model: sonnet** を指定したサブエージェントに委任する。
>
> #### サブエージェントへの指示に必ず含めること
>
> 1. **必読ドキュメントと読む順序**: CLAUDE.md → 案件ドキュメント（機能追加は `requirements.md` と `design.md`、不具合修正は `investigation.md` と、変更した場合は関連する `requirements.md` / `design.md` も必読）→ 変更対象コード → 参考にする既存テスト
> 2. **厳密準拠の指示**: 設計書・修正計画に厳密に従うこと。書かれていない独自判断・改善・リファクタは一切禁止
> 3. **想定外事象の扱い**: 想定外の事象（設計書どおりに実装できない、ドキュメントと実コードの矛盾、テストが通らない等）が発生したら、**その場で回避策を実装せず直ちに中断**し、何が起きたか・どこまで完了したかを報告して終了すること。報告を受けたら「調査・計画 → requirements.md / design.md（または investigation.md）の修正」のステップに**必ず戻る**（レビューを経てから実装を再開する）
> 4. **検証まで実施**: テストの全件実行（「テスト」のルールに従う）、`tests/results/{type}-{number}_test_result.txt` への出力保存、ドキュメントに定義された動作確認（実データ実行等）
> 5. **禁止事項**: git commit / push はサブエージェントに行わせない。BACKLOG.md / CHANGELOG.md / CLAUDE.md / README.md の更新も行わせない（完了ステップ8で Claude Code 本体が行う）
> 6. **報告形式**: 変更ファイル一覧、テスト結果サマリ、動作確認結果、想定外事象の有無
>
> #### 委任しない作業
>
> - 調査・計画、ドキュメント作成、Codexレビューの実行と指摘反映、完了処理（ステップ8）、git 操作は Claude Code 本体が行う

補足: 既存「テスト」セクションの「**テスト実行はSubagent（Agentツール）を使う**」は本セクションと整合する（実装サブエージェントがテストまで実施する）ため変更しない。

### 4.6 新設セクション「git 操作の実行方法（Opusサブエージェント）」

「Claude Code 運用ルール」内、「Bash 実行時のルール」の直後に、テンプレート `template/CLAUDE.md` の同名セクションをそのまま追加する:

> git のコミット・プッシュは、Claude Code 本体が直接実行するのではなく、Agent ツールで **model: opus** を指定したサブエージェントに委任する。
>
> #### サブエージェントへの指示に必ず含めること
>
> 1. **コミット内容の背景**: 何をなぜ変更したか（コミットメッセージ作成に必要な情報）を要約して渡す
> 2. **ステージ対象の明示**: コミットに含めるファイルを列挙する。`.claude/settings.local.json` と `.claude/handovers/` 配下は含めない
> 3. **コミットメッセージ**: 日本語。末尾トレーラーは `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`
> 4. **Bashルールの継承**: `cd <path> && <command>` 連結禁止、`git -C <path> ...` 形式を使う
> 5. **失敗時の扱い**: コンフリクト・push拒否等が起きたら対処（rebase, reset, force push 等）せず、状況をそのまま報告して終了する
>
> #### 委任しない作業
>
> - コミット可否の判断・タイミング（ユーザーの指示を受けて Claude Code 本体が起動する）
> - コミット後の結果検証（`git log -1 --stat` 等での確認は本体が行う）

## 5. 案件種別「update-XXX」の扱い

- 本案件のような「テンプレート改訂の取り込み」は今後も発生しうるため、BACKLOG の Type 列には `Update` と記載する
- CLAUDE.md への update フロー明文化は本案件のスコープ外とする（発生頻度が低く、feat/bug フローの準用で足りるため。2回目の update 案件が発生した時点で明文化を検討する）

## 6. 実施手順

1. §2 の3ファイルをテンプレートからコピーして置き換える（REVIEW_CRITERIA.md は §2 の後処理＝`investigation.md` 対象行の復元まで含めて完了とする）
2. §3 の .gitignore 追記を行う
3. §4 の CLAUDE.md 編集を行う
4. `git diff` で意図した変更のみであることを確認する（特に CLAUDE.md の保持セクションが変わっていないこと）
5. 完了処理: BACKLOG.md を Closed に更新、CHANGELOG.md に記録

本案件はドキュメントのみの変更のため、pytest 実行・実機テストは不要。実装は Claude Code 本体が行う（§4.5 の Sonnet 委任ルールは本案件完了後から適用される。また変更内容がドキュメント転記であり、委任のオーバーヘッドに見合わないため）。
