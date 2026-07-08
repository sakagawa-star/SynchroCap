# 機能設計書: Camera Settings Viewer - Exposure Consistency Check (feat-023)

## 1.1 対応要求マッピング

対応する要求仕様書: `docs/issues/feat-023-viewer-exposure-check/requirements.md`

| 要求ID | 設計セクション |
|--------|----------------|
| FR-001 (Exposure列の表示) | 1.4.1, 1.4.2 |
| FR-002 (一致判定・2台以上) | 1.4.3 |
| FR-003 (1台以下は無条件OK) | 1.4.3 |
| FR-004 (NGハイライト) | 1.4.4 |
| FR-005 (サマリー反映) | 1.4.4 |

## 1.2 システム構成

アプリケーション本体の変更対象は1ファイルのみ:

```
src/synchroCap/ui_camera_settings_viewer.py   # CameraSettingsViewerWidget
```

テストコードは対象外として新規追加する（要求仕様書 1.5 制約条件に準拠）:

```
tests/test_camera_settings_viewer_exposure.py   # 新規（テスト設計セクション参照）
tests/results/feat-023_test_result.txt          # 新規（pytest -v 出力の保存先）
```

依存関係の変更なし（imagingcontrol4, PySide6, channel_registry, device_resolver は既存のまま）。

既存の処理パイプラインに乗せる。新規クラス・新規モジュールは作らない:

```
refresh()
  └─ _fetch_all_camera_settings()
       └─ _fetch_single_camera()
            └─ _read_properties()          ← exposure読み取りを追加
  └─ _check_consistency()                  ← exposure専用判定を追加
  └─ _update_table()                       ← 変更不要（列定義駆動で自動追従）
```

## 1.3 技術スタック

- Python 3.10 / PySide6 / imagingcontrol4（すべて既存。追加ライブラリなし。`docs/TECH_STACK.md` の更新不要）

## 1.4 各機能の詳細設計

### 1.4.1 定数・データクラスの変更 (FR-001)

`COLUMNS` のAE列の右隣（インデックス7）に `"Exposure (µs)"` を挿入し、AG列を8にずらす:

```python
COLUMNS = [
    "Camera",         # 0
    "Resolution",     # 1
    "PixelFormat",    # 2
    "FPS",            # 3
    "Trigger (fps)",  # 4
    "AWB",            # 5
    "AE",             # 6
    "Exposure (µs)",  # 7  ← 追加
    "AG",             # 8
]
```

`SETTING_COLUMNS` の `"auto_exposure"` の直後に `"exposure"` を挿入:

```python
SETTING_COLUMNS = [
    "resolution",
    "pixel_format",
    "framerate",
    "trigger_interval",
    "auto_white_balance",
    "auto_exposure",
    "exposure",        # ← 追加
    "auto_gain",
]
```

`COLUMN_WIDTHS` を新しい列インデックスに合わせて更新する。Exposure列（インデックス7）は幅 **110** px（`99999.9` µs ＋ヘッダー "Exposure (µs)" が収まる幅）、AG列はインデックス8で幅90のまま:

```python
COLUMN_WIDTHS = {
    1: 120,   # Resolution
    2: 100,   # PixelFormat
    3: 70,    # FPS
    4: 100,   # Trigger (fps)
    5: 90,    # AWB
    6: 90,    # AE
    7: 110,   # Exposure (µs)
    8: 90,    # AG
}
```

`CameraSettings` データクラスに `auto_exposure` の直後にフィールド `exposure: str` を追加する。

**設計判断（ADR）**: `_fetch_single_camera()` は `CameraSettings(channel_id=..., serial=..., **props)` とkwargs展開で構築するため、フィールド順は動作に影響しないが、可読性のためテーブル列順と一致させる。

### 1.4.2 Exposure値の読み取り (FR-001)

`_read_properties()` 内で、`auto_exposure` を読み取った**後**に `exposure` を読み取る。表示文字列の決定ロジック:

```python
# _read_properties() 内、auto_exposure 読み取りの直後に追加
result["exposure"] = self._read_exposure(prop_map, result["auto_exposure"])
```

新規プライベートメソッド `_read_exposure()`:

```python
def _read_exposure(self, prop_map, auto_exposure: str) -> str:
    """Read ExposureTime (µs). Returns 'Auto' if AE is not Off."""
    if auto_exposure == "N/A":
        return "N/A"
    if auto_exposure != "Off":
        return "Auto"
    prop_id = getattr(ic4.PropId, "EXPOSURE_TIME", None)
    value = None
    if prop_id is not None:
        try:
            value = prop_map.get_value_float(prop_id)
        except (ic4.IC4Exception, AttributeError, TypeError, ValueError):
            value = None
    if value is None:
        try:
            value = prop_map.get_value_float("ExposureTime")
        except Exception:
            return "N/A"
    if value is None:
        return "N/A"
    return f"{value:.1f}"
```

（コード例は意図の伝達が目的であり、そのままコピーする前提ではない。）

条件分岐の全網羅:

| 条件 | 戻り値 |
|------|--------|
| `auto_exposure == "N/A"`（AE読み取り失敗） | `"N/A"` |
| `auto_exposure != "Off"`（"Continuous", "Once", その他 "N/A" 以外すべて） | `"Auto"` |
| AE=Off かつ PropId読み取り成功 | `f"{value:.1f}"`（例: `"5000.0"`） |
| AE=Off かつ PropId失敗・文字列キー `"ExposureTime"` 成功 | `f"{value:.1f}"` |
| AE=Off かつ 両方失敗 | `"N/A"` |

**設計判断（ADR）**:
- **採用**: PropId（`ic4.PropId.EXPOSURE_TIME`）優先＋文字列キー `"ExposureTime"` フォールバック。既存の `_read_str_prop()` および Tab2（`ui_camera_settings.py:984-1087`）と同じ流儀。
- **採用**: `auto_exposure` の読み取り結果（AE列用に取得済みの文字列）を引数で受け取り再利用する。**却下案**: `_read_exposure()` 内で `ExposureAuto` を再読み取り — 同一プロパティの二重読み取りになるため却下。
- **採用**: `auto_exposure == "N/A"`（AE読み取り失敗）のときは `"N/A"` を返す — 要求FR-001「読み取りに失敗したカメラは N/A 表示」に整合。`"N/A"` は必ずNG判定（1.4.3）になるため安全側でもある。**却下案**: `"Auto"` を返す — 「読み取り失敗」と「AE有効」は意味が異なり、FR-001の受け入れ基準に反するため却下。
- **採用**: 表示・比較とも `.1f` 文字列。**却下案**: float値の許容誤差比較 — カメラは設定値をクオンタイズして保持するため過剰。既存項目の「文字列完全一致」方式との一貫性を優先。

`_read_properties()` が例外で丸ごと失敗した場合の既存フォールバック `{col: "N/A" for col in SETTING_COLUMNS}` は、`SETTING_COLUMNS` に `"exposure"` を追加した時点で自動的に `exposure="N/A"` を含む。追加対応不要。

### 1.4.3 一致判定 (FR-002, FR-003)

`_check_consistency()` を変更する。既存ロジックは全列共通の「set集合サイズ==1」判定だが、`exposure` 列のみ専用判定を追加する:

```python
def _check_consistency(self, data: List[CameraSettings]) -> dict[str, bool]:
    if len(data) <= 1:
        return {col: True for col in SETTING_COLUMNS}

    result: dict[str, bool] = {}
    for col in SETTING_COLUMNS:
        values = [getattr(cam, col) for cam in data]
        if col == "exposure":
            result[col] = self._check_exposure_consistency(values)
        else:
            result[col] = len(set(values)) == 1
    return result

@staticmethod
def _check_exposure_consistency(values: list[str]) -> bool:
    """OK only when every camera has AE=Off and identical exposure."""
    if any(v in ("Auto", "N/A") for v in values):
        return False
    return len(set(values)) == 1
```

判定表（`values` = Exposure列表示文字列のリスト、カメラ2台以上）:

| values の状態 | 判定 |
|---------------|------|
| 1つでも `"Auto"` を含む（AE≠Off のカメラあり） | NG (False) |
| 1つでも `"N/A"` を含む（読み取り失敗あり） | NG (False) |
| 全て数値文字列かつ全一致（例: 全て `"5000.0"`） | OK (True) |
| 全て数値文字列だが不一致（例: `"5000.0"` と `"4000.0"`） | NG (False) |

- FR-003（1台以下）: 既存の `len(data) <= 1` 早期return が `exposure` を含む全列をTrueにするため、追加コード不要。
- **設計判断（ADR）**: 全カメラが `"Auto"` で揃っていても NG。理由: AE有効時は露光時間が独立変動しシャッタータイミングが揃わないため（要求仕様書 1.1 参照）。既存の「値が揃えばOK」ルールの唯一の例外であり、これが本案件の核心。
- 注意: 全カメラが `"N/A"` で揃った場合、既存列は OK 判定（`len(set)==1`）だが、exposure列は NG とする。読み取り失敗は一致の保証にならないため。

### 1.4.4 テーブル更新・ハイライト・サマリー (FR-004, FR-005)

**変更不要**。既存の `_update_table()` / `refresh()` は `SETTING_COLUMNS` と `consistency` dict を駆動源とする列定義駆動の実装のため、1.4.1〜1.4.3 の変更だけで以下が自動的に成立する:

- カメラ行への `exposure` 値表示（`_update_table()` の `SETTING_COLUMNS` ループ）
- Match行への OK/NG 表示と `#FFCCCC` ハイライト（`_apply_cell_highlight()`）
- NG時の全カメラ行ハイライト
- サマリー `all(consistency.values())` へのexposure列の算入

### エラーハンドリング

| エラー | 検出 | 処理 | ログ |
|--------|------|------|------|
| `ExposureTime` 読み取り失敗（PropIdなし・例外） | `_read_exposure()` 内 try/except | `"N/A"` 表示 → NG判定 | なし（既存項目の読み取り失敗もログなしのため一貫性を維持） |
| `ExposureAuto` 読み取り失敗 | 既存 `_read_str_prop()` が `"N/A"` を返す | `"N/A"` 表示 → NG判定 | 同上 |
| `_read_properties()` 全体の例外 | 既存の `_fetch_single_camera()` の except | 全列 `"N/A"`（既存動作） | 既存の `[viewer] Ch-XX: read_properties failed:` |

### 境界条件

| 条件 | 振る舞い |
|------|----------|
| カメラ0台 | 既存動作（テーブル空・メッセージ表示）。変更なし |
| カメラ1台 | 全列無条件OK（FR-003） |
| 全カメラ AE=Continuous | Exposure列 全行 `Auto` 表示、NG。AE列は一致のためOK |
| AE混在（Off と Continuous） | AE列NG、Exposure列もNG |
| ExposureTime が 0.0 | `"0.0"` として通常比較（読み取れた値として扱う） |

## 1.5 状態遷移

なし（Viewerはステートレス。refresh毎に全再取得・全再描画する既存設計を踏襲）。

## 1.6 ファイル・ディレクトリ設計

アプリケーション実行時の入出力ファイル・設定ファイルはなし。テスト結果ファイルのみ `tests/results/feat-023_test_result.txt` に保存する（pytest `-v` 出力をそのまま保存。CLAUDE.md のテストルールに準拠）。

## 1.7 インターフェース定義

公開インターフェースの変更なし（`refresh()` のシグネチャ・呼び出し元は不変）。

新規プライベートメソッド（`CameraSettingsViewerWidget` 内）:

```python
def _read_exposure(self, prop_map, auto_exposure: str) -> str
    # prop_map: ic4 PropertyMap
    # auto_exposure: AE列用に読み取り済みの文字列 ("Off"/"Continuous"/"Once"/"N/A")
    # 戻り値: ".1f"数値文字列 / "Auto" / "N/A"

@staticmethod
def _check_exposure_consistency(values: list[str]) -> bool
    # values: 全カメラのExposure列表示文字列（len >= 2 で呼ばれる）
    # 戻り値: OK=True / NG=False
```

変更されるデータ構造:

| 対象 | 変更 |
|------|------|
| `COLUMNS` | インデックス7に `"Exposure (µs)"` 挿入（AGは8へ） |
| `SETTING_COLUMNS` | `"auto_exposure"` の直後に `"exposure"` 挿入 |
| `COLUMN_WIDTHS` | `7: 110` 追加、AG を `8: 90` に変更 |
| `CameraSettings` | `exposure: str` フィールド追加（`auto_exposure` の直後） |

## 1.8 ログ・デバッグ設計

追加ログなし。既存の `[viewer] refresh start` / `[viewer] refresh done – N cameras, OK/NG` および読み取り失敗ログをそのまま利用する（既存項目も個別読み取り失敗のログを出さない方針のため一貫性を維持）。

## テスト設計

`tests/test_camera_settings_viewer_exposure.py` を新規作成する。GUIとic4実機を使わずにテスト可能な純粋ロジックを対象とする:

1. `_check_exposure_consistency()`: 全一致OK / 値不一致NG / Auto混入NG / 全AutoでもNG / N/A混入NG / 全N/AでもNG
2. `_read_exposure()`: prop_mapをモックし、AE=Off＋読み取り成功で `.1f` 文字列 / AE=Continuousで `Auto`（prop_map非アクセス） / AE=N/Aで `N/A`（prop_map非アクセス） / 読み取り例外で `N/A`
3. `_check_consistency()` 統合: 1台でexposure含め全True / 2台でexposureのみ専用判定が呼ばれること
4. 定数整合性: `len(COLUMNS) == len(SETTING_COLUMNS) + 1`、`CameraSettings` フィールドと `SETTING_COLUMNS` の対応

テスト実行: `micromamba run -n SynchroCap pytest -v`（Subagent使用）。結果は `tests/results/feat-023_test_result.txt` に保存する。
