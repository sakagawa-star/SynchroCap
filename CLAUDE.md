# CLAUDE.md

このファイルはClaude Codeがプロジェクトを理解するためのガイドです。

## セッション引き継ぎ

- セッション開始時にプロジェクトルートの `.claude/handovers/` ディレクトリを確認し、ファイルが存在すれば最新のものを読み込む
- セッション終了時や作業の区切りでは `/handover` の実行を促す

## プロジェクト概要

SynchroCapは、PTP (Precision Time Protocol, IEEE 1588) を使用して複数の産業用カメラを同期させ、フレーム単位で同期した動画録画を行うGUIアプリケーションです。

### 主な機能
- PTP同期による複数カメラの同時録画
- Action Scheduler (Action0) によるフレーム同期トリガー
- ffmpeg (hevc_nvenc) によるリアルタイムMP4エンコード
- マルチビューでの複数カメラプレビュー

## 技術スタック

- **言語**: Python 3.10
- **GUI**: PySide6 (Qt6)
- **カメラSDK**: imagingcontrol4 (IC4) - The Imaging Source社製産業用カメラ用
- **動画エンコード**: ffmpeg with hevc_nvenc (NVIDIA GPU)
- **同期方式**: PTP (IEEE 1588) + Action Scheduler

## ディレクトリ構成

```
SynchroCap/
├── src/
│   └── synchroCap/           # メインアプリケーション
│       ├── __init__.py
│       ├── main.py           # エントリーポイント
│       ├── mainwindow.py     # メインウィンドウ・タブ管理
│       ├── ui_channel_manager.py    # Tab1: チャンネル管理
│       ├── ui_camera_settings.py    # Tab2: 個別カメラ設定（読み書き）
│       ├── ui_multi_view.py         # Tab3: マルチビューUI・録画統合
│       ├── ui_camera_settings_viewer.py  # Tab4: カメラ設定ビューア
│       ├── ui_calibration.py        # Tab5: キャリブレーション
│       ├── coverage_heatmap.py       # カバレッジヒートマップ生成
│       ├── board_detector.py        # ChArUcoボード検出
│       ├── board_settings_store.py  # Board Settings永続化ストア
│       ├── calibration_exporter.py  # キャリブレーション結果エクスポート
│       ├── stability_trigger.py     # 安定検出トリガーエンジン
│       ├── recording_controller.py  # 録画制御ロジック
│       ├── channel_registry.py      # チャンネル登録管理
│       ├── device_resolver.py       # シリアル→DeviceInfo解決
│       ├── resourceselector.py      # IC4 リソースセレクタ
│       ├── chktimestat.py           # タイムスタンプ統計
│       └── ptp_sync_check.py        # PTP同期チェック
├── dev/
│   └── tutorials/            # チュートリアル・サンプルコード
│       ├── 01_list_devices/
│       ├── 02_single_view/
│       └── ...
├── docs/
│   ├── BACKLOG.md            # 案件一覧
│   ├── CHANGELOG.md          # リリース履歴
│   ├── REQUIREMENTS_STANDARD.md  # 要求仕様書 記述基準
│   ├── DESIGN_STANDARD.md    # 機能設計書 記述基準
│   ├── REVIEW_CRITERIA.md    # レビュー基準
│   ├── BUGFIX_STANDARD.md    # 不具合修正 記述基準
│   ├── TECH_STACK.md         # 技術スタック定義書
│   ├── codex-exec-ubuntu24-bwrap-fix.md  # Codexレビュー実行時のbwrapエラー対処
│   ├── architecture.md       # 中核アプリ(PTP録画)のアーキテクチャ概要
│   ├── requirements.md       # 中核アプリ(PTP録画)の要求仕様（基盤）
│   ├── feature_design.md     # 中核アプリ(PTP録画)の機能設計書（基盤）
│   ├── investigation.md      # 中核アプリ(PTP録画)の調査記録（INVログ）
│   └── issues/               # 案件ディレクトリ（増分機能 feat/bug ごと）
│       └── {type}-{number}-{slug}/  # 個別案件
├── tests/                    # テストコード
│   └── results/              # テスト結果保存先
└── output/                   # 録画出力先
```

## アプリケーション起動方法

```bash
cd src/synchroCap
python main.py
```

## Claude Code 運用ルール

### Bash 実行時のルール

- **`cd <path> && <command>` の連結は禁止。** Bashツールはプロジェクト作業ディレクトリで動くため `cd` は不要。連結すると先頭トークンが `cd` になり、`.claude/settings.json` / `.claude/settings.local.json` のallowlist（例: `Bash(codex exec *)`、`Bash(git status)`）が一致せず、毎回パーミッションプロンプトが発生する
- 別ディレクトリで実行する必要がある場合は、コマンド側のオプションを使う（例: `git -C <path> status`、`make -C <path> ...`）
- どうしても複数コマンド連結が必要な場合も、先頭トークンが安全・許可済みであるかを確認してから書く

### git 操作の実行方法（Opusサブエージェント）

git のコミット・プッシュは、Claude Code 本体が直接実行するのではなく、Agent ツールで **model: opus** を指定したサブエージェントに委任する。

#### サブエージェントへの指示に必ず含めること

1. **コミット内容の背景**: 何をなぜ変更したか（コミットメッセージ作成に必要な情報）を要約して渡す
2. **ステージ対象の明示**: コミットに含めるファイルを列挙する。`.claude/settings.local.json` と `.claude/handovers/` 配下は含めない
3. **コミットメッセージ**: 日本語。末尾トレーラーは `Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>`
4. **Bashルールの継承**: `cd <path> && <command>` 連結禁止、`git -C <path> ...` 形式を使う
5. **失敗時の扱い**: コンフリクト・push拒否等が起きたら対処（rebase, reset, force push 等）せず、状況をそのまま報告して終了する

#### 委任しない作業

- コミット可否の判断・タイミング（ユーザーの指示を受けて Claude Code 本体が起動する）
- コミット後の結果検証（`git log -1 --stat` 等での確認は本体が行う）

## コーディング規約

- **命名規則**:
  - クラス名: PascalCase (例: `RecordingController`)
  - 関数・メソッド: snake_case (例: `start_recording`)
  - プライベートメソッド: `_` プレフィックス (例: `_on_frame_received`)
  - 定数: UPPER_SNAKE_CASE (例: `ACTION_SCHEDULER_INTERVAL`)

- **型ヒント**: 関数シグネチャに型ヒントを使用

- **Qt シグナル/スロット**: PySide6のSignal/Slotパターンを使用

- **カメラ操作**: IC4 SDKのcontext managerパターンを活用
  ```python
  with ic4.Library.init_context():
      # カメラ操作
  ```

## 重要な設計判断

- **録画中のプレビュー**: 録画中もライブビュー継続（`stream_setup(sink, display)` で同時接続）。録画開始・停止時は一時的に途切れる
- **1カメラ = 1スレッド**: 録画は各カメラごとに独立したスレッドで実行
- **PTP Slave必須**: 全カメラがPTP Slaveになることが録画開始の前提条件
- **DEFER_ACQUISITION_START**: 複数カメラの同時開始に必須

## 開発方針

- **シンプルな機能を一つずつ作り、積み重ねて目的を達成する**
- 大きな機能を一度に作らない。小さく作って動作確認し、次の機能へ進む

### 機能ごとの開発フロー

各機能について、以下のフローを**厳守**する。**planモードは使わない**（通常モードで調査・計画を行う）。

1. **案件作成** → `docs/issues/{type}-{number}-{slug}/` フォルダを作成し、`docs/BACKLOG.md` に追加する
2. **調査・計画** → 通常モードで既存コードを調査し、要求仕様書（`docs/REQUIREMENTS_STANDARD.md` 準拠）と機能設計書（`docs/DESIGN_STANDARD.md` 準拠）を作成する
3. **ドキュメント保存** → 要求仕様書を `docs/issues/{案件フォルダ}/requirements.md`、機能設計書を `docs/issues/{案件フォルダ}/design.md` にファイル保存する。**保存が完了するまで実装に進んではならない**
4. **レビュー（Codex → 人）** → 保存されたドキュメントを **Codex** でレビューする。実行方法は後述の「Codexによるレビューの実行方法」を参照。**まず Codex の再帰レビュー（修正→再レビュー）を重要度「高・中」がゼロに収束するまで回し、その後に人（ユーザー）がレビューする**（収束前に人レビューはしない）。レビュー実行時は `docs/REVIEW_CRITERIA.md` の基準に従うこと
5. **修正（必要な場合）** → レビューで問題があれば、再調査してドキュメントを更新する。**ステップ2〜4を問題がなくなるまで繰り返す**
6. **実装** → ドキュメント（要求仕様書・機能設計書・CLAUDE.md）を読んで実装する。実装は後述の「実装の実行方法（Sonnetサブエージェント）」に従い、Sonnet サブエージェントに委任する。実装完了後、「テスト」セクションのルールに従ってテストを作成・実行する
7. **手動テスト（実機確認）** → ユーザーが実機でテストする。以下の問題があれば `docs/BUGFIX_STANDARD.md` に従って修正計画を `docs/issues/{案件フォルダ}/investigation.md` に追記する（上書きしない。イテレーション番号を付けて履歴を残す）。**ユーザーの承認を得た上で、ステップ2〜7を繰り返す**（コード修正はステップ6で行う。ステップ7で直接コードを編集してはならない
   - 不具合の発見
   - 要求通りに実装されていない
   - 要求仕様作成時のヒアリング漏れ
8. **完了** → README.mdのStatusをClosedに変更、`docs/BACKLOG.md` のステータスを更新、`docs/CHANGELOG.md` に完了内容を記録する。ファイルの追加・削除があった場合は `CLAUDE.md` のディレクトリ構成を最新に更新する。`README.md` に記載済みの内容（コマンド、CLIオプション、入力/出力形式、既定値、実行環境・依存条件）に変更があった場合は `README.md` を最新に更新する

### 不具合修正フロー（bug-XXX 案件）

既存機能の不具合を修正する場合、以下のフローを**厳守**する。
機能追加（feat-XXX）は「機能ごとの開発フロー」に従うこと。

1. **案件作成** → `docs/issues/bug-{number}-{slug}/` フォルダを作成し、`docs/BACKLOG.md` に追加する。案件フォルダの `docs/issues/bug-{number}-{slug}/README.md` に不具合の概要と再現手順を記録する（ルートの `README.md` ではない）
2. **調査・修正計画** → `docs/BUGFIX_STANDARD.md` に従い、既存コードを調査する。修正計画を `docs/issues/{案件フォルダ}/investigation.md` に記録する。**この時点でコードを編集してはならない**
3. **ドキュメント保存** → investigation.md の保存を確認する。要求仕様書・機能設計書の変更が必要な場合は変更案も作成し保存する。**保存が完了するまで実装に進んではならない**
4. **レビュー（Codex → 人）** → 保存されたドキュメントを **Codex** でレビューする。実行方法は後述の「Codexによるレビューの実行方法」を参照。**まず Codex の再帰レビュー（修正→再レビュー）を重要度「高・中」がゼロに収束するまで回し、その後に人（ユーザー）がレビューする**（収束前に人レビューはしない）。レビュー実行時は `docs/REVIEW_CRITERIA.md` の基準に従うこと
5. **修正（必要な場合）** → レビューで問題があれば、再調査してドキュメントを更新する。**ステップ2〜4を問題がなくなるまで繰り返す**
6. **実装** → 承認された修正計画に沿ってコードを修正する。実装は後述の「実装の実行方法（Sonnetサブエージェント）」に従い、Sonnet サブエージェントに委任する。計画にない変更が必要になった場合は中断して報告する。実装完了後、「テスト」セクションのルールに従ってテストを作成・実行する
7. **手動テスト（実機確認）** → ユーザーが実機でテストする。問題があれば investigation.md にイテレーション番号を付けて追記し、**ユーザーの承認を得た上で、ステップ2〜7を繰り返す**（コード修正はステップ6で行う。ステップ7で直接コードを編集してはならない）
8. **完了** → README.mdのStatusをClosedに変更、`docs/BACKLOG.md` のステータスを更新、`docs/CHANGELOG.md` に完了内容を記録する。ファイルの追加・削除があった場合は `CLAUDE.md` のディレクトリ構成を最新に更新する。`README.md` に記載済みの内容（コマンド、CLIオプション、入力/出力形式、既定値、実行環境・依存条件）に変更があった場合は `README.md` を最新に更新する

### ドキュメント作成ルール

- **実装前に必ず「要求仕様書」と「機能設計書」を作成し、案件フォルダにファイル保存すること**
- ドキュメントが保存されていない場合は、**実装を中止**する
- 要求仕様書：何を達成すべきか（入出力、制約、品質基準）。作成時は `docs/REQUIREMENTS_STANDARD.md` の基準に従うこと
- 機能設計書：どう実現するか（モジュール構成、アルゴリズム、データ構造）。作成時は `docs/DESIGN_STANDARD.md` の基準に従うこと
- ドキュメントは `docs/issues/{案件フォルダ}/` に置く（`requirements.md`, `design.md`）
- **/clear 後でも実装がスムーズにできるよう、必要な情報を全て記述する**
- 暗黙知に頼らず、**自己完結したドキュメント**にする（前の会話コンテキストがなくても実装できること）
- レビュー実行時は `docs/REVIEW_CRITERIA.md` の基準に従うこと
- 不具合修正時は `docs/BUGFIX_STANDARD.md` の基準に従い、修正計画を `investigation.md` に記録すること
- ライブラリの追加・変更・削除を行った場合は `docs/TECH_STACK.md` も更新すること
- 新規ライブラリ導入時は用途・選定理由・バージョンを `TECH_STACK.md` に追記すること

### テスト

- テストは `tests/` ディレクトリに置く
- **テスト実行はSubagent（Agentツール）を使う**
- テスト実行コマンド: `micromamba run -n SynchroCap pytest -v`
- **テスト結果は `tests/results/` にファイル保存する**
  - ファイル名：`{type}-{number}_test_result.txt`（例：`feat-008_test_result.txt`）
  - 内容：pytest の `-v` 出力をそのまま保存する

### Codexによるレビューの実行方法

機能追加・不具合修正フローのステップ4（レビュー）では、Claude Code 自身が `codex exec` コマンドを実行して Codex にレビューさせる。Subagent は使わない。**Codex は逐次（前回セッションを `resume` で継続）で回し、重要度「高・中」がゼロに収束してから人レビューに進む**。並列にはしない（再レビューの収束確認＝「前回指摘が直ったか」の判定に前回文脈の引き継ぎが必要なため。初回の発見網羅性を上げたい大規模案件でのみ「初回だけ多観点並列→以降逐次」を検討）。

使用するモデルは `~/.codex/config.toml` のデフォルト設定に従う。本ファイルのコマンドにはモデル指定（`-m`）を書かない。モデルを切り替えたい場合は `~/.codex/config.toml` を編集する（全プロジェクト共通で反映される）。

**実行はバックグラウンドで行う**: Codex のレビューは reasoning effort の設定によっては1回10分を超えることがあり、Claude Code の Bash ツールのタイムアウト上限（最大10分）に抵触する。`codex exec` はバックグラウンド実行（`run_in_background`）とし、完了通知後に `codex-NN.result.md` を読んで指摘を確認する。`-o` による結果のファイル保存はこの運用を前提としている。

> **Ubuntu 24系で `bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted` が出る場合**は、`docs/codex-exec-ubuntu24-bwrap-fix.md` を参照して AppArmor プロファイルを追加すること（ホスト側の user namespace 制限が原因。Codex のバグではない）。

#### 出力の保存（結果と過程を分離）

- レビュー結果と過程ログは **案件フォルダの `docs/issues/{案件フォルダ}/reviews/`** に保存する（事前に `mkdir -p` する）。
- **初回から `-o`（`--output-last-message`）を必ず付ける**。`-o` で最終レビュー結果だけを `codex-NN.result.md` に書き、stdout 全体（過程ログ）は `> codex-NN.full.log 2>&1` で別ファイルに保存する（混在させない）。
- ファイル名はレビュー回ごとに連番（`codex-01`, `codex-02`, …）。
- `result.md` のみ git 管理し、`full.log` は `.gitignore`（`docs/issues/*/reviews/*.full.log`）でローカルのみとする（リポジトリ肥大回避）。
- `result.md` には Codex の生出力に加え、Claude Code の対応方針を追記してよい（冒頭に日付・対象・session id・初回/再の定型メタを置くと追いやすい）。

#### 初回レビュー（機能追加の場合）

```bash
mkdir -p docs/issues/{案件フォルダ}/reviews
codex exec -o docs/issues/{案件フォルダ}/reviews/codex-01.result.md \
  "docs/REVIEW_CRITERIA.md の基準に従い、以下のドキュメントをレビューせよ: docs/issues/{案件フォルダ}/requirements.md docs/issues/{案件フォルダ}/design.md 。瑣末な点へのクソリプはしないで、致命的な点のみ指摘して。発見した問題を重要度(高/中/低)で分類し、修正提案とともに報告すること。" \
  > docs/issues/{案件フォルダ}/reviews/codex-01.full.log 2>&1
```

#### 初回レビュー（不具合修正の場合）

```bash
mkdir -p docs/issues/{案件フォルダ}/reviews
codex exec -o docs/issues/{案件フォルダ}/reviews/codex-01.result.md \
  "docs/REVIEW_CRITERIA.md および docs/BUGFIX_STANDARD.md の基準に従い、以下のドキュメントをレビューせよ: docs/issues/{案件フォルダ}/investigation.md 。requirements.md / design.md を変更した場合はそれらもレビュー対象に含めること。瑣末な点へのクソリプはしないで、致命的な点のみ指摘して。発見した問題を重要度(高/中/低)で分類し、修正提案とともに報告すること。" \
  > docs/issues/{案件フォルダ}/reviews/codex-01.full.log 2>&1
```

#### 再レビュー（共通）

ドキュメントを更新して再レビューする場合、最初のレビューの文脈を保持するため**同一セッションを `resume` で継続**する。セッション ID は `codex-01.full.log` 冒頭の `session id:` 行に記録されるので、それを明示指定するのが確実（`--last` でも可だが、別の codex 実行が挟まると意図しないセッションを掴む恐れがある）。連番を1つ進める:

```bash
codex exec resume {SESSION_ID} -o docs/issues/{案件フォルダ}/reviews/codex-02.result.md \
  "ドキュメントを更新したので再レビューして。前回と同じ基準で。前回指摘が解消されたかを含めて確認して。瑣末な点へのクソリプはしないで、致命的な点のみ指摘して。重要度(高/中/低)で分類し、修正提案とともに報告すること。" \
  > docs/issues/{案件フォルダ}/reviews/codex-02.full.log 2>&1
```

**注意**: `resume`（セッション継続）を使わないと最初のレビューの文脈が失われる。`-o` と `> ...full.log 2>&1` は毎回付け、連番（`codex-03`, `codex-04`, …）を進める。

#### レビュー終了条件

重要度「高」「中」の指摘がゼロに収束するまで、修正 → 再レビュー（連番を進める）を繰り返す。**収束したら人（ユーザー）レビューに進む**（収束前に人レビューはしない）。

### 実装の実行方法（Sonnetサブエージェント）

機能追加・不具合修正フローのステップ6（実装）は、Claude Code 自身が直接コードを書くのではなく、Agent ツールで **model: sonnet** を指定したサブエージェントに委任する。

#### サブエージェントへの指示に必ず含めること

1. **必読ドキュメントと読む順序**: CLAUDE.md → 案件ドキュメント（機能追加は `requirements.md` と `design.md`、不具合修正は `investigation.md` と、変更した場合は関連する `requirements.md` / `design.md` も必読）→ 変更対象コード → 参考にする既存テスト
2. **厳密準拠の指示**: 設計書・修正計画に厳密に従うこと。書かれていない独自判断・改善・リファクタは一切禁止
3. **想定外事象の扱い**: 想定外の事象（設計書どおりに実装できない、ドキュメントと実コードの矛盾、テストが通らない等）が発生したら、**その場で回避策を実装せず直ちに中断**し、何が起きたか・どこまで完了したかを報告して終了すること。報告を受けたら「調査・計画 → requirements.md / design.md（または investigation.md）の修正」のステップに**必ず戻る**（レビューを経てから実装を再開する）
4. **検証まで実施**: テストの全件実行（「テスト」のルールに従う）、`tests/results/{type}-{number}_test_result.txt` への出力保存、ドキュメントに定義された動作確認（実データ実行等）
5. **禁止事項**: git commit / push はサブエージェントに行わせない。BACKLOG.md / CHANGELOG.md / CLAUDE.md / README.md の更新も行わせない（完了ステップ8で Claude Code 本体が行う）
6. **報告形式**: 変更ファイル一覧、テスト結果サマリ、動作確認結果、想定外事象の有無

#### 委任しない作業

- 調査・計画、ドキュメント作成、Codexレビューの実行と指摘反映、完了処理（ステップ8）、git 操作は Claude Code 本体が行う

## ドキュメント管理ルール

### 案件管理

- **BACKLOG.md**: 全案件（バグ・機能追加）の一覧とステータス
- **CHANGELOG.md**: リリース履歴
- **issues/**: 個別案件のフォルダ

### 案件ディレクトリ構成

```
docs/issues/
└── {type}-{number}-{slug}/    # 例: bug-001-xxx, feat-002-yyy
    ├── README.md              # 概要、ステータス、再現手順
    ├── requirements.md        # 要求仕様書（機能追加時、REQUIREMENTS_STANDARD.md 準拠）
    ├── design.md              # 機能設計書（機能追加時、DESIGN_STANDARD.md 準拠）
    ├── investigation.md       # 不具合の調査・修正計画（BUGFIX_STANDARD.md 準拠）
    └── reviews/               # Codexレビューの結果（codex-NN.result.md のみ git 管理。full.log は gitignore）
```

### 命名規則

- フォルダ名は英語で統一（例: `bug-001-cannot-restart-recording`）
- 案件フォルダは完了後も削除・移動しない

## 現在進行中の案件

feat-014: Wide-Angle Lens Support (On Hold — カメラ映像が撮れないため手動テスト不可。実装・自動テスト完了済み)
feat-015: Export Improvements - Naming Convention & Completion Notification (On Hold — 同上)
feat-021: ChArUco Board Capture Guide (Open — 撮影ガイドを参考資料として整備済み `docs/issues/feat-021-charuco-capture-guide/capture_guide.md`。アプリへの取り込み方は未定)

### カメラキャリブレーション全体計画（feat-008〜013）

```
feat-008: ライブビュー + ボード検出 (Tab5追加) ← 完了
    │
    ▼
feat-009: 自動キャプチャ（安定検出トリガー） ← 完了
    │
    ▼
feat-010: カバレッジヒートマップ ← 完了
    │
    ▼
feat-011: キャリブレーション計算 + 結果表示 ← 完了
    │
    ▼
feat-012: エクスポート (Pose2Sim TOML + JSON) ← 完了
    │
    ▼
feat-013: セッション保存/再開（Board Settings の永続化を含む） ← 完了
```

- feat-009〜011は直列依存（各ステップが前のステップの成果物を前提とする）
- feat-012, feat-013はfeat-011完了後に着手可能
- feat-013: Board Settings（board_type, cols, rows, square_mm, marker_mm）の保存/復元を要件に含めること
- 全モジュールは `src/synchroCap/` 内に配置（SynchroCapの一部として統合）

### 設計ルール（全案件共通）
- **カメラ設定変更禁止ルール**: Calibrationタブはカメラ設定を変更しない（Resolution, PixelFormat, FrameRate, Trigger Interval, Auto White Balance, White Balance, Auto Exposure, Exposure, Auto Gain, Gain）。設定変更はCamera Settingsタブのみが許可される
- **タブ番号規約**: プロジェクト全体で1-indexed（Tab1=Channel Manager, Tab2=Camera Settings, Tab3=Multi View, Tab4=Camera Settings Viewer, Tab5=Calibration）。ソースコードの変数名・ログメッセージもこの規約に従う
- **設定変更UIの設計思想**: 設定値はメインUI上で直接編集しない。読み取り専用の値表示 + クリックでダイアログ（OK/Cancel）方式を使用する。これにより、マウスホイール等による意図しない設定変更を防止する（Camera Settings, Calibrationタブ共通）

## 完了済み案件

- **feat-024**: Camera Settings Viewer - PTP Consistency Check → `docs/issues/feat-024-viewer-ptp-check/`
- **feat-023**: Camera Settings Viewer - Exposure Consistency Check → `docs/issues/feat-023-viewer-exposure-check/`
- **feat-022**: GUI Calibration - Lens Model Selection (Normal / Wide) → `docs/issues/feat-022-gui-lens-model-selection/`
- **bug-009**: 共線コーナーのキャプチャでキャリブレーション計算がクラッシュする → `docs/issues/bug-009-collinear-corners-crash/`
- **feat-020**: Offline Calibration - Spec-based Intrinsic Guess (--use-spec-guess / --fix-aspect-ratio) → `docs/issues/feat-020-spec-intrinsic-guess/`
- **feat-018**: Raw→MP4 Encode Quality Improvement → `docs/issues/feat-018-encode-quality-improvement/`
- **feat-013**: Camera Calibration - Session Save/Resume (Board Settings) → `docs/issues/feat-013-session-save-resume/`
- **feat-011**: Camera Calibration - Calibration Calculation + Result Display → `docs/issues/feat-011-calibration-calculation/`
- **feat-012**: Camera Calibration - Export (Pose2Sim TOML + JSON) → `docs/issues/feat-012-export-pose2sim/`
- **feat-010**: Camera Calibration - Coverage Heatmap → `docs/issues/feat-010-coverage-heatmap/`
- **feat-009**: Camera Calibration - Auto Capture (Stability Trigger) → `docs/issues/feat-009-manual-capture-calibration/`
- **bug-007**: Calibration Board Settings 誤操作防止 → `docs/issues/bug-007-calibration-spinbox-wheel-scroll/`
- **feat-008**: Camera Calibration - Live View with Board Detection → `docs/issues/feat-008-camera-calibration/`
- **inv-002**: `device_timestamp_ns` の意味の切り分け → `tools/timestamp_test.py` (ソフトウェアトリガー + TIMESTAMP_LATCH 方式)
