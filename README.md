# SynchroCap

PTP (Precision Time Protocol, IEEE 1588) を使用して複数の産業用カメラを同期させ、フレーム単位で同期した動画録画を行うGUIアプリケーションです。

## 主な機能

- PTP同期による複数カメラ（最大8台）の同時録画
- Action Scheduler (Action0) によるフレーム同期トリガー
- ffmpeg (hevc_nvenc) によるリアルタイムMP4エンコード
- SRAW形式によるRaw録画
- マルチビューでの複数カメラプレビュー
- フレームタイムスタンプのCSV記録
- カメラキャリブレーション（ChArUcoボード自動検出、レンズモデル選択 Normal 5係数 / Wide-Angle 8係数、Pose2Simエクスポート）
- 録画中のライブビュー継続（Multi View）

## 技術スタック

| 項目 | 技術 |
|------|------|
| 言語 | Python 3.10 |
| GUI | PySide6 (Qt6) |
| カメラSDK | imagingcontrol4 (IC4) — The Imaging Source社製産業用カメラ用 |
| 動画エンコード | ffmpeg with hevc_nvenc (NVIDIA GPU) |
| 同期方式 | PTP (IEEE 1588) + Action Scheduler |

## システム要件

- **OS**: Ubuntu Linux
- **GPU**: NVIDIA（hevc_nvenc対応）
- **カメラ**: The Imaging Source社製 PTP対応 GigEカメラ
- **NIC**: ハードウェアタイムスタンプ対応（`ethtool -T <iface>` で確認）
- **PTP**: linuxptp (`ptp4l`, `phc2sys`, `pmc`)

## セットアップ手順

### 1. PTP環境の構築

linuxptpをインストールし、PCをPTP Grandmasterとして設定します。

```bash
sudo apt-get update
sudo apt-get install -y linuxptp ethtool
```

NICのハードウェアタイムスタンプ対応を確認:

```bash
ethtool -T enp3s0
```

ptp4lをGrandmasterモードで起動:

```bash
sudo ptp4l -i enp3s0 -f /dev/stdin -m <<'EOF'
[global]
time_stamping          hardware
network_transport      UDPv4
delay_mechanism        E2E
twoStepFlag            1
domainNumber           0
gmCapable              1
priority1              1
priority2              1
clientOnly             0
clockClass             6
serverOnly             1
fault_reset_interval   4
tx_timestamp_timeout   200
[enp3s0]
logAnnounceInterval    1
logSyncInterval        0
logMinDelayReqInterval 0
EOF
```

> 設定ファイルは「キー 値」を空白で区切る書式です（`key=value` の書式は ptp4l が解析できず起動に失敗します）。`-s` は「Slave 専用モード」の指定なので付けません。`-2` は L2 通信を強制して `network_transport UDPv4` を上書きするので付けません。UNIX ソケットは既定で `/var/run/ptp4l` に作られます。設定値は開発機で動作を確認している構成です（`priority1 1` と `serverOnly 1` で PC を GM に保つ。`tx_timestamp_timeout 200` は送信タイムスタンプの取得が遅い NIC への対策）。

NIC の PHC（PTP Hardware Clock）をシステムクロックに同期（システムクロック → PHC）。先に phc2sys の設定ファイル `/etc/phc2sys-gm.conf` を作ります:

```bash
sudo tee /etc/phc2sys-gm.conf >/dev/null <<'EOF'
[global]
max_frequency 1000000
EOF
sudo phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```

> `max_frequency 1000000` は、phc2sys が PHC に書く周波数の補正を ±1000000 ppb（±1000 ppm）までに制限します。既定の上限（900000000 ppb）のままだと、GM の NIC のリンクが切れて戻った後に、phc2sys が同期状態（s2）に戻らず止まったままになることがあります（開発機の Aquantia AQC107 の NIC で発生。[bug-011](docs/issues/bug-011-phc2sys-stuck-after-link-down/)）。定常時の補正は数万 ppb で、この上限には届きません。この設定は PC が Grandmaster の構成（本手順）でだけ動作を確認しています。

> この向きは、本手順のとおり PC が PTP Grandmaster になり、PC のシステムクロックが NTP で時刻同期していることを前提とします（Ubuntu 標準の `systemd-timesyncd` で可。`timedatectl` で `NTP service: active`、`System clock synchronized: yes` を確認）。時刻は NTP → システムクロック → PHC → カメラの順に伝わり、カメラの時刻も正しい時刻に揃います。逆向き（`-s enp3s0 -c CLOCK_REALTIME`）にすると、システムクロックを NTP と phc2sys が同時に制御して競合するため使いません。
>
> NTP は、ずれが大きいときにシステムクロックを一気に飛ばして合わせることがあり、その変化はカメラの時刻にも伝わります。録画は、PC 起動直後を避け、NTP 同期が安定してから行ってください。
>
> NTP の同期に chrony を使う場合は、時計を直す速さに上限を付けてください。既定では、NTP とのずれ（0.3〜0.9 ミリ秒）を数秒〜30 秒で直すことがあり、その間、撮影の間隔が最大 0.5 ミリ秒ほどずれます（[bug-013](docs/issues/bug-013-clock-slew-frame-interval/)）。`/etc/chrony/conf.d/` の `.conf` ファイルに `maxslewrate 5`（1 秒に 5 マイクロ秒まで）を書き、`/etc/chrony/chrony.conf` の `makestep 1 3` を `makestep 0.001 3` に変えて、`sudo systemctl restart chrony` を実行します。`makestep` は、chrony の起動から 3 回目の更新までに限り、1 ミリ秒を超えるずれを一度に直す設定です。変えないと、起動のときの大きなずれを直すのに長い時間がかかります。

> 本番運用では systemd サービスとして登録することを推奨します。詳細は [dev/tutorials/08_multi_cam_parallel/Readme.md](dev/tutorials/08_multi_cam_parallel/Readme.md) の「systemd」セクションを参照してください。

### 2. IC4 SDKのインストール

IC4 の Python パッケージ（`imagingcontrol4`, `imagingcontrol4pyside6`）は手順4の `setup_env.sh` で micromamba 環境内に導入されるため、ここでの個別インストールは不要です。GigE カメラ用のシステム側セットアップ（udev ルール等）が必要な場合は The Imaging Source のドキュメントに従ってください。

### 3. ffmpegのインストール

NVIDIA GPU対応のffmpegが必要です。hevc_nvencが利用可能であることを確認してください。

```bash
ffmpeg -encoders | grep nvenc
# h264_nvenc, hevc_nvenc, av1_nvenc が表示されればOK
```

> NVIDIA GPU対応ffmpegのビルド手順は [dev/tutorials/08_multi_cam_parallel/Readme.md](dev/tutorials/08_multi_cam_parallel/Readme.md) の「Build FFmpeg with NVIDIA GPU」セクションを参照してください。

### 4. Python環境の構築（micromamba）

micromamba で専用環境（環境名 `SynchroCap`、Python 3.10）を作成し、依存パッケージ（IC4 SDK、opencv、numpy 等）を一括インストールします:

```bash
bash setup_env.sh
```

### 5. アプリケーションの起動

```bash
cd src/synchroCap
micromamba run -n SynchroCap python main.py
```

## アプリケーション構成

アプリケーションは5つのタブで構成されています。

| タブ | 名称 | 説明 |
|------|------|------|
| Tab1 | Channel Manager | カメラとチャンネルID (01-99) の紐付け管理 |
| Tab2 | Camera Settings | 個別カメラのプロパティ設定（Resolution, PixelFormat, FPS, Trigger, WB, Exposure, Gain） |
| Tab3 | Multi View | マルチカメラプレビュー・PTP同期録画 |
| Tab4 | Camera Settings Viewer | 全カメラの設定値一覧表示・一致チェック（設定値、Exposure 実値、PTP 有効/Slave 状態） |
| Tab5 | Calibration | カメラキャリブレーション（ライブビュー + ボード検出 + 自動キャプチャ + レンズモデル選択 + 計算 + エクスポート） |

## 録画の仕組み

1. 全カメラがPTP Slaveになるまで待機
2. TIMESTAMP_LATCHでホスト-カメラ間の時刻差分を算出
3. Action Scheduler (Action0) に開始時刻を設定し、FrameStartを同時発火
4. 各カメラごとに独立したスレッドでフレームを取得・書き込み
5. Duration経過で自動停止

録画中も Multi View のライブビューは継続表示されます（録画開始・停止時に一時的に途切れます）。

録画中にウィンドウを閉じると確認が表示されます。Yes を選ぶと、その時点までの映像を保存してからアプリが終了します。No を選ぶと録画を続けます。

### 出力形式

| 形式 | 説明 |
|------|------|
| MP4 | hevc_nvencによるリアルタイムエンコード |
| Raw | SRAWフォーマット（FileHeader + FrameHeader + Payload） |

出力先: `captures/YYYYMMDD-HHmmss/` 配下にカメラごとのファイルを生成

MP4 では、全カメラの N 枚目に同じ瞬間の画像が入り、枚数は Duration × fps ちょうどになります。届かなかった画像は直前の画像で埋め、CSV（`cam{serial}.csv`）の `filled` の列を 1 にします。録画の後の画面でも知らせます。

MP4 の録画を始めるには、次の条件が要ります。

- 全カメラのトリガーの fps が同じで、200 fps 以下
- 全カメラの自動露光がオフ

露光時間が長すぎると、カメラは 1 枚おきにしか撮れません。30 fps では 11 ミリ秒以下にしてください（DFK 33GR0234 で測定。12 ミリ秒では撮れませんでした）。

## カメラキャリブレーション

Tab5 (Calibration) では、カメラの内部パラメータ（焦点距離、主点、歪み係数）を算出できます。

### ワークフロー

1. **ライブビュー + ボード検出**: カメラを選択するとライブビューが開始し、ChArUcoボードをリアルタイム検出
2. **自動キャプチャ**: ボードを2秒間安定して検出すると自動的にキャプチャ（3秒クールダウン）
3. **カバレッジヒートマップ**: 検出済みコーナーの分布をヒートマップでオーバーレイ表示（次にボードをどこに置くべきかを可視化）
4. **キャリブレーション計算**: 4枚以上キャプチャ後、カメラ行列・歪み係数・RMS再投影誤差を算出。歪み係数はレンズモデル選択に従う（Normal: 標準5係数 k1,k2,p1,p2,k3 / Wide-Angle: Rational 8係数 k1,k2,p1,p2,k3,k4,k5,k6）
5. **エクスポート**: Pose2Sim互換TOML + 汎用JSON形式で出力

### ボード設定

| 項目 | デフォルト値 |
|------|-------------|
| ボードタイプ | ChArUco |
| 列×行 | 5×7 |
| 正方形サイズ | 30.0 mm |
| マーカーサイズ | 22.0 mm |
| ArUco辞書 | DICT_6X6_250 |
| レンズモデル | Normal（Wide-Angle と選択制） |

ボード設定はアプリ終了後も永続化されます（`~/.local/share/synchroCap/board_settings.json`）。

### エクスポート形式

| ファイル | 内容 |
|----------|------|
| `cam{serial}_intrinsics.toml` | Pose2Sim互換（カメラ行列、歪み係数。係数の個数はレンズモデル選択に追従: Normal 5 / Wide-Angle 8） |
| `cam{serial}_intrinsics.json` | OpenCV完全互換（カメラ行列、歪み係数。係数の個数は同上） |

保存先: `captures/{timestamp}/intrinsics/cam{serial}/`

## CLIツール

| ツール | 説明 |
|--------|------|
| `tools/offline_calibration.py` | 保存済みChArUco画像からオフラインキャリブレーションを実行（`--lens`、`--use-spec-guess` / `--focal-mm` / `--pixel-pitch-mm`、`--fix-aspect-ratio` 対応） |
| `tools/raw_tool.py` | Rawファイルの検証・表示・MP4エンコード（Constant QP。`--qp` 0〜51、デフォルト20） |
| `tools/calibrate_intrinsics.py` | チェスボードからのキャリブレーション（レガシー） |

## ディレクトリ構成

```
SynchroCap/
├── src/
│   └── synchroCap/                  # メインアプリケーション
│       ├── main.py                  # エントリーポイント
│       ├── mainwindow.py            # メインウィンドウ・タブ管理
│       ├── ui_channel_manager.py    # Tab1: チャンネル管理
│       ├── ui_camera_settings.py    # Tab2: 個別カメラ設定
│       ├── ui_multi_view.py         # Tab3: マルチビューUI・録画統合
│       ├── ui_camera_settings_viewer.py  # Tab4: カメラ設定ビューア
│       ├── ui_calibration.py        # Tab5: キャリブレーション
│       ├── recording_controller.py  # 録画制御ロジック
│       ├── frame_matcher.py         # 同じ瞬間の画像の突き合わせ
│       ├── board_detector.py        # ChArUcoボード検出
│       ├── calibration_engine.py    # キャリブレーション計算エンジン
│       ├── calibration_exporter.py  # TOML/JSONエクスポート
│       ├── coverage_heatmap.py      # カバレッジヒートマップ生成
│       ├── stability_trigger.py     # 安定検出トリガー
│       ├── board_settings_store.py  # Board Settings永続化
│       ├── channel_registry.py      # チャンネル登録管理
│       ├── device_resolver.py       # シリアル→DeviceInfo解決
│       ├── resourceselector.py      # IC4 リソースセレクタ
│       ├── chktimestat.py           # タイムスタンプ統計
│       └── ptp_sync_check.py        # PTP同期チェック
├── dev/
│   └── tutorials/                   # チュートリアル・サンプルコード
├── docs/                            # ドキュメント
│   ├── BACKLOG.md                   # 案件一覧
│   ├── CHANGELOG.md                 # リリース履歴
│   ├── architecture.md              # アーキテクチャ概要
│   ├── REQUIREMENTS_STANDARD.md     # 要求仕様書 記述基準
│   ├── DESIGN_STANDARD.md           # 機能設計書 記述基準
│   ├── BUGFIX_STANDARD.md           # 不具合修正 記述基準
│   ├── REVIEW_CRITERIA.md           # レビュー基準
│   ├── TECH_STACK.md                # 技術スタック定義書
│   └── issues/                      # 個別案件フォルダ
├── tools/                           # CLIツール
├── tests/                           # テストコード
└── output/                          # 録画出力先
```

## ドキュメント

- [docs/architecture.md](docs/architecture.md) — アーキテクチャ概要・コンポーネント設計
- [docs/BACKLOG.md](docs/BACKLOG.md) — 案件一覧とステータス
- [docs/CHANGELOG.md](docs/CHANGELOG.md) — リリース履歴
- [docs/TECH_STACK.md](docs/TECH_STACK.md) — 技術スタック定義書
