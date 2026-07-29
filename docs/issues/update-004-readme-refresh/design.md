# update-004-readme-refresh 反映設計書

## 0. 前提

- 反映先: ルートの `README.md` のみ
- コード・`docs/` 配下の他ドキュメントは変更しない（BACKLOG / CHANGELOG / 案件 README は完了処理のみ）
- 本設計書だけを読めば反映作業ができることを目標とする
- 行番号は反映前の `README.md`（コミット `dd8fb8a` 時点、220行）を基準とする

## 1. 変更対象ファイルと変更方式の一覧

| ファイル | 変更方式 |
|---|---|
| `README.md` | セクション単位の修正・追記 9件（§2.1, 2.2a, 2.2, 2.3〜2.8） |
| `docs/BACKLOG.md` | 完了処理のみ（update-004 行を Open 表から削除し Closed 表先頭へ移動） |
| `docs/CHANGELOG.md` | feat-022 記載の係数順序誤記の訂正1行（§2.9）＋完了処理（完了時に本案件の記録を追加） |
| `docs/issues/update-004-readme-refresh/README.md` | 完了処理のみ（ステータスを Closed に更新） |

反映本文の対象は `README.md` と、CHANGELOG の係数順序誤記の訂正1行（§2.9）。

## 2. README.md の編集内容

### 2.1 「主な機能」（7〜13行目）

変更前:
> - カメラキャリブレーション（ChArUcoボード自動検出、8係数歪みモデル、Pose2Simエクスポート）

変更後:
> - カメラキャリブレーション（ChArUcoボード自動検出、レンズモデル選択 Normal 5係数 / Wide-Angle 8係数、Pose2Simエクスポート）

また、リスト末尾（同行の直後）に1行追加:
> - 録画中のライブビュー継続（Multi View）

### 2.2a 「セットアップ手順 > 2. IC4 SDKのインストール」（78〜83行目）

セクション本文（見出しは維持）を置き換える。現行の生の `pip install imagingcontrol4>=1.2.0` は仮想環境作成前の実行になっており、実体（`setup_env.sh` が micromamba 環境内で一括導入）と矛盾するため。

変更前:
> ```bash
> pip install imagingcontrol4>=1.2.0
> pip install imagingcontrol4pyside6
> ```

変更後:
> IC4 の Python パッケージ（`imagingcontrol4`, `imagingcontrol4pyside6`）は手順4の `setup_env.sh` で micromamba 環境内に導入されるため、ここでの個別インストールは不要です。GigE カメラ用のシステム側セットアップ（udev ルール等）が必要な場合は The Imaging Source のドキュメントに従ってください。

### 2.2 「セットアップ手順 > 4. Python仮想環境の構築」（96〜102行目）

セクション全体を置き換える。

変更前:
> ### 4. Python仮想環境の構築
>
> ```bash
> python -m venv .venv
> source .venv/bin/activate
> pip install imagingcontrol4>=1.2.0 imagingcontrol4pyside6
> ```

変更後:
> ### 4. Python環境の構築（micromamba）
>
> micromamba で専用環境（環境名 `SynchroCap`、Python 3.10）を作成し、依存パッケージ（IC4 SDK、opencv、numpy 等）を一括インストールします:
>
> ```bash
> bash setup_env.sh
> ```

### 2.3 「セットアップ手順 > 5. アプリケーションの起動」（104〜109行目）

変更前:
> ```bash
> cd src/synchroCap
> python main.py
> ```

変更後:
> ```bash
> cd src/synchroCap
> micromamba run -n SynchroCap python main.py
> ```

補足: CLAUDE.md の「アプリケーション起動方法」（`python main.py`）は環境有効化済み前提の記述であり変更しない。

### 2.4 「アプリケーション構成」の表（115〜121行目）

Tab4 と Tab5 の説明を変更する。

変更前:
> | Tab4 | Camera Settings Viewer | 全カメラの設定値一覧表示・設定一致チェック |
> | Tab5 | Calibration | カメラキャリブレーション（ライブビュー + ボード検出 + 自動キャプチャ + 計算 + エクスポート） |

変更後:
> | Tab4 | Camera Settings Viewer | 全カメラの設定値一覧表示・一致チェック（設定値、Exposure 実値、PTP 有効/Slave 状態） |
> | Tab5 | Calibration | カメラキャリブレーション（ライブビュー + ボード検出 + 自動キャプチャ + レンズモデル選択 + 計算 + エクスポート） |

### 2.5 「録画の仕組み」（123〜129行目)

ステップ5の後に補足を1行追加（リスト直後、「### 出力形式」の前）:
> 録画中も Multi View のライブビューは継続表示されます（録画開始・停止時に一時的に途切れます）。

### 2.6 「カメラキャリブレーション」セクション（140〜171行目）

**(a) ワークフロー手順4**（149行目）

変更前:
> 4. **キャリブレーション計算**: 4枚以上キャプチャ後、カメラ行列・歪み係数（8係数 Rational Model）・RMS再投影誤差を算出

変更後:
> 4. **キャリブレーション計算**: 4枚以上キャプチャ後、カメラ行列・歪み係数・RMS再投影誤差を算出。歪み係数はレンズモデル選択に従う（Normal: 標準5係数 k1,k2,p1,p2,k3 / Wide-Angle: Rational 8係数 k1,k2,p1,p2,k3,k4,k5,k6）

補足: 係数順序は OpenCV の格納順（`calibration_engine.py` / `calibration_exporter.py` は `flatten()` 順のまま出力する）。「k1〜k6,p1,p2」という並び替え表記は使わないこと（Codex レビュー指摘）。CHANGELOG の同種誤記は §2.9 で訂正する。

**(b) ボード設定の表**（154〜160行目）: 表の末尾（ArUco辞書の行の後）に1行追加:
> | レンズモデル | Normal（Wide-Angle と選択制） |

**(c) エクスポート形式の表**（166〜169行目）

変更前:
> | `cam{serial}_intrinsics.toml` | Pose2Sim互換（カメラ行列、歪み係数4パラメータ） |
> | `cam{serial}_intrinsics.json` | OpenCV完全互換（カメラ行列、歪み係数8パラメータ） |

変更後:
> | `cam{serial}_intrinsics.toml` | Pose2Sim互換（カメラ行列、歪み係数。係数の個数はレンズモデル選択に追従: Normal 5 / Wide-Angle 8） |
> | `cam{serial}_intrinsics.json` | OpenCV完全互換（カメラ行列、歪み係数。係数の個数は同上） |

### 2.7 「CLIツール」の表（175〜179行目）

変更前:
> | `tools/offline_calibration.py` | 保存済みChArUco画像からオフラインキャリブレーションを実行 |
> | `tools/raw_tool.py` | Rawファイルの検証・表示・エンコード |

変更後:
> | `tools/offline_calibration.py` | 保存済みChArUco画像からオフラインキャリブレーションを実行（`--lens`、`--use-spec-guess` / `--focal-mm` / `--pixel-pitch-mm`、`--fix-aspect-ratio` 対応） |
> | `tools/raw_tool.py` | Rawファイルの検証・表示・MP4エンコード（Constant QP。`--qp` 0〜51、デフォルト20） |

### 2.8 「ディレクトリ構成」（183〜213行目）

**(a)** `src/synchroCap/` のツリーで `device_resolver.py` の行の後に3行追加:
> │       ├── resourceselector.py      # IC4 リソースセレクタ
> │       ├── chktimestat.py           # タイムスタンプ統計
> │       └── ptp_sync_check.py        # PTP同期チェック

併せて直前の `device_resolver.py` 行の罫線を `└──` から `├──` に変更する（ツリーの整合）。

**(b)** `docs/` のツリーを変更する。

変更前:
> ├── docs/                            # ドキュメント
> │   ├── BACKLOG.md                   # 案件一覧
> │   ├── CHANGELOG.md                 # リリース履歴
> │   ├── architecture.md              # アーキテクチャ概要
> │   └── issues/                      # 個別案件フォルダ

変更後:
> ├── docs/                            # ドキュメント
> │   ├── BACKLOG.md                   # 案件一覧
> │   ├── CHANGELOG.md                 # リリース履歴
> │   ├── architecture.md              # アーキテクチャ概要
> │   ├── REQUIREMENTS_STANDARD.md     # 要求仕様書 記述基準
> │   ├── DESIGN_STANDARD.md           # 機能設計書 記述基準
> │   ├── BUGFIX_STANDARD.md           # 不具合修正 記述基準
> │   ├── REVIEW_CRITERIA.md           # レビュー基準
> │   ├── TECH_STACK.md                # 技術スタック定義書
> │   └── issues/                      # 個別案件フォルダ

### 2.9 docs/CHANGELOG.md の係数順序誤記の訂正

feat-022 の記載（現行55行目付近）にある係数順序の誤記を、実装（OpenCV 格納順）に合わせて訂正する。README 更新後に両者が矛盾するのを防ぐため（Codex レビュー指摘の推奨案を採用）。

変更前（該当行のうち係数表記部分）:
> Wide-Angle（Rational 8係数 k1〜k6,p1,p2）

変更後:
> Wide-Angle（Rational 8係数 k1,k2,p1,p2,k3,k4,k5,k6）

CHANGELOG のその他の行は変更しない。

## 3. 変更しないもの（保持確認）

- PTP 環境構築手順（ptp4l / phc2sys のコマンド例、手順1）、ffmpeg のインストール手順（手順3）。手順2は §2.2a のとおり本文を置換する
- 録画の仕組み5ステップの本文、出力形式・出力先
- ボード設定のデフォルト値（5×7、30.0/22.0 mm、DICT_6X6_250）、エクスポートのファイル名・保存先
- `tools/calibrate_intrinsics.py`（レガシー）の行、ドキュメントセクションのリンク
- Multi View タブの初期値（Start after 10秒等）は記載自体がないため追記しない（README 調査記録の「取り込み範囲の判断」参照）

## 4. 実施手順

1. §2.1, 2.2a, 2.2, 2.3〜2.9 を順に適用する
2. `git diff` で「§2 の10件のみ」が変更されていることを確認する（特に §3 の保持対象が変わっていないこと）
3. 完了処理: BACKLOG.md の update-004 行を Open 表から削除し Closed 表先頭へ移動（`| [update-004](issues/update-004-readme-refresh/) | Update | README.md の最新化（feat-016〜024 の追従） | {完了日} |`）、CHANGELOG.md（Unreleased > Changed）に記録、案件 README のステータスを Closed に更新

本案件はドキュメントのみの変更のため、pytest 実行・実機テストは不要。反映は Claude Code 本体が行う（セクション単位の修正8件で、委任のオーバーヘッドに見合わないため）。
