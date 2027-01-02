# 要求仕様（最終更新版）
対象: `src/synchroCap/`（中核アプリ：PTP同期複数カメラ録画）
目的: PTP 同期 + Action Scheduler による複数カメラ同時録画（MP4 / ffmpeg）

> **位置づけ**: 本書は中核アプリ（PTP同期録画）の要求仕様。キャリブレーション等の増分機能は `docs/issues/{案件}/requirements.md` を参照。
> 元はプロトタイプ `ic4.demoapp/demoapp.py` 向けに作成され、機能は現行 `src/synchroCap/` に統合済み。

> **注意（Codex 用）**
> - 本文は「要求仕様」のみを記述する。
> - 実装コードは一切含めない。
> - 仕様として未確定な事項のみ **「** 要調査 **」** と明記する。
> - 推測・補完は禁止。記載内容はコード事実またはユーザー確定仕様のみ。

---

## 1. 目的と成功条件

### 1.1 最終目的
PC を PTP グランドマスターとし、PTP 同期された複数カメラについて、  
Action Scheduler（Action0）を用いて FrameStart を同時に発火させ、  
各カメラの映像を録画する機能を GUI アプリ `src/synchroCap/` に実装する。

### 1.2 「同時開始」の定義
「同時開始」とは、カメラ側の FrameStart が Action Scheduler（Action0）によって発火し始めた時刻を指す。  
ホスト側の処理時刻やスレッド開始時刻は基準としない。

### 1.3 フェーズ範囲
本仕様は以下を対象とする。
- 録画開始スケジュール設定
- 録画開始（Action による FrameStart）
- 録画継続
- Duration に基づく自動停止
- 録画の結果の確認（feat-027）

以下は本フェーズでは対象外とする。
- UI による明示的な停止操作
- 全停止ポリシーの高度化
- 例外時リカバリ

---

## 2. 時刻同期・スケジューリング要件

### 2.1 PTP 構成
- PC が PTP グランドマスター
- カメラが PTP Slave
- 録画開始は Action Scheduler（Action0）で制御する
- 録画中の撮影の間隔と、設定した間隔（30 fps なら 33.333 ミリ秒）との差は 0.1 ミリ秒以内とする（bug-013）。そのため、chrony が NTP とのずれを直す速さ（`maxslewrate`）を 5 ppm（1 秒に 5 マイクロ秒）以下に抑える。PC の発振器の速さを補う平常の補正（記録にある最大 2.734 ppm）は、この 5 ppm に含めない。chronyd の起動後、時計の更新が 3 回済むまでは対象外とする

### 2.2 PTP Slave 待機
録画スケジュール設定前に、全カメラが PTP Slave 状態であることを確認する。  
待機方法・判定方法は `dev/tutorials/10_csv_continuity/s10_rec4cams.py` と同一方式を踏襲する。

### 2.3 カメラと PC の時計の確認
カメラの時計が PC と合っていることを、録画のたびに確かめる（bug-018）。PTP の状態が Slave であることだけでは、合っているとみなさない。
- 1 台ずつ、TIMESTAMP_LATCH の直前・直後の time.time_ns() と、TIMESTAMP_LATCH_VALUE のカメラの時刻を組にする
- ずれ = カメラの時刻 - 直前と直後の真ん中。誤差の最大 = 直前から直後までの半分
- 1 台につき 5 回測り、直前から直後までが最も短い回を使う。測っている間に PC の時計が戻って負になった回は使わない
- 「ずれの大きさ + 誤差」が 1.0 ミリ秒を超えるカメラ、または時計を読めないカメラが 1 台でもあれば、録画を始めずにエラーを出す
- 測ったずれは、開始時刻の計算に使わない
- 保証するのは、各カメラと PC の差が 1.0 ミリ秒以内であること。2 台が反対向きにずれていれば、カメラどうしの差（＝録画の開始の差）は最大 2.0 ミリ秒になりうる。これを許容する

### 2.4 相対秒から ACTION_SCHEDULER_TIME への写像
GUI 入力は相対秒のみとする。

- host_target_ns = time.time_ns() + start_delay_s * 1e9
- ACTION_SCHEDULER_TIME = host_target_ns（全カメラで同じ値。bug-018）
- ACTION_SCHEDULER_COMMIT を実行

スケジュールが過去になっても補正は行わない。

### 2.5 Trigger 設定
各カメラで以下を設定する。
- TriggerSelector = FrameStart
- TriggerSource = Action0
- TriggerMode = On

### 2.5.1 撮影時刻の意味（feat-028）
- `device_timestamp_ns` は「予約した時刻 + 露光時間 + 約 2.17 ミリ秒」。露光時間の違うカメラは、同時に撮っても時刻が違って見える
- 露光時間が長すぎると、カメラは 1 枚おきにしか撮れない。DFK 33GR0234 の測定では、30 fps で 11 ミリ秒までは撮れ、12 ミリ秒以上では撮れなかった（`docs/issues/feat-028-frame-matching/README.md`）

### 2.6 録画の前の試し撮り（bug-015）
カメラは、撮影の開始のときに、フレームを最後まで送れない状態になることがある（05520128 で 290 回中 8 回）。録画の前に確かめる。

- 開始時刻を予約する前に、全カメラで 3 枚ずつ試し撮りする
- 3 枚届かないカメラは、撮影を始め直して、もう一度試す。1 台につき最大 3 回
- 3 回とも届かないカメラがあれば、録画を始めず、カメラの番号をエラーに出す
- 届いたカメラの撮影は止めずに、そのまま録画に使う
- 試し撮りのフレームは、映像にも CSV にも入れない。CSV のフレーム番号は、録画の 1 枚目を 1 とする。ただし、試し撮りの最後のフレームがネットワークで欠けたカメラでは、欠けた枚数だけ大きい番号から始まる（時刻と映像には影響しない。測定では 96 件中 0 件）
- 「Start after」の秒数は、試し撮りが終わってから数える

---

## 3. 録画データ・保存要件

### 3.1 保存形式
保存形式は MP4。  
保存主体は ffmpeg とし、Python 側は raw フレーム bytes を ffmpeg の stdin に供給するのみ。

### 3.2 ffmpeg 入力形式
`s10_rec4cams.py` 準拠。
- rawvideo
- Pixel format: BayerGR8
- stdin 入力（-i -）
- arr.tobytes() を write

### 3.3 エンコード方式
- hevc_nvenc 固定
- エラー処理・フォールバックは行わない

### 3.4 保存先・命名規則
- 保存先ルート: captures/
- ディレクトリ: captures/YYYYMMDD-HHmmss/
- YYYYMMDD-HHmmss は **スケジュール確定時刻** 基準
- ファイル名: cam{serial}.mp4  
  例: cam05520125.mp4

### 3.5 同じ瞬間の画像（feat-028）
- 全カメラの MP4 の N 枚目は、同じ瞬間に撮った画像とする。録画の長さによらない
- MP4 に書く直前に、1 コマごとに全カメラの撮影時刻を突き合わせる。届かない画像は 1 秒まで待ち、届かなければ直前の画像で埋めて、CSV の `filled` を 1 にする
- 予定どおりに終わった録画では、全カメラの枚数を Duration × fps ちょうどにする
- トリガーの fps がカメラの間で違う、200 fps を超える、露光が自動、露光時間を読めない、のどれかなら、MP4 の録画を始めない
- Raw は対象外。詳細は `docs/issues/feat-028-frame-matching/requirements.md`

---

## 4. GUI 要件

### 4.1 入力項目
- Start after（相対秒）
- Duration（秒）

出力パス指定 UI は存在しない。

### 4.2 操作
- Start によりスケジュール確定・録画開始
- UI 上で明示的な停止操作は行わない
- Duration 経過で自動停止

### 4.3 録画の秒数の表示（feat-026）
- 録画が始まるまでの残り秒数と、録画が始まってからの秒数を Status 欄に出す。詳細は `docs/issues/feat-026-recording-time-display/requirements.md`

### 4.4 録画の結果の確認（feat-027）
- 録画に問題（撮影の開始や書き込みの失敗、ffmpeg の異常終了、フレームの欠けと不足、埋めた画像（feat-028）、読めない MP4）があれば、録画の後に、カメラの番号と理由をダイアログで出す。詳細は `docs/issues/feat-027-recording-result-check/requirements.md`

---

## 5. 実装構成要件

### 5.1 並列化モデル
1 カメラ = 1 スレッド（s10_rec4cams.py 準拠）。MP4 では、全カメラの画像を突き合わせるスレッドを 1 本加える（feat-028）。

### 5.2 録画スレッドの責務
- QueueSink からフレーム取得（MP4 では突き合わせスレッドが取得し、同じ瞬間の組にして各録画スレッドに渡す。feat-028）
- raw bytes 化
- ffmpeg stdin に write
- ffmpeg 異常終了検知時は早期停止
- 映像の書き込みが済んだフレームだけを CSV に記録する（feat-027）

### 5.3 Stream setup と DEFER
- Display + QueueSink を同一 Grabber で併用する
- stream_setup 時に DEFER_ACQUISITION_START を使用
- acquisition_start() は録画の準備の中（試し撮りの前）で呼ぶ。録画スレッドでは呼ばない（bug-015）

### 5.4 Duration 終了時の停止手順（確定）
Duration 経過による自動停止は、以下の順序で行う（`s10_rec4cams.py` 準拠）。MP4 では、予定枚数を書き終えたときに始める（feat-028）。

**録画スレッド側**
1. output_stream（= ffmpeg stdin）を flush
2. grabber.acquisition_stop()
3. grabber.stream_stop()
4. スレッド終了

**メイン（後始末）側**
5. ffmpeg_proc.stdin.close()（未 close の場合）
6. ffmpeg_proc.wait()
7. grabber.acquisition_stop()（保険的呼び出し）
8. grabber.stream_stop()（保険的呼び出し）
9. grabber.device_close()

### 5.5 GUI ライフサイクルの前提（確定）
- 録画中は、UI 操作によりタブ切替や表示ストリーム停止（slot_stop 相当の処理）が発生しない前提とする。
- 具体的には「録画中はタブ切替できないよう UI を固定する」機能を、次フェーズ以降の改修で追加する方針とする。
- 本フェーズの実装では、録画中に slot_start/slot_stop が再入して Grabber / Stream / Sink を破棄・再初期化しないことを前提に、
  Grabber / Stream / Sink / ffmpeg のライフサイクルは録画制御側が一元管理し、Duration 終了後にのみ停止・解放を行う。例外は、5.6 の確認で承諾されたときの打ち切りだけとし、この場合も停止・解放は録画制御側が 5.4 の順序で行う（feat-025）。

### 5.6 アプリの終了（bug-016）
- 録画していないときにウィンドウを閉じると、カメラの映像が出ているかどうかとどのタブを開いているかによらず、エラーを表示せず終了コード 0 で終わること。
- 録画中（開始待ちと後始末を含む）に閉じようとしたときは確認を出し、承諾されたら録画を打ち切り、そこまでの映像を保存してから自動で終わること。録画に問題があれば、4.4 のダイアログで OK を押した後に終わること（feat-027）。取り消されたら録画を続けること（feat-025。詳細は `docs/issues/feat-025-abort-recording-on-close/requirements.md`）。


---

## 6. 非要件
- raw ファイル保存
- mp4 以外の形式
- 出力パス指定 UI
- 録画品質切替
- 高度なエラーハンドリング

---

## 7. 要調査項目一覧
1. GUI ライフサイクル（slot_start/stop、タブ切替）と録画スレッド／Grabber 管理の最終整合
