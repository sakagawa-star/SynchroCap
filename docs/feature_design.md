# 機能設計書: PTP同期複数カメラ録画機能

対象: `src/synchroCap/`（中核アプリ：PTP同期複数カメラ録画）
基準文書: `requirements.md`
参照実装（由来プロトタイプ）: `dev/tutorials/10_csv_continuity/s10_rec4cams.py`
調査記録: `investigation.md`

> **位置づけ**: 本書は中核アプリ（PTP同期録画）の機能設計書。増分機能は `docs/issues/{案件}/design.md` を参照。

---

## 1. 機能概要

### 1.1 機能名
PTP同期複数カメラ同時録画（Multi-Camera PTP Synchronized Recording）

### 1.2 機能説明
Multi Viewタブにおいて、PTP同期された複数カメラ（最大4台）のFrameStartをAction Scheduler（Action0）で同時発火させ、各カメラの映像をMP4形式で録画する。

---

## 2. システム構成

### 2.1 コンポーネント図

```
┌─────────────────────────────────────────────────────────────┐
│                      MainWindow                             │
│  ┌───────────────────────────────────────────────────────┐  │
│  │                    QTabWidget                         │  │
│  │  ┌─────────────┬─────────────┬─────────────────────┐  │  │
│  │  │ Tab1        │ Tab2        │ Tab3                │  │  │
│  │  │ Channel     │ Camera      │ MultiViewWidget     │  │  │
│  │  │ Manager     │ Settings    │ (録画機能追加対象)  │  │  │
│  │  └─────────────┴─────────────┴─────────────────────┘  │  │
│  └───────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 関連ファイル

| ファイル | 役割 | 変更種別 |
|---------|------|---------|
| `ui_multi_view.py` | 録画UIと録画制御ロジック | 主要変更 |
| `mainwindow.py` | タブロック連携（既存機能を活用） | 軽微変更 |
| `recording_controller.py` | 録画制御クラス（新規） | 新規作成 |
| `frame_matcher.py` | 同じ瞬間の画像の突き合わせ（feat-028） | 新規作成 |

---

## 3. クラス設計

### 3.1 RecordingController クラス（新規）

録画のライフサイクル全体を管理する専用クラス。

```
RecordingController
├── 属性
│   ├── _slots: List[RecordingSlot]        # 録画対象スロット
│   ├── _state: RecordingState             # 状態（IDLE/PREPARING/RECORDING/STOPPING）
│   ├── _start_delay_s: float              # 開始遅延（秒）
│   ├── _duration_s: float                 # 録画時間（秒）
│   ├── _output_dir: Path                  # 出力ディレクトリ
│   ├── _threads: Dict[str, Thread]        # 録画スレッド
│   ├── _host_target_ns: int               # スケジュール開始時刻（ns）
│   ├── _start_monotonic: float            # スケジュール開始時刻（単調時計の秒。画面の秒数の表示用。feat-026）
│   ├── _problems: List[str]               # 直前の録画の問題。1 台 1 行（feat-027）
│   ├── _stop_elapsed_s: float | None      # 打ち切った時点の録画の秒数（feat-027）
│   ├── _total_frames: int                 # 予定枚数。MP4 だけ（feat-028）
│   └── _matched_count: int                # 突き合わせた瞬間の数（feat-028）
│
├── 公開メソッド
│   ├── prepare(slots, start_delay_s, duration_s) -> bool
│   ├── start() -> bool
│   ├── is_recording() -> bool
│   ├── get_elapsed_s() -> float           # 開始予定時刻からの秒数。開始前は負（feat-026）
│   ├── get_problems() -> List[str]        # 直前の録画の問題（feat-027）
│   ├── get_output_dir() -> Path | None    # 録画の保存先（feat-027）
│   └── get_state() -> RecordingState
│
└── 内部メソッド
    ├── _wait_all_slaves() -> bool
    ├── _read_camera_parameters() -> bool       # 画像の大きさなどをカメラから読む
    ├── _setup_recording() -> bool              # ffmpeg の起動と録画用ストリームの準備
    ├── _check_frame_delivery() -> bool         # 試し撮りと撮影の始め直し（bug-015）
    ├── _take_test_frames(slots) -> Optional[Dict[str, int]]  # カメラごとの枚数
    ├── _check_matching_conditions() -> bool    # fps と露光の確認。MP4 だけ（feat-028）
    ├── _calculate_and_schedule() -> bool       # 時計の確認と開始時刻の設定（bug-018）
    ├── _check_camera_clocks() -> bool
    ├── _measure_clock(slot) -> Optional[Tuple[float, float]]  # (ずれ, 誤差の最大) ms
    ├── _configure_trigger(slot) -> None
    ├── _schedule_action(slot, target_ns) -> bool
    ├── _discard_test_frame(slot, buf) -> bool  # 遅れて届いた試し撮りを捨てる（bug-015）
    ├── _match_frames() -> None                 # 突き合わせスレッド。MP4 だけ（feat-028）
    ├── _worker(slot) -> None                   # 例外を問題として記録し、必ずカメラを止める（feat-027）
    ├── _stop_camera(slot) -> None              # 撮影とストリームを止める（feat-027）
    ├── _add_problem(slot, problem) -> None     # 問題を記録する（feat-027）
    ├── _record_csv(slot, buf) -> None          # Raw の CSV の記録と、番号の抜けの計数（feat-027）
    ├── _append_csv(slot, row) -> None          # CSV に 1 行を加える（feat-028）
    ├── _check_frame_count(slot) -> None        # 欠けと不足の確認（feat-027）
    ├── _check_mp4(slot, deadline) -> None      # MP4 の枚数の確認（feat-027）
    ├── _count_mp4_frames(path, timeout_s) -> Optional[int]  # ffprobe で読む（feat-027）
    └── _cleanup()
```

### 3.2 RecordingSlot データクラス（新規）

各カメラスロットの録画コンテキスト。

```
@dataclass
RecordingSlot
├── serial: str
├── grabber: ic4.Grabber                    # 既存Grabber（スロットから取得）
├── recording_sink: ic4.QueueSink           # 録画専用sink（新規作成）
├── recording_listener: QueueSinkListener   # 録画専用リスナー（新規作成）
├── ffmpeg_proc: subprocess.Popen | None
├── output_path: Path
├── frame_count: int
├── width: int                              # カメラから動的取得
├── height: int                             # カメラから動的取得
├── fps: float                              # カメラから動的取得
├── frame_number_base: int                  # 試し撮りの最後のフレーム番号（bug-015）
├── problems: List[str]                     # 録画の問題（feat-027）
├── last_frame_number: int                  # 最後に受け取ったフレームの番号（feat-027）
├── missing_count: int                      # 番号の抜けの合計。Raw だけ（feat-027）
├── timestamp_delay_ns: int                 # 瞬間から撮影時刻までの遅れ（feat-028）
├── write_queue: SimpleQueue                # 突き合わせた画像（feat-028）
├── writer_done: Event                      # 書き込みが終わったか（feat-028）
└── filled_count: int                       # 埋めた枚数（feat-028）
```

**注**: 録画用sinkはプレビュー用sinkとは別に新規作成する（INV-002）。

### 3.3 RecordingState 列挙型（新規）

```
class RecordingState(Enum):
    IDLE = "idle"
    PREPARING = "preparing"      # PTP待機・試し撮り・時計の確認中
    SCHEDULED = "scheduled"      # スケジュール確定、開始待ち
    RECORDING = "recording"      # 録画中
    STOPPING = "stopping"        # 停止処理中
    ERROR = "error"              # エラー発生（画面への通知に使う。9.1 を参照）
```

---

## 4. シーケンス設計

### 4.1 録画開始シーケンス

```
User        MultiViewWidget    RecordingController    Camera(Grabber)    ffmpeg
 │                │                    │                    │              │
 │──[Start]──────>│                    │                    │              │
 │                │                    │                    │              │
 │                │──prepare()────────>│                    │              │
 │                │                    │──wait_all_slaves()─>│              │
 │                │                    │<──Slave確認────────│              │
 │                │                    │                    │              │
 │                │                    │──Popen(ffmpeg)────────────────────>│
 │                │                    │──stream_setup(DEFER)>│              │
 │                │                    │                    │              │
 │                │                    │──試し撮り（bug-015）│              │
 │                │                    │  configure_trigger (FrameStart=Action0)
 │                │                    │  1.0 秒後を予約 → acquisition_start()
 │                │                    │<──3 枚ずつ受け取る─│              │
 │                │                    │  予約を取り消し、残りを捨てる      │
 │                │                    │  （届かないカメラは撮影を始め直す）│
 │                │                    │                    │              │
 │                │                    │──TIMESTAMP_LATCH──>│              │
 │                │                    │<──camera_time_ns───│              │
 │                │                    │                    │              │
 │                │                    │──時計の一致を確認──│              │
 │                │                    │                    │              │
 │                │                    │──ACTION_SCHEDULER_TIME────────────>│
 │                │                    │──ACTION_SCHEDULER_COMMIT──────────>│
 │                │                    │                    │              │
 │                │<──prepare完了──────│                    │              │
 │                │                    │                    │              │
 │                │──start()──────────>│                    │              │
 │                │                    │                    │              │
 │                │                    │──Thread.start()────│              │
 │                │                    │                    │              │
 │                │                    │      [Action0発火時刻到達]          │
 │                │                    │                    │──FrameStart──>│
 │                │                    │                    │              │
```

### 4.2 録画中フレーム処理シーケンス

MP4（feat-028。詳細は `docs/issues/feat-028-frame-matching/design.md`）:

```
Camera 1〜8 → QueueSink 1〜8 → 突き合わせスレッド（1 本）
                                 │ 撮影時刻から露光時間と一定の遅れを引き、同じ瞬間の組にする
                                 │ 届かない画像は 1 秒待ち、なければ「なし」とする
                                 └→ write_queue 1〜8 → RecordingThread 1〜8 → ffmpeg 1〜8、CSV 1〜8
                                                        （「なし」なら直前の画像を書く）
```

Raw（図の ffmpeg は Raw ファイルに読み替える）:

```
Camera          QueueSink        RecordingThread        ffmpeg
  │                 │                   │                  │
  │──frame─────────>│                   │                  │
  │                 │                   │                  │
  │                 │<─pop_output_buffer│                  │
  │                 │──buffer──────────>│                  │
  │                 │                   │                  │
  │                 │                   │──tobytes()       │
  │                 │                   │──stdin.write()──>│
  │                 │                   │                  │
  │                 │                   │──buf.release()   │
  │                 │                   │                  │
```

### 4.3 録画停止シーケンス（Duration経過時）

MP4 では、予定枚数の組を渡し終えたところで突き合わせスレッドが終わりの印を入れ、それを受け取った録画スレッドが次の手順に入る（feat-028）。

```
RecordingThread    Grabber    ffmpeg    RecordingController
      │               │          │              │
      │ [duration経過]│          │              │
      │               │          │              │
      │──flush()─────────────────>│              │
      │──acquisition_stop()──────>│              │
      │──stream_stop()───────────>│              │
      │──Thread終了──────────────────────────────>│
      │               │          │              │
      │               │          │   [全スレッド終了後]
      │               │          │              │──stdin.close()─>│
      │               │          │              │──wait()─────────>│
      │               │          │              │
      │               │          │              │──acquisition_stop(保険)
      │               │          │              │──stream_stop(保険)
      │               │          │              │──device_close()
      │               │          │              │──録画の結果の確認（feat-027）
```

録画の結果の確認では、フレームの欠けと不足、MP4 の枚数（ffprobe）を、8 台合計で 5 秒までの時間で調べる。問題は画面がダイアログで出す。詳細は `docs/issues/feat-027-recording-result-check/design.md`。

---

## 5. データフロー設計

### 5.1 時刻計算フロー

```
┌──────────────────────────────────────────────────────────────────┐
│ 入力                                                             │
│   start_delay_s: float (GUI入力、相対秒)                         │
│   duration_s: float (GUI入力)                                    │
└──────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌──────────────────────────────────────────────────────────────────┐
│ Step 1: カメラの時計を読む（1 台ずつ 5 回。bug-018）             │
│   before_ns = time.time_ns()                                     │
│   [TIMESTAMP_LATCH 実行]                                         │
│   after_ns = time.time_ns()                                      │
│   camera_ns = TIMESTAMP_LATCH_VALUE                              │
│   往復（after_ns - before_ns）が最も短い回を使う                 │
│   （負の回は PC の時計が戻ったので使わない）                     │
└──────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌──────────────────────────────────────────────────────────────────┐
│ Step 2: PC と合っているか確かめる（各カメラ）                    │
│   ずれ = camera_ns - (before_ns + after_ns) // 2                 │
│   誤差 = (after_ns - before_ns) / 2                              │
│   |ずれ| + 誤差 > 1.0 ms、または読めないカメラがあれば           │
│   録画を始めない                                                 │
└──────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌──────────────────────────────────────────────────────────────────┐
│ Step 3: スケジュール時刻計算（ずれは足さない）                   │
│   host_target_ns = time.time_ns() + start_delay_s * 1e9          │
└──────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌──────────────────────────────────────────────────────────────────┐
│ Step 4: Action Scheduler設定（各カメラに同じ値）                 │
│   ACTION_SCHEDULER_TIME = host_target_ns                         │
│   ACTION_SCHEDULER_COMMIT = True                                 │
└──────────────────────────────────────────────────────────────────┘
```

### 5.2 ファイル出力構造

```
captures/
└── YYYYMMDD-HHmmss/           # スケジュール確定時刻
    ├── cam05520125.mp4
    ├── cam05520126.mp4
    ├── cam05520128.mp4
    └── cam05520129.mp4
```

各カメラの CSV（`cam{serial}.csv`）も同じ場所に置く。列は、MP4 では `frame_number,device_timestamp_ns,filled`（`frame_number` は何番目の瞬間か。feat-028）、Raw では `frame_number,device_timestamp_ns`。

---

## 6. GUI設計

### 6.1 Recording GroupBox（既存UIを活用・拡張）

現在の `ui_multi_view.py` に存在する Recording GroupBox を拡張。

```
┌─ Recording ─────────────────────────────────┐
│                                             │
│  Start after  [    8    ] sec               │
│  Duration     [   30    ] sec               │
│                                             │
│  Status: [                              ]   │  ← 新規追加
│                                             │
│  [ Start ]  [ Stop ]                        │
│                                             │
└─────────────────────────────────────────────┘
```

### 6.2 UI状態遷移

| 状態 | Start after | Duration | Start | Stop | Status表示 |
|------|-------------|----------|-------|------|-----------|
| IDLE | 編集可 | 編集可 | 有効 | 無効 | "Ready" |
| PREPARING | 無効 | 無効 | 無効 | 無効 | "Preparing N cameras..."、"Waiting for PTP... (Slave: n/N)" |
| SCHEDULED | 無効 | 無効 | 無効 | 無効 | "Scheduled to start in N.Ns"（直後に RECORDING になるため見えない） |
| RECORDING（開始予定時刻の前） | 無効 | 無効 | 無効 | 無効 | "Starts in N sec" |
| RECORDING（開始予定時刻の後） | 無効 | 無効 | 無効 | 無効 | "Recording N / D sec"（D は Duration） |
| STOPPING | 無効 | 無効 | 無効 | 無効 | "Finalizing..." |
| IDLE（録画の問題のダイアログが出ている間。feat-027） | 無効 | 無効 | 無効 | 無効 | "Recording finished with problems" |

秒数の表示は feat-026（`docs/issues/feat-026-recording-time-display/design.md`）。ウィンドウを閉じて録画を打ち切るときは、RECORDING の間に "Stopping..." に変わる（feat-025）。

---

## 7. カメラ設定

### 7.1 Trigger設定（各カメラ共通）

| プロパティ | 値 | 設定先 |
|-----------|-----|-------|
| TriggerSelector | FrameStart | driver_property_map |
| TriggerSource | Action0 | driver_property_map |
| TriggerMode | On | driver_property_map |

### 7.2 Action Scheduler設定（1 台ずつ設定する）

| プロパティ | 値 | 備考 |
|-----------|-----|------|
| ACTION_SCHEDULER_CANCEL | True | 既存スケジュールキャンセル |
| ACTION_SCHEDULER_TIME | host_target_ns | PC の時刻（単位: ns）。全カメラで同じ値（bug-018）。試し撮りのときだけ、カメラごとに「その時の PC の時刻 + 1.0 秒」（bug-015） |
| ACTION_SCHEDULER_INTERVAL | round(1_000_000 / fps) | **必須**: 連続フレーム取得間隔（単位: μs） |
| ACTION_SCHEDULER_COMMIT | True | スケジュール確定 |

**ACTION_SCHEDULER_INTERVAL について（INV-005）**:
- **役割**: Action0の発火間隔を指定。これがないと最初の1フレームのみ取得される。
- **計算式**: `interval_us = round(1_000_000 / fps)` (例: 30fps → 33333μs)
- **動作**: ACTION_SCHEDULER_TIME で最初のAction0が発火し、以後 INTERVAL ごとに繰り返し発火

---

## 8. ffmpeg設定

### 8.1 コマンドライン構成

```bash
ffmpeg \
  -hide_banner -nostats -loglevel error \
  -f rawvideo \
  -pix_fmt bayer_grbg8 \
  -s {WIDTH}x{HEIGHT} \
  -framerate {FRAME_RATE} \
  -i - \
  -vf format=yuv420p \
  -c:v hevc_nvenc \
  -b:v 2200k -maxrate 2200k -bufsize 4400k \
  -preset p4 \
  {output_path}
```

### 8.2 固定パラメータ

| パラメータ | 値 | 備考 |
|-----------|-----|------|
| 入力形式 | rawvideo | stdin入力 |
| ピクセルフォーマット | bayer_grbg8 | BayerGR8対応 |
| エンコーダ | hevc_nvenc | NVIDIA GPU必須 |
| ビットレート | 2200kbps | CBR相当 |
| プリセット | p4 | 品質/速度バランス |

---

## 9. エラーハンドリング方針

本フェーズでは高度なエラーハンドリングは対象外。以下の基本方針のみ適用。

### 9.1 録画開始前のエラー（全体中止）

| 状況 | 対応 |
|------|------|
| PTP Slave待機タイムアウト（30秒） | **全体中止**、エラーメッセージ表示、IDLE状態に戻る |
| ffmpeg起動失敗 | **全体中止**、エラーメッセージ表示、IDLE状態に戻る |
| CSV ファイルを作れない（feat-027） | **全体中止**、エラーメッセージ表示、IDLE状態に戻る |
| 試し撮りで 3 回とも 3 枚届かないカメラがある、または試し撮りの開始・停止に失敗した（bug-015） | **全体中止**、エラーメッセージ表示、IDLE状態に戻る |
| カメラと PC の時計の差が 1.0 ミリ秒以内と確かめられない、または時計を読めない（bug-018） | **全体中止**、エラーメッセージ表示、IDLE状態に戻る |
| MP4 で、トリガーの fps がカメラの間で違う・200 fps を超える、露光が自動、露光時間を読めない（feat-028） | **全体中止**、エラーメッセージ表示、IDLE状態に戻る |

上の表にない録画開始前の失敗（出力フォルダの作成、カメラのパラメータ取得、スケジュール設定など）も同じ扱いとする。失敗を `ERROR` で画面に通知し、後始末が終わったら、通知せずに IDLE へ戻す。次の Start で録画を始められること（bug-017）。

**理由（INV-006, INV-007）**: 同期録画の目的上、一部カメラのみの録画は意味をなさないため。

**エラーメッセージ例**:
- PTP失敗: `"PTP synchronization failed. Please check camera connections."`
- ffmpeg失敗: `"Failed to start ffmpeg encoder."`

### 9.2 録画中のエラー（継続または早期停止）

| 状況 | 対応 |
|------|------|
| ffmpeg異常終了（録画中） | 該当カメラのみ早期停止 |
| フレーム書き込み失敗 | 該当カメラのみ早期停止 |
| CSV への記録の失敗（feat-027） | 該当カメラの CSV への記録だけをやめ、映像は継続 |
| 画像が届かない（MP4。feat-028） | 1 秒待ち、直前の画像で埋めて継続。ほかのカメラは影響を受けない |
| デバイスロスト | 該当スロットのみ停止（既存動作）。MP4 は予定枚数まで埋める（feat-028） |

上の問題とフレームの不足は、録画の後に、カメラの番号と理由をダイアログで知らせる（feat-027）。

---

## 10. スレッドモデル

### 10.1 スレッド構成

```
┌─────────────────────────────────────────────────────────────┐
│ Main Thread (Qt Event Loop)                                 │
│   ├── UI更新                                                │
│   ├── タイマー処理                                          │
│   └── RecordingController.prepare() / start() 呼び出し      │
└─────────────────────────────────────────────────────────────┘
         │
         │ Thread.start()
         ▼
┌─────────────────────────────────────────────────────────────┐
│ Recording Threads (1カメラ = 1スレッド)                      │
│   ├── CaptureThread-05520125                                │
│   ├── CaptureThread-05520126                                │
│   ├── CaptureThread-05520128                                │
│   └── CaptureThread-05520129                                │
│                                                             │
│   各スレッドの責務:                                          │
│     1. MP4: 突き合わせた画像の受け取り（feat-028）          │
│        Raw: QueueSink.pop_output_buffer() ループ            │
│        （試し撮りの残りは、撮影時刻で見分けて捨てる）       │
│     2. ffmpeg stdin書き込み                                 │
│     3. Duration経過で停止処理                               │
│   （撮影の開始は prepare() の中。bug-015）                  │
│                                                             │
│ FrameMatcher スレッド（MP4 だけ。1 本。feat-028）           │
│   全カメラの QueueSink から画像を取り、同じ瞬間の組にする   │
└─────────────────────────────────────────────────────────────┘
```

### 10.2 同期ポイント

| ポイント | 同期方法 |
|---------|---------|
| 全カメラPTP Slave確認 | ポーリング + タイムアウト |
| 試し撮り（bug-015） | 順次に予約と撮影の開始をし、全カメラの 3 枚を待つ（メインスレッド） |
| Action Scheduler設定 | 順次実行（メインスレッド） |
| 録画スレッド開始 | 順次Thread.start() |
| 録画スレッド終了待機 | Thread.join() |

---

## 11. 既存コードとの統合

### 11.1 MultiViewWidget 変更点

| 項目 | 現状 | 変更後 |
|------|------|--------|
| `_recording` フラグ | シミュレーション用 | 実録画状態管理 |
| `rec_start_button` | 未接続 | `_on_start_recording` 接続 |
| `rec_stop_button` | 未接続 | 無効化（本フェーズ対象外） |
| Recording GroupBox | GUI only表示 | 実機能として動作 |
| `_rec_time_timer` | なし | 録画中だけ 100 ミリ秒ごとに Status 欄の秒数を更新する（feat-026） |

**前提条件（INV-008）: 録画中はチャンネル変更不可**

本フェーズでは、録画中にユーザーがコンボボックスでチャンネル変更しないことを前提とする。
- 既存のタブロック機能により、他タブへの遷移は防止される
- コンボボックスの無効化は次回改修で実装予定
- 録画中の `_slot_start()` / `_slot_stop()` 呼び出しは想定しない

### 11.2 Grabber/Sink/Display 併用と録画中プレビュー

**本フェーズの方針（INV-001）: 録画中はプレビュー停止**

技術的にはDisplay + QueueSinkの併用は可能だが、`stream_setup()` 再呼び出し時に
`stream_stop()` が必要でプレビューが途切れる。シンプルさを優先し、本フェーズでは
録画中のプレビューは停止する。

```python
# 録画開始時のシーケンス
if grabber.is_streaming:
    grabber.stream_stop()  # プレビュー停止

# 録画用sinkを新規作成（INV-002: 既存sinkは再利用しない）
recording_listener = _RecordingQueueSinkListener()
recording_sink = ic4.QueueSink(recording_listener,
                               accepted_pixel_formats=[ic4.PixelFormat.BayerGR8])

# DEFER_ACQUISITION_STARTで録画用にsetup
grabber.stream_setup(
    recording_sink,
    setup_option=ic4.StreamSetupOption.DEFER_ACQUISITION_START,
)
recording_sink.alloc_and_queue_buffers(500)

# 試し撮りの予約の後、prepare() の中で acquisition_start()（bug-015）
```

**次回改修で検討**: 録画中もプレビュー継続（Display併用）

### 11.3 タブロック連携

既存の `set_tabs_locked()` / `tabs_lock_changed` シグナルを活用。

```python
# 録画開始時
self.tabs_lock_changed.emit(True)

# 録画終了時
self.tabs_lock_changed.emit(False)
```

### 11.4 アプリの終了手順（bug-016）

録画中は、先に次の手順で録画を終える（feat-025。詳細は `docs/issues/feat-025-abort-recording-on-close/design.md`）。

- 確認ダイアログで承諾されたら、閉じる操作をいったん取り消し、`RecordingController.request_stop()` で打ち切りを要求する
- 録画ワーカーはフレーム取得ループを抜け、4.3 と同じ停止シーケンスを通る
- 録画が終わった通知を受けたら、プレビューを再開せずに、もう一度ウィンドウを閉じる

録画中でなければ、次の手順で終わる。

1. `MainWindow.closeEvent` で、すべてのタブと Device メニューのカメラの映像を止める
2. `main.py` の `main()` で、先に画面の部品をまとめて片付け（`shiboken6.delete(w)`）、その後に IC4 の部品を解放する（`del w` と `gc.collect()`）。画面の部品の片付けを gc に任せると、表示部品の属性が先に消えてエラーになることがある（feat-025 イテレーション2）
3. IC4 のライブラリを閉じる（`Library.exit()`）。`QApplication` はこの時点で残っていてよい

カメラの映像を出す部品を新しく追加するときは、1 で止める対象に加える。表示部品（`DisplayWidget`）は、レイアウトに入れるか `setParent` で、必ず `MainWindow` の子にする。

---

## 12. 定数・設定値

### 12.1 カメラ設定

**方針（INV-004）: カメラ現在値を動的取得**

録画開始時に各カメラの `device_property_map` から以下を取得する。

| パラメータ | 取得方法 | 備考 |
|-----------|---------|------|
| WIDTH | `grabber.device_property_map.get_value_int(ic4.PropId.WIDTH)` | 動的取得 |
| HEIGHT | `grabber.device_property_map.get_value_int(ic4.PropId.HEIGHT)` | 動的取得 |
| FRAME_RATE | `grabber.device_property_map.get_value_float(ic4.PropId.ACQUISITION_FRAME_RATE)` | 動的取得 |
| PIXEL_FORMAT | 固定: `BayerGR8` | 要求仕様より固定 |

**注**: 取得した値は `RecordingSlot` に保持し、ffmpegコマンド構築時に使用する。

### 12.2 PTP設定

| 定数名 | 値 | 備考 |
|--------|-----|------|
| PTP_SLAVE_TIMEOUT_S | 30.0 | Slave待機タイムアウト |
| PTP_POLL_INTERVAL_S | 1.0 | ポーリング間隔 |
| CLOCK_LIMIT_MS | 1.0 | カメラと PC の時計の差の上限（ミリ秒）。これ以内と確かめられなければ録画を始めない（bug-018） |
| CLOCK_REPEAT | 5 | 1 台あたりの、時計を測る回数 |

### 12.3 バッファ設定

| 定数名 | 値 | 備考 |
|--------|-----|------|
| QUEUE_BUFFER_COUNT | 500 | QueueSinkバッファ数 |
| MATCH_WAIT_S | 1.0 | 届かない画像を待つ秒数（feat-028） |
| MATCH_MAX_FPS | 200.0 | MP4 の録画を始められるトリガーの fps の上限（feat-028） |
| MATCH_POP_LIMIT | 10 | 1 回の巡回で 1 台から取り出す枚数の上限（feat-028） |
| TIMESTAMP_DELAY_NS | 2,170,000 | 露光時間を除いた、瞬間から撮影時刻までの遅れ（ns。feat-028 の測定） |

### 12.4 試し撮りの設定（bug-015）

| 定数名 | 値 | 備考 |
|--------|-----|------|
| TEST_FRAMES | 3 | 1 台あたりの枚数 |
| TEST_ATTEMPTS | 3 | 1 台あたりの、撮影を始める回数の上限 |
| TEST_LEAD_S | 1.0 | 予約する時刻までの秒数。命令の返事の遅れ（約 0.75 秒）より長くする |
| TEST_MARGIN_S | 0.5 | 最後の 1 枚が届くのを待つ余裕（秒） |
| TEST_QUIET_S | 0.3 | 取り消しの後、この秒数届かなければ止まったと見なす |
| TEST_STOP_TIMEOUT_S | 5.0 | 試し撮りが止まるのを待つ上限（秒） |
| TEST_GUARD_NS | 500,000,000 | 開始時刻よりこれ以上前に撮ったフレームは、試し撮りの残りとして録画スレッドが捨てる（ns） |

---

## 13. 出力ディレクトリ

| パス | 説明 |
|------|------|
| `captures/` | 録画ファイルルート |
| `captures/YYYYMMDD-HHmmss/` | セッションディレクトリ |
| `captures/YYYYMMDD-HHmmss/cam{serial}.mp4` | 各カメラのMP4ファイル |

---

## 14. 実装順序（推奨）

1. **Phase 1**: `RecordingSlot`, `RecordingState` データ構造作成
2. **Phase 2**: `RecordingController` 基本構造作成
3. **Phase 3**: PTP Slave待機機能実装
4. **Phase 4**: 時計の確認・スケジュール設定実装
5. **Phase 5**: ffmpeg起動・録画スレッド実装
6. **Phase 6**: Duration自動停止・クリーンアップ実装
7. **Phase 7**: `MultiViewWidget` UI統合
8. **Phase 8**: 結合テスト

---

## 付録A: 参照実装との対応表

| 参照実装（s10_rec4cams.py） | 本設計 |
|----------------------------|--------|
| `_wait_for_cameras_slave()` | `RecordingController._wait_all_slaves()` |
| `_check_offsets_and_schedule()` | `RecordingController._calculate_and_schedule()` + `_check_camera_clocks()`（ずれは足さない。bug-018） |
| `configure_camera_for_bayer_gr8()` | `RecordingController._configure_action_scheduler()` |
| `allocate_queue_sink()` | `RecordingSlot` 初期化時 |
| `record_raw_frames()` | `RecordingController._worker()` |
| `_worker()` | `RecordingController._worker()` |
| `build_ffmpeg_command()` | `RecordingController._build_ffmpeg_command()` |

---

## 付録B: 用語集

| 用語 | 説明 |
|------|------|
| PTP | Precision Time Protocol (IEEE 1588) |
| Action Scheduler | カメラ内蔵の時刻ベーストリガー機構 |
| Action0 | Action Schedulerのアクション識別子 |
| FrameStart | フレーム取得開始トリガー |
| TIMESTAMP_LATCH | カメラ内部時刻をラッチするコマンド |
| DEFER_ACQUISITION_START | stream_setup時にacquisition開始を遅延するオプション |
| QueueSink | フレームバッファキュー |
| hevc_nvenc | NVIDIA GPUのHEVCエンコーダ |
