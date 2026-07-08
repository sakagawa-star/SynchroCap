# 要求仕様書: Camera Settings Viewer - Exposure Consistency Check (feat-023)

## 1.1 プロジェクト概要

- **何を作るか**: Tab4 (Camera Settings Viewer) の設定一致チェックテーブルに「Exposure (µs)」列を追加し、全カメラの露光時間が一致しているかを判定・表示する機能。
- **なぜ作るか**: SynchroCapは複数カメラのフレーム同期録画を目的とする。Exposure（露光時間）がカメラ間で不揃いだとシャッターが落ちるタイミングがずれ、フレーム同期が成立しなくなることが多い。録画前にExposureの一致を目視確認できるようにする。加えて、Auto Exposure（AE）が有効なカメラは露光時間が刻々と変動するため、全カメラでAE=Continuousに揃っていてもシャッタータイミングは揃わない。既存のAE列は「設定値が全カメラで同じか」しか判定しないため、この状態がOK判定になる穴があり、Exposure列でこの穴を塞ぐ。
- **誰が使うか**: SynchroCapで同期録画を行うオペレーター（開発者本人）。
- **どこで使うか**: Linux (Ubuntu) 上のSynchroCap GUIアプリケーション。The Imaging Source製GigEカメラ（DFK 33GR0234）を複数台接続した環境。

## 1.2 用語定義

| 用語 | 定義 |
|------|------|
| Tab4 / Viewer | Camera Settings Viewerタブ。`src/synchroCap/ui_camera_settings_viewer.py` の `CameraSettingsViewerWidget` |
| Exposure | カメラの露光時間。GenICamプロパティ `ExposureTime`（float、単位µs） |
| AE | Auto Exposure。GenICamプロパティ `ExposureAuto`（enum: "Off" / "Continuous" / "Once" のいずれかの文字列） |
| 一致チェック | Viewerの各設定項目について、全カメラの値が同一かを判定する既存機構（`_check_consistency()`） |
| Match行 | テーブル最下行。各列の判定結果を "OK" / "NG" で表示する既存行 |
| NGハイライト | 判定NGの列について、Match行セルおよび全カメラ行セルの背景を `#FFCCCC` にする既存機構 |

本書の用語は機能設計書・コードでも同一のものを使用する。

## 1.3 機能要求一覧

### FR-001: Exposure列の追加

- **機能名**: Exposure列の表示
- **概要**: テーブルのAE列の右隣に「Exposure (µs)」列を追加し、各カメラの `ExposureTime` の値を表示する。
- **入力**: Viewerの refresh 実行（既存トリガー。タブ切り替え時）。各カメラの `ExposureTime`（float, µs）および `ExposureAuto`（文字列）。
- **出力**:
  - `ExposureAuto` が "Off" のカメラ: `ExposureTime` を小数点以下1桁の文字列（例: `5000.0`）で表示する。
  - `ExposureAuto` が "Off" 以外（"Continuous"、"Once"、その他の文字列）のカメラ: 文字列 `Auto` を表示する。
  - `ExposureTime` または `ExposureAuto` の読み取りに失敗したカメラ: 文字列 `N/A` を表示する。
- **受け入れ基準**: AE=Offのカメラで数値、AE=Continuousのカメラで `Auto`、読み取り失敗時に `N/A` がそれぞれ表示されること。

### FR-002: Exposure一致判定（カメラ2台以上）

- **機能名**: Exposure一致判定
- **概要**: カメラが2台以上のとき、Exposure列の判定を行い、Match行に "OK" / "NG" を表示する。
- **入力**: FR-001で得た各カメラのExposure列表示文字列。
- **出力**: 以下の条件を**すべて**満たすときのみ "OK"、それ以外は "NG"。
  1. 全カメラの `ExposureAuto` が "Off" である（表示文字列が `Auto` のカメラが1台もない）。
  2. 全カメラのExposure列表示文字列（`.1f` 形式）が同一である。
  3. 表示文字列が `N/A` のカメラが1台もない。
- **受け入れ基準**:
  - 全カメラ AE=Off かつ Exposure表示文字列一致 → "OK"。
  - 1台でも AE≠Off → "NG"（全カメラでAE設定が揃っていても "NG"）。
  - AE=Off だが値が不一致 → "NG"。
  - 1台でも `N/A` → "NG"。

### FR-003: Exposure一致判定（カメラ1台以下）

- **機能名**: 単独カメラ時の判定省略
- **概要**: 設定取得に成功したカメラが1台のとき、Exposure列は既存項目と同様に無条件で "OK" とする（AE=Continuousであっても "OK"）。設定取得に成功したカメラが0台のときは既存動作のまま（テーブルは空、Match行は表示されず、"No cameras connected" メッセージを表示。判定は行わない）。
- **入力**: 設定取得成功カメラ数（1）。
- **出力**: Match行のExposure列に "OK"。
- **受け入れ基準**: カメラ1台接続・AE=Continuousの状態で refresh しても、Exposure列を含む全列が "OK" であること。既存の `_check_consistency()` の `len(data) <= 1` 分岐と同じ動作。カメラ0台のときはMatch行自体が表示されないこと（既存動作の維持）。

### FR-004: NGハイライト

- **機能名**: Exposure列のNGハイライト
- **概要**: FR-002で "NG" 判定のとき、既存機構と同一の方法でExposure列をハイライトする。
- **入力**: FR-002の判定結果。
- **出力**: Match行のExposure列セルおよび全カメラ行のExposure列セルの背景色を `#FFCCCC` にする。
- **受け入れ基準**: NG時にExposure列全体（カメラ行＋Match行）が赤ハイライトされること。OK時はハイライトなし。

### FR-005: サマリー判定への組み込み

- **機能名**: All Settings Matchサマリーへの反映
- **概要**: 画面下部の "All Settings Match: OK/NG" サマリーの判定対象にExposure列を含める。
- **入力**: 全列（既存7列＋Exposure列）の判定結果。
- **出力**: 全列OKのときのみ "All Settings Match: OK"、Exposure列がNGなら "All Settings Match: NG"。
- **受け入れ基準**: 既存7列がすべてOKでもExposure列がNGならサマリーが "NG" になること。

## 1.4 非機能要求

- **パフォーマンス**: refresh 1回あたりの追加処理は、カメラ1台につき `ExposureTime` のプロパティ読み取り1回のみ（`ExposureAuto` は既存のAE列読み取り値を再利用する）。refresh全体の所要時間への影響は体感不能なレベル（プロパティ読み取り1回は数ms以下）であること。
- **対応環境**: 既存Viewerと同一（Linux, Python 3.10, PySide6, imagingcontrol4）。新規要件なし。
- **信頼性**: プロパティ読み取り失敗時にアプリケーションがクラッシュしないこと。失敗は `N/A` 表示＋NG判定（FR-001, FR-002）で扱う。

## 1.5 制約条件

- 使用ライブラリは既存のまま（imagingcontrol4, PySide6）。新規ライブラリの追加はしない。
- **カメラ設定変更禁止ルール**（CLAUDE.md）: Viewerは読み取り専用。`ExposureTime` / `ExposureAuto` への書き込みは行わない。device_open → プロパティ読み取り → device_close のみ。
- アプリケーション本体の変更対象ファイルは `src/synchroCap/ui_camera_settings_viewer.py` のみとする。テストコードの新規追加（`tests/` 配下）およびテスト結果ファイルの保存（`tests/results/` 配下）は許可する（CLAUDE.md のテストルールに従う）。
- ネットワーク・ファイル出力・設定ファイルの追加はない。

## 1.6 優先順位

| 要求ID | MoSCoW |
|--------|--------|
| FR-001 | Must |
| FR-002 | Must |
| FR-003 | Must |
| FR-004 | Must |
| FR-005 | Must |

MVP = FR-001〜FR-005 すべて（本案件は単一の小機能であり、全要求がMVP範囲）。

## スコープ外（Won't）

- Gainの実値、White Balanceの実値の一致チェック（White BalanceはAWBがContinuousでなければ運用上問題ないため対象外）。
- AE=Onのカメラに対するExposure実測値の表示（`Auto` 表示で足りる）。
- 許容誤差付きのfloat比較（カメラは設定値をクオンタイズして保持するため、`.1f` 文字列の完全一致で実用上十分）。
