# 機能設計書: Camera Settings Viewer - PTP Consistency Check (feat-024)

## 1.1 対応要求マッピング

対象要求仕様書: `docs/issues/feat-024-viewer-ptp-check/requirements.md`

| 要求ID | 設計セクション |
|--------|----------------|
| FR-001 (PTP列の追加) | 1.4.1, 1.4.2 |
| FR-002 (PTP Status列の追加) | 1.4.1, 1.4.3 |
| FR-003 (PTP列の判定) | 1.4.4 |
| FR-004 (PTP Status列の判定) | 1.4.4 |
| FR-005 (カメラ1台のときの判定) | 1.4.4 |
| FR-006 (NGハイライト) | 1.4.5 |
| FR-007 (サマリー判定) | 1.4.5 |
| FR-008 (取得失敗カメラのNG反映) | 1.4.8 |

## 1.2 システム構成

- **変更ファイル**: `src/synchroCap/ui_camera_settings_viewer.py` のみ（クラス `CameraSettingsViewerWidget`、モジュール定数、dataclass `CameraSettings`）
- **新規ファイル**: `tests/test_viewer_ptp_check.py`（単体テスト）
- **依存関係の変化**: なし（imagingcontrol4, PySide6 の既存依存のみ。import追加なし）
- **参照実装**: `src/synchroCap/ui_multi_view.py` の `_read_ptp()`（プロパティ名 `PtpEnable`/`PtpStatus` と enable文字列の正規化ロジックの出典。コードは共有せず、Viewer側に独立実装する）

## 1.3 技術スタック

既存のまま。Python 3.10 / PySide6 / imagingcontrol4。新規ライブラリなし（`docs/TECH_STACK.md` の更新不要）。

## 1.4 詳細設計

### 1.4.1 定数・データ構造の変更

```python
# COLUMNS: 末尾（AGの右）に2列追加
COLUMNS = [
    "Camera", "Resolution", "PixelFormat", "FPS", "Trigger (fps)",
    "AWB", "AE", "Exposure (µs)", "AG",
    "PTP",          # 追加 (col 9)
    "PTP Status",   # 追加 (col 10)
]

# SETTING_COLUMNS: 末尾に2フィールド追加
SETTING_COLUMNS = [
    ..., "auto_gain",
    "ptp_enable",   # 追加
    "ptp_status",   # 追加
]

# 絶対値判定の対象列と期待値（1.4.4で使用）
ABSOLUTE_CHECK_COLUMNS = {
    "ptp_enable": "On",
    "ptp_status": "Slave",
}

# COLUMN_WIDTHS: 追加
COLUMN_WIDTHS = {
    ...,
    9: 70,    # PTP
    10: 100,  # PTP Status
}
```

`CameraSettings` dataclass に `ptp_enable: str` と `ptp_status: str` をフィールド末尾に追加する。

> 本書のコードスニペットは意図の伝達が目的であり、そのままコピーして使うものではない。

### 1.4.2 PTP列の読み取り（FR-001）

`_read_properties()` の末尾に追加し、新メソッド `_read_ptp_enable()` を呼ぶ。

- **入力**: `prop_map`（`ic4.PropertyMap`）
- **出力**: str（"On" / "Off" / "N/A" のいずれか）
- **処理ロジック**:
  1. `prop_map.get_value_str("PtpEnable")` を try で読む。例外（`Exception` 全般。既存 `_read_str_prop()` のfallback読みと同じ広さ）→ `prop_map.get_value_str("GevIEEE1588Enable")` を try で読む。これも例外 → "N/A" を返す。
  2. 読み取った文字列を `str(value).strip().lower()` で正規化する。
  3. 正規化結果が `{"true", "1", "on"}` → "On"、`{"false", "0", "off"}` → "Off"、それ以外 → "N/A"。
- プロパティ名の探索順 `["PtpEnable", "GevIEEE1588Enable"]` は録画側・`ptp_sync_check.py` と同一（`ic4.PropId` 定数の探索は行わない。文字列キーのみ）。正規化集合はTab3 `_read_ptp()` と同一。

### 1.4.3 PTP Status列の読み取り（FR-002）

新メソッド `_read_ptp_status()`。

- **入力**: `prop_map`
- **出力**: str（"N/A" または trim 済みステータス文字列。値域はカメラ依存で "Master"/"Slave"/中間ステータス文字列）
- **処理ロジック**:
  1. `prop_map.get_value_str("PtpStatus")` を try で読む。例外 → `prop_map.get_value_str("GevIEEE1588Status")` を try で読む。これも例外 → "N/A"。探索順 `["PtpStatus", "GevIEEE1588Status"]` は録画側 `_get_ptp_status()` と同一（FR-004が録画開始条件の事前確認であるため、録画側と同じ環境で同じ結果を返す必要がある）。
  2. `str(value).strip()` した結果が空文字列 → "N/A"、それ以外 → そのまま返す。
- Tab3と異なり "Unknown" への丸めは行わない（設計判断: Tab4は診断用一覧なので中間ステータスの生値がそのまま有用。丸めると "Listening" と "Uncalibrated" の区別がつかない。却下案: Tab3と同じMaster/Slave/Unknown丸め）。

### 1.4.4 判定ロジック（FR-003, FR-004, FR-005）

`_check_consistency()` を以下の構造に変更する。

```python
def _check_consistency(self, data):
    result = {}
    for col in SETTING_COLUMNS:
        values = [getattr(cam, col) for cam in data]
        if col in ABSOLUTE_CHECK_COLUMNS:
            # 絶対値判定: カメラ台数に関わらず全カメラが期待値であること
            expected = ABSOLUTE_CHECK_COLUMNS[col]
            result[col] = all(v == expected for v in values)
        elif len(data) <= 1:
            # 既存列: 1台以下は無条件OK（従来動作の維持）
            result[col] = True
        elif col == "exposure":
            result[col] = self._check_exposure_consistency(values)
        else:
            result[col] = len(set(values)) == 1
    return result
```

- 既存の「`len(data) <= 1` なら全列True」の早期returnは、ループ内の分岐に移す。**既存8列の判定結果は全ケースで従来と同一**（1台以下→True、2台以上→従来ロジック）。
- 絶対値判定はカメラ1台でも適用される（FR-005）。`data` が1件で `ptp_enable == "Off"` なら `result["ptp_enable"] = False`。
- `data` が0件のときは呼び出し元 `refresh()` が早期returnするため `_check_consistency()` は呼ばれない（既存動作、変更なし）。なお `all([])` はTrueだが、この経路は到達しない。

### 1.4.5 表示・ハイライト・サマリー（FR-006, FR-007）

**変更不要**。既存の `_update_table()` と `refresh()` は `SETTING_COLUMNS` / `consistency` dict を走査する汎用実装のため、定数追加だけで以下が自動的に成立する:

- カメラ行への値表示（`getattr(cam, field)`）
- Match行の "OK"/"NG" 表示と `#FFCCCC` ハイライト（`_apply_cell_highlight()`）
- サマリー `all(consistency.values())`（FR-007）

### 1.4.6 エラーハンドリング

| エラー | 検出 | 処理 | ログ |
|--------|------|------|------|
| `PtpEnable` 読み取り失敗（ノードなし/通信エラー） | `get_value_str` の例外 | "N/A" 表示 → 絶対値判定でNG | なし（既存列の読み取り失敗も個別ログなしの方針に合わせる） |
| `PtpStatus` 読み取り失敗 | 同上 | 同上 | なし |
| `_read_properties()` 全体の失敗 | 既存の `except Exception` | 既存動作: 全フィールド "N/A"（`SETTING_COLUMNS` 走査のため新2列も自動で "N/A" になる） | 既存の `[viewer] Ch-XX: read_properties failed` |
| device_open 失敗 | 既存 | 既存動作: そのカメラをスキップ | 既存ログ |

### 1.4.7 境界条件

- **カメラ0台**: 既存動作（テーブル空、メッセージ表示、判定なし）。変更なし。
- **カメラ1台**: 既存8列はOK固定、PTP2列は絶対値判定（FR-005）。
- **PTP収束途中**: `PtpStatus` が中間ステータス文字列 → 生値表示＋NG判定。仕様通り（要求仕様書 1.4）。
- **`PtpEnable` が想定外の文字列**（"true"/"false"系以外）: "N/A" 表示＋NG判定。

### 1.4.8 取得失敗カメラのNG反映（FR-008）

`refresh()` と `_fetch_all_camera_settings()` を変更する。

- `_fetch_all_camera_settings()` の戻り値を `(results, failed_count)` のタプルに変更する。`failed_count` は「割り当て済みチャンネルのうち、デバイス未発見（`find_device_for_entry()` が None）、`device_open` 失敗のいずれかで `_fetch_single_camera()` が None を返した件数」。
- `refresh()` の変更（分岐は以下の4経路で網羅。判定順もこの順）:
  1. `data` が空かつ `failed_count == 0`（割り当て0件） → 既存動作（テーブル空＋サマリー空＋"No cameras connected" メッセージ表示）。
  2. `data` が空かつ `failed_count >= 1`（全滅） → テーブル空（`setRowCount(0)`）、サマリーを `f"All Settings Match: NG ({failed_count} camera(s) unreachable)"`、メッセージラベルを "No assigned cameras reachable." にして表示する。
  3. `data` が1件以上かつ `failed_count == 0` → 既存動作（"All Settings Match: OK/NG"）。
  4. `data` が1件以上かつ `failed_count >= 1` → 列判定・テーブル表示は成功カメラのみで既存通り行うが、サマリーは列判定の結果に関わらず `f"All Settings Match: NG ({failed_count} camera(s) unreachable)"` とする。メッセージラベルは非表示。
- メッセージラベル（`_message_label`）は現状コンストラクタで固定文言のため、経路1・2で refresh のたびに `setText()` で該当文言を設定してから `show()` する（経路1: "No cameras connected. Please assign channels in Channel Manager." / 経路2: "No assigned cameras reachable."）。経路3・4では `hide()`（既存動作）。
- 列ごとのMatch行判定・ハイライトは成功カメラのみを対象とする（変更なし）。
- 既存の `[viewer] Ch-XX: device not found / device_open failed` ログは維持する。

## 1.5 状態遷移

なし（Viewerはステートレス。refresh ごとに全再取得・全再描画する既存構造のまま）。

## 1.6 ファイル・ディレクトリ設計

入出力ファイルなし。設定ファイルなし。

- テストコード: `tests/test_viewer_ptp_check.py`
- テスト結果: `tests/results/feat-024_test_result.txt`（pytest `-v` 出力をそのまま保存）

## 1.7 インターフェース定義

| メソッド | シグネチャ | 責務 |
|----------|-----------|------|
| `_read_ptp_enable` | `(self, prop_map) -> str` | `PtpEnable`（fallback: `GevIEEE1588Enable`）を読み "On"/"Off"/"N/A" に正規化（1.4.2） |
| `_read_ptp_status` | `(self, prop_map) -> str` | `PtpStatus`（fallback: `GevIEEE1588Status`）を読み trim 済み文字列 or "N/A" を返す（1.4.3） |
| `_check_consistency` | `(self, data: List[CameraSettings]) -> dict[str, bool]` | 既存シグネチャ不変。内部ロジックのみ変更（1.4.4） |
| `_fetch_all_camera_settings` | `(self) -> tuple[List[CameraSettings], int]` | 戻り値を `(取得成功リスト, 取得失敗件数)` に変更（1.4.8）。呼び出し元は `refresh()` のみ |

上記以外の既存メソッドのシグネチャ変更なし。モジュール間の呼び出し方向の変化なし。

## 1.8 ログ・デバッグ設計

既存の `refresh()` の `print("[viewer] ...")` ログのみ（変更なし）。新規ログポイントは追加しない（プロパティ2個の読み取り失敗は "N/A"+NG 表示で可視化されるため）。

## 1.9 テスト設計

既存テストの流儀（`tests/test_viewer_exposure_check.py` があればそれ、なければ `stability_trigger` 等のロジック単体テスト方式）に従い、GUIを起動せずロジックを検証する。ic4実機は使わず、`prop_map` はスタブ（`get_value_str` が所定の値を返す/例外を投げるダミーオブジェクト）で代替する。

| # | テスト対象 | ケース |
|---|-----------|--------|
| 1 | `_read_ptp_enable` | "True"→"On", "false"→"Off", "1"→"On", "0"→"Off", 想定外文字列→"N/A", 例外→"N/A" |
| 2 | `_read_ptp_status` | "Slave"→"Slave", " Master "→"Master"(trim), "Listening"→"Listening", 空文字列→"N/A", 例外→"N/A" |
| 3 | `_check_consistency`(2台以上) | 全On+全Slave→両列True / 1台Off→ptp_enable False / 1台Master→ptp_status False / 1台N/A→該当列False / 中間ステータス→ptp_status False |
| 4 | `_check_consistency`(1台) | PTP Off・Status Listening の1台 → ptp_enable/ptp_status とも False、既存8列は True |
| 5 | 既存列の回帰 | 2台で既存列不一致→従来通りFalse、1台→既存8列True（既存動作が変わっていないこと） |
| 6 | フォールバック読み | `PtpStatus` が例外・`GevIEEE1588Status` が "Slave" → "Slave"（enable側も同様） |
| 7 | 取得失敗のNG反映 | 2台割り当て・1台取得失敗・成功1台が全項目正常 → サマリーが "NG (1 camera(s) unreachable)" / 失敗0台 → 従来文言 / 2台とも失敗（全滅） → サマリー "NG (2 camera(s) unreachable)"＋メッセージ "No assigned cameras reachable." / 割り当て0件 → "No cameras connected" 経路 |

## 1.10 設計判断の記録（ADR簡易版）

| 判断 | 採用案 | 却下案と理由 |
|------|--------|--------------|
| プロパティ名 | `Ptp*` → `GevIEEE1588*` の2段フォールバック（録画側 `_get_ptp_status()` と同一探索順） | `PtpEnable`/`PtpStatus` のみ: 録画側でSlave判定できる環境でViewerがN/A表示になり、録画開始条件の事前確認として不整合が生じる |
| 判定方式 | 絶対値判定（全On・全Slave） | 一致判定（全カメラ同一値）: 全カメラ揃ってOff/MasterでもOKになってしまい、録画前提条件（全Slave）の確認にならない |
| 1台以下の扱い | PTP2列は絶対値判定を適用 | 既存の無条件OK: PTPの有効性はカメラ間比較ではなく単体で意味を持つ条件のため、1台でもOff/非SlaveはNGとすべき |
| 中間ステータス表示 | 生値をそのまま表示 | Tab3同様の"Unknown"丸め: 診断用一覧では "Listening"/"Uncalibrated" の区別が有用 |
| ホスト側確認 | スコープ外 | pmc連携: sudo要求がGUIに不向き。既存の役割分担（アプリ=カメラ側、`ptp_sync_check.py`=ホスト込み）を維持 |
| 収束待ち | しない（ワンショット） | ポーリング/リトライ: 連続監視はTab3の役割。Tab4はスナップショット表示で再Refresh運用 |
