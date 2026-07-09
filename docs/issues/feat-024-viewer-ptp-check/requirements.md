# 要求仕様書: Camera Settings Viewer - PTP Consistency Check (feat-024)

## 1.1 プロジェクト概要

- **何を作るか**: Tab4 (Camera Settings Viewer) の設定一致チェックテーブルに「PTP」列（PTP有効/無効）と「PTP Status」列（Master/Slave）を追加し、全カメラがPTP有効かつSlaveであるかを判定・表示する機能。
- **なぜ作るか**: SynchroCapの録画はPTP同期を前提とし、録画開始の前提条件は「全カメラがPTP Slaveであること」（`recording_controller.py` の `_wait_all_slaves()`）。現状この確認はTab3 (Multi View) のスロットごとのラベル表示か、録画開始時のタイムアウト待ちでしか分からない。Tab4で他の設定項目と同じ一覧形式で録画前に一括確認できるようにする。
- **誰が使うか**: SynchroCapで同期録画を行うオペレーター（開発者本人）。
- **どこで使うか**: Linux (Ubuntu) 上のSynchroCap GUIアプリケーション。The Imaging Source製GigEカメラ（DFK 33GR0234）を複数台接続し、ホストPC上で ptp4l がPTP Grandmasterとして動作している環境。

## 1.2 用語定義

| 用語 | 定義 |
|------|------|
| Tab4 / Viewer | Camera Settings Viewerタブ。`src/synchroCap/ui_camera_settings_viewer.py` の `CameraSettingsViewerWidget` |
| PTP | Precision Time Protocol (IEEE 1588)。複数機器の時刻同期プロトコル |
| PtpEnable | PTPの有効/無効を示すGenICamプロパティ（bool。文字列読み取りで "True"/"False"） |
| PtpStatus | PTPの状態を示すGenICamプロパティ（enum文字列。"Master", "Slave" のほか、収束途中の中間ステータス文字列を取り得る。DFK 33GR0234 で観測される中間ステータスの正確な集合は仕様非公開のため、本仕様では "Master"/"Slave" 以外をすべて中間ステータスとして扱う） |
| Slave | PTPで他ノードの時刻に追従する状態。ホストPCがGrandmasterである正常構成では全カメラがSlaveになる |
| 絶対値判定 | 「全カメラで値が同一か」ではなく「全カメラが特定の値か」で判定する方式。本案件のPTP列・PTP Status列で使用 |
| 一致チェック | Viewerの各設定項目の判定機構（`_check_consistency()`）。既存列は「全カメラで値が同一か」で判定する |
| Match行 | テーブル最下行。各列の判定結果を "OK" / "NG" で表示する既存行 |
| NGハイライト | 判定NGの列について、Match行セルおよび全カメラ行セルの背景を `#FFCCCC` にする既存機構 |

本書の用語は機能設計書・コードでも同一のものを使用する。

## 1.3 機能要求一覧

### FR-001: PTP列の追加

- **機能名**: PTP列（有効/無効）の表示
- **概要**: テーブルのAG列の右隣に「PTP」列を追加し、各カメラの `PtpEnable` の値を表示する。
- **入力**: Viewerの refresh 実行（既存トリガー。タブ切り替え時）。各カメラの `PtpEnable`（文字列読み取り）。
- **出力**:
  - 読み取り文字列を trim・小文字化した結果が "true", "1", "on" のいずれか: `On` を表示する。
  - 同結果が "false", "0", "off" のいずれか: `Off` を表示する。
  - 読み取りに失敗した、または上記のいずれにも該当しない文字列: `N/A` を表示する。
- **受け入れ基準**: PTP有効のカメラで `On`、無効のカメラで `Off`、読み取り失敗時に `N/A` がそれぞれ表示されること。

### FR-002: PTP Status列の追加

- **機能名**: PTP Status列の表示
- **概要**: PTP列の右隣に「PTP Status」列を追加し、各カメラの `PtpStatus` の値を表示する。
- **入力**: Viewerの refresh 実行。各カメラの `PtpStatus`（enum文字列読み取り）。
- **出力**:
  - 読み取りに成功: 読み取った文字列を trim してそのまま表示する（例: `Slave`, `Master`, `Listening`）。中間ステータスも生の文字列で表示する（Tab3の "Unknown" 丸めはせず、診断情報として生値を見せる）。
  - 読み取りに失敗、または trim 後が空文字列: `N/A` を表示する。
- **受け入れ基準**: Slave状態のカメラで `Slave`、Master状態のカメラで `Master`、読み取り失敗時に `N/A` が表示されること。

### FR-003: PTP列の判定（絶対値判定）

- **機能名**: PTP有効判定
- **概要**: PTP列の判定を行い、Match行に "OK" / "NG" を表示する。
- **入力**: FR-001で得た各カメラのPTP列表示文字列。
- **出力**: 全カメラの表示文字列が `On` のときのみ "OK"、それ以外（`Off` または `N/A` が1台でもある）は "NG"。
- **受け入れ基準**:
  - 全カメラ PTP有効 → "OK"。
  - 1台でも PTP無効 → "NG"（全カメラで揃って `Off` でも "NG"）。
  - 1台でも `N/A` → "NG"。

### FR-004: PTP Status列の判定（絶対値判定）

- **機能名**: PTP Slave判定
- **概要**: PTP Status列の判定を行い、Match行に "OK" / "NG" を表示する。
- **入力**: FR-002で得た各カメラのPTP Status列表示文字列。
- **出力**: 全カメラの表示文字列が `Slave` のときのみ "OK"、それ以外（`Master`、中間ステータス、`N/A` が1台でもある）は "NG"。
- **受け入れ基準**:
  - 全カメラ Slave → "OK"。
  - 1台でも Master → "NG"。
  - 1台でも中間ステータス（"Master"/"Slave" 以外の文字列） → "NG"。
  - 1台でも `N/A` → "NG"。

### FR-005: カメラ1台のときの判定

- **機能名**: 単独カメラ時の絶対値判定の適用
- **概要**: 設定取得に成功したカメラが1台のときも、FR-003・FR-004の絶対値判定をそのまま適用する。既存列の「カメラ1台以下は無条件OK」（`_check_consistency()` の `len(data) <= 1` 分岐）はPTP列・PTP Status列には適用しない。理由: 既存列の判定は「カメラ間の一致」であり比較対象がなければ常に成立するが、PTPの判定は「有効かつSlaveであること」というカメラ台数に依存しない条件であるため。設定取得に成功したカメラが0台のときは既存動作のまま（テーブルは空、Match行は表示されず、"No cameras connected" メッセージを表示。判定は行わない）。
- **入力**: 設定取得成功カメラ数（1）と、そのカメラのPTP列・PTP Status列表示文字列。
- **出力**: カメラ1台でも、PTP=`Off` なら PTP列 "NG"、Status≠`Slave` なら PTP Status列 "NG"。既存8列は従来通り無条件 "OK"。
- **受け入れ基準**: カメラ1台接続・PTP無効の状態で refresh すると、PTP列とPTP Status列が "NG"、既存8列が "OK" であること。

### FR-006: NGハイライト

- **機能名**: PTP列・PTP Status列のNGハイライト
- **概要**: FR-003・FR-004で "NG" 判定のとき、既存機構と同一の方法で該当列をハイライトする。
- **入力**: FR-003・FR-004の判定結果。
- **出力**: NG判定列について、Match行セルおよび全カメラ行セルの背景色を `#FFCCCC` にする。
- **受け入れ基準**: NG時に該当列全体（カメラ行＋Match行）が赤ハイライトされること。OK時はハイライトなし。

### FR-007: サマリー判定への組み込み

- **機能名**: All Settings Matchサマリーへの反映
- **概要**: 画面下部の "All Settings Match: OK/NG" サマリーの判定対象にPTP列・PTP Status列を含める。
- **入力**: 全列（既存8列＋PTP列＋PTP Status列）の判定結果。
- **出力**: 全列OKのときのみ "All Settings Match: OK"、PTP列またはPTP Status列がNGなら "All Settings Match: NG"。
- **受け入れ基準**: 既存8列がすべてOKでもPTP Status列がNGならサマリーが "NG" になること。

### FR-008: 取得失敗カメラのNG反映

- **機能名**: 取得失敗カメラのサマリーNG反映
- **概要**: Channel Managerで割り当て済みのカメラのうち、設定取得に失敗（デバイス未発見または device_open 失敗）したカメラが1台以上ある場合、サマリー判定を "NG" にし、失敗台数を表示する。既存実装は取得失敗カメラをテーブルから除外するため、「2台中1台が取得失敗、残り1台がPTP On/Slave」でサマリーOKになる偽陰性（false OK）があり、これを塞ぐ。
- **入力**: 割り当て済みチャンネル数と設定取得成功カメラ数。
- **出力**: 取得失敗台数 N ≥ 1 の場合、取得成功台数に関わらずサマリーを "All Settings Match: NG (N camera(s) unreachable)" とする。取得成功が1台以上ある場合、列ごとのMatch行判定・テーブル表示は取得成功カメラのみを対象とする（既存動作の維持）。取得成功が0台かつ取得失敗が1台以上（全滅）の場合、テーブルは空のまま、サマリーは上記NG文言とし、メッセージラベルに "No assigned cameras reachable." を表示する。割り当てチャンネル自体が0件の場合のみ既存動作のまま（テーブル空＋サマリー空＋"No cameras connected" メッセージ）。
- **受け入れ基準**:
  - 2台割り当て・1台切断で refresh → 全列がOKでもサマリーが "All Settings Match: NG (1 camera(s) unreachable)" になること。
  - 2台割り当て・2台切断で refresh → テーブル空、サマリーが "All Settings Match: NG (2 camera(s) unreachable)"、メッセージが "No assigned cameras reachable." であること。
  - 割り当て0件 → 従来通り "No cameras connected" メッセージのみであること。
  - 全カメラ取得成功時はサマリー文言が従来通り "All Settings Match: OK/NG" であること。

## 1.4 非機能要求

- **パフォーマンス**: refresh 1回あたりの追加処理は、カメラ1台につきプロパティ読み取り2回（`PtpEnable`, `PtpStatus`）のみ。refresh全体の所要時間への影響は体感不能なレベル（プロパティ読み取り1回は数ms以下）であること。
- **対応環境**: 既存Viewerと同一（Linux, Python 3.10, PySide6, imagingcontrol4）。新規要件なし。
- **信頼性**: プロパティ読み取り失敗時にアプリケーションがクラッシュしないこと。失敗は `N/A` 表示＋NG判定で扱う。
- **表示の即時性に関する制約の明示**: refresh はワンショット取得であり、PTP収束途中（有効化直後の数秒〜数十秒）に refresh すると中間ステータスがNG判定になる。これは仕様である（再度 refresh すれば収束後の状態が表示される）。連続ポーリングは行わない（連続監視はTab3の役割）。

## 1.5 制約条件

- 使用ライブラリは既存のまま（imagingcontrol4, PySide6）。新規ライブラリの追加はしない。
- **カメラ設定変更禁止ルール**（CLAUDE.md）: Viewerは読み取り専用。`PtpEnable` への書き込み（PTP有効化）は行わない。device_open → プロパティ読み取り → device_close のみ。
- プロパティ名は録画側 `recording_controller.py` `_get_ptp_status()` と同一の探索順とする: `PtpStatus` → `GevIEEE1588Status` の順に読み、最初に成功した値を使う。`PtpEnable` も同様に `PtpEnable` → `GevIEEE1588Enable` の順とする。本機能は録画開始条件（`_wait_all_slaves()` の全カメラSlave判定）の事前確認であり、録画側でSlave判定できる環境ではViewerも同じ結果を表示できなければならないため。
- ホストPC側のPTP状態（ptp4l/pmc）の確認はスコープ外。カメラ側プロパティのみを対象とする（既存の設計判断: アプリ内チェックはカメラ側のみ、ホスト側はスタンドアロンツール `ptp_sync_check.py` の役割）。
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
| FR-006 | Must |
| FR-007 | Must |
| FR-008 | Must |

MVP = FR-001〜FR-008 すべて（本案件は単一の小機能であり、全要求がMVP範囲）。

## スコープ外（Won't）

- PTPの有効化操作（読み取り専用。有効化はカメラ設定の永続化または外部手段に依存する）。
- ホストPC側のGrandmaster確認・offset/meanPathDelayの表示（`ptp_sync_check.py` の役割）。
- 連続ポーリングによるリアルタイム監視（Tab3の役割。Tab4はワンショットのrefreshのみ）。
- 中間ステータスの収束待ち（refresh時点のスナップショットをそのまま表示する）。
