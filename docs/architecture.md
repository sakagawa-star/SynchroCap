# Architecture Overview

> **位置づけ**: 中核アプリ（PTP同期録画）のアーキテクチャ概要。対象は現行 `src/synchroCap/`。
> Calibration（Tab5）等の増分機能は本図に含まれない場合がある（各 `docs/issues/{案件}/design.md` を参照）。

## システム構成図

```
┌─────────────────────────────────────────────────────────────────┐
│                         MainWindow                               │
│  ┌──────────────┐  ┌─────────────────┐  ┌──────────────────┐   │
│  │ChannelManager│  │ CameraSettings  │  │   MultiView      │   │
│  │   Widget     │  │    Widget       │  │    Widget        │   │
│  │   (Tab1)     │  │    (Tab2)       │  │    (Tab3)        │   │
│  └──────┬───────┘  └────────┬────────┘  └────────┬─────────┘   │
│         │                   │                    │              │
│         │                   │           ┌───────┴───────┐      │
│         │                   │           │ Recording     │      │
│         │                   │           │ Controller    │      │
│         │                   │           └───────┬───────┘      │
└─────────┼───────────────────┼───────────────────┼──────────────┘
          │                   │                   │
          ▼                   ▼                   ▼
    ┌───────────┐      ┌───────────┐       ┌───────────┐
    │ Channel   │      │  Device   │       │ ffmpeg    │
    │ Registry  │      │ Resolver  │       │ (hevc_nvenc)
    │ (JSON)    │      │           │       └───────────┘
    └───────────┘      └─────┬─────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │ imagingcontrol4 │
                    │     (IC4)       │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │ Industrial      │
                    │ Cameras (GigE)  │
                    │ with PTP        │
                    └─────────────────┘
```

## コアコンポーネント

### 1. MainWindow (`mainwindow.py`)

アプリケーションのメインウィンドウ。3つのタブを管理。

- **Tab1**: Channel Manager - カメラとチャンネルIDの紐付け
- **Tab2**: Camera Settings - 個別カメラの設定
- **Tab3**: Multi View - 複数カメラプレビューと録画

### 2. ChannelRegistry (`channel_registry.py`)

カメラとチャンネルIDの対応関係を永続化。

```
ChannelRegistry
├── ChannelEntry (channel_id, device_identity, notes)
│   └── DeviceIdentity (serial, model, unique_name)
└── JSON永続化 (channels.json)
```

**主な責務**:
- チャンネルID（01-99）とカメラシリアルの対応管理
- 重複登録の防止
- JSONファイルへの保存・読み込み

### 3. DeviceResolver (`device_resolver.py`)

ChannelEntryから実際のカメラデバイスを解決。

- シリアル番号またはunique_nameでデバイスを検索
- 接続状態の取得

### 4. MultiViewWidget (`ui_multi_view.py`)

4カメラ同時プレビューと録画制御のUI。

```
MultiViewWidget
├── 4つのカメラスロット
│   ├── DisplayWidget (プレビュー)
│   ├── Grabber (カメラ制御)
│   └── QueueSink (フレーム受信)
├── 録画設定UI
│   ├── Start after (開始遅延)
│   └── Duration (録画時間)
└── RecordingController (録画制御)
```

### 5. RecordingController (`recording_controller.py`)

PTP同期録画のライフサイクル管理。

```
RecordingController
├── RecordingState (状態管理)
│   └── IDLE → PREPARING → SCHEDULED → RECORDING → STOPPING → IDLE
├── RecordingSlot (カメラ毎のコンテキスト)
│   ├── Grabber
│   ├── QueueSink (録画用)
│   └── ffmpegプロセス
├── FrameMatcher (frame_matcher.py。同じ瞬間の画像を組にする。MP4 だけ。feat-028)
└── 録画スレッド (1カメラ = 1スレッド) と突き合わせスレッド (1本)
```

**録画フロー**:
1. PTP Slave状態の待機
2. ffmpeg起動
3. DEFER_ACQUISITION_STARTでストリーム準備
4. 撮影を始めて試し撮り。届かないカメラは撮影を始め直す（bug-015）
5. カメラと PC の時計の一致の確認（bug-018）
6. Action Scheduler設定
7. 突き合わせスレッドで全カメラのフレームを同じ瞬間の組にし、カメラごとの録画スレッドから ffmpeg へパイプ（feat-028。Raw は録画スレッドが直接取得）
8. 録画の結果の確認。問題があれば画面に出す（feat-027）

## データフロー

### プレビュー時

```
Camera → IC4 Grabber → QueueSink → DisplayWidget
```

### 録画時

```
MP4: Camera → IC4 Grabber → QueueSink → FrameMatcher Thread（全カメラで 1 本）→ Recording Thread → ffmpeg stdin → MP4
                                                                              (numpy_wrap → tobytes)
Raw: Camera → IC4 Grabber → QueueSink → Recording Thread → SRAW
```

## 同期メカニズム

### PTP (IEEE 1588)

- 全カメラがPTP Slaveとして動作
- 外部PTP Grandmasterと同期

### Action Scheduler

- カメラ内蔵のスケジューラ機能
- `ActionSchedulerTime`: 開始時刻（ナノ秒）
- `ActionSchedulerInterval`: フレーム間隔（マイクロ秒）
- Action0 → FrameStartトリガー

### 時計の確認と開始時刻

```
TIMESTAMP_LATCH → カメラの時刻を 1 台ずつ読み、PC との差が 1.0 ms 以内と確かめる（超えたら録画しない。bug-018）
ACTION_SCHEDULER_TIME = host_target_ns（全カメラで同じ値）
```

## 外部依存

| ライブラリ | 用途 |
|-----------|------|
| imagingcontrol4 | カメラ制御SDK |
| PySide6 | GUI (Qt6) |
| ffmpeg | 動画エンコード |
| hevc_nvenc | NVIDIA GPUエンコーダ |

## ファイル構成

```
src/synchroCap/
├── main.py                 # エントリーポイント
├── mainwindow.py           # メインウィンドウ
├── channel_registry.py     # チャンネル管理
├── device_resolver.py      # デバイス解決
├── ui_channel_manager.py   # Tab1: チャンネル管理UI
├── ui_camera_settings.py   # Tab2: カメラ設定UI
├── ui_multi_view.py        # Tab3: マルチビュー・録画UI
├── recording_controller.py # 録画制御ロジック
├── frame_matcher.py        # 同じ瞬間の画像の突き合わせ
├── ptp_sync_check.py       # PTP同期確認
├── chktimestat.py          # タイムスタンプ統計
└── resourceselector.py     # リソース管理
```
