# bug-015: 調査・修正計画

> **注意（2027-01-02）**: この計画の後に feat-027 が同じファイルを変えた。3.2 の (7)・(8)・(9) と 3.3 の例外は、今のコードに合わない。実装の前に、`docs/issues/feat-027-recording-result-check/design.md` 11.2 に従って直し、レビューし直す。feat-028 でも録画の流れが変わった（MP4 の画像は突き合わせスレッドが受け取る）。MP4 では、開始時刻より前に撮った試し撮りの残りは突き合わせで捨てられるが、`late or duplicate` に数えられて警告になるので、その前に捨てる必要がある。フレーム番号の引き算は、MP4 では要らない。

## イテレーション1 (2027-01-02)

### 1. 不具合の特定

- **対応する要求**: `docs/requirements.md` 1.2・2.4（全カメラの同期録画）、5.3（撮影の開始）
- **対応する設計**: `docs/feature_design.md` 4.1（録画開始シーケンス）、9.1（録画開始前のエラー）
- **現在の動作**: 撮影を始めると、まれに（290 回中 8 回）`05520128` の全フレームが不完全として捨てられ、その録画の映像が 1 枚も残らない。再現は `experiments/repeat_start.py`
- **期待する動作**: 全カメラの映像が残る。届かないカメラがあるなら、録画を始める前に分かる（設計書 9.1「一部カメラのみの録画は意味をなさない」）
- **エラーメッセージ**: なし。録画後のレポートに `frames=0` と出るだけ

### 2. 原因分析

詳細は `experiments/measurement_log.md`。

1. **カメラの側の異常（引き金）**。カメラが、全フレームの最後の画像パケットを送らず、エラーの状態コード `0x8eff` を返す。PC やネットワークの取りこぼしではない。カメラの中の原因は未特定で、アプリからは直せない
2. **アプリが、フレームが届くことを確かめずに録画を始める（アプリ側の原因）**。`recording_controller.py` の `_worker_mp4()`・`_worker_raw()` は `acquisition_start()` の後、フレームを待つだけで、1 枚も届かなくても最後まで気づかない

悪い状態は `acquisition_start()` の時に決まる。同じ撮影の間は直らず（予約のやり直しでは 4 回中 0 回）、撮影を始め直すと直る（8 回中 8 回）。正常に始まった撮影が、予約のやり直しで悪くなったことはない（848 件中 0 件）。

本修正は引き金を取り除くものではなく、録画の前に見つけて避けるものである。

### 3. 修正内容

#### 3.1 考え方

1. 撮影の開始を、録画スレッドから録画の準備（`prepare()`）に移す
2. 開始時刻を予約する前に、全カメラで 3 枚ずつ試し撮りする
3. 3 枚届かないカメラは、撮影を止めて始め直し、もう一度試す。1 台につき最大 3 回
4. 3 回とも届かないカメラがあれば、録画を始めず、カメラの番号を表示する
5. 届いたカメラの撮影は**止めずに**、そのまま本番に使う。止めると、次の開始でまた悪くなりうるため
6. 試し撮りのフレームは捨てる。CSV のフレーム番号は今までどおり 1 から始まるよう、試し撮りの分を引く

`05520128` の発生率 2.8% が毎回独立なら、3 回続けて起きるのは約 4.5 万回に 1 回である。

準備の時間は、約 0.3 秒から約 1.8 秒に延びる（試し撮りの予約 1.0 秒先、3 枚 0.1 秒、止まるのを待つ 0.3 秒、ほか）。始め直すたびに約 1.5 秒延びる。この間、画面は操作を受け付けない（今の準備中と同じ）。「Start after」の秒数は準備の後から数えるので、短くならない。

#### 3.2 `src/synchroCap/recording_controller.py`

(1) クラスの定数を `CLOCK_REPEAT` の次に追加する。

```python
    # 録画の前の試し撮り（bug-015）
    TEST_FRAMES = 3             # 1 台あたりの枚数
    TEST_ATTEMPTS = 3           # 1 台あたりの、撮影を始める回数の上限
    TEST_LEAD_S = 1.0           # 予約する時刻までの秒数。命令の返事の遅れ（約 0.75 秒）より長くする
    TEST_MARGIN_S = 0.5         # 最後の 1 枚が届くのを待つ余裕
    TEST_QUIET_S = 0.3          # 取り消しの後、この秒数届かなければ止まったと見なす
    TEST_STOP_TIMEOUT_S = 5.0   # 試し撮りが止まるのを待つ上限
    TEST_GUARD_NS = 500_000_000 # 開始時刻よりこれ以上前に撮ったフレームは、試し撮りの残りと見なす
```

(2) `RecordingSlot` の `trigger_interval_fps` の次に追加する。

```python
    frame_number_base: int = 0  # 試し撮りの最後のフレーム番号（bug-015）
```

(3) `prepare()` の Phase 4・Phase 5 を次に置き換える。

修正前:

```python
        # Phase 4: 時計の確認とスケジュール設定
        if not self._calculate_and_schedule():
            return self._abort_prepare()

        # Phase 5: ffmpeg起動と録画sink準備
        if not self._setup_recording():
            return self._abort_prepare()
```

修正後:

```python
        # Phase 4: カメラのパラメータ取得、ffmpeg起動と録画sink準備
        if not self._read_camera_parameters():
            return self._abort_prepare()
        if not self._setup_recording():
            return self._abort_prepare()

        # Phase 5: 試し撮り（bug-015）
        if not self._check_frame_delivery():
            return self._abort_prepare()

        # Phase 6: 時計の確認とスケジュール設定
        if not self._calculate_and_schedule():
            return self._abort_prepare()
```

ほかの区切りのコメントの番号も合わせる（`_calculate_and_schedule()` の上は `Phase 6`、`_setup_recording()` の上は `Phase 4`、録画スレッドの上は `Phase 7`）。

(4) `_calculate_and_schedule()` の先頭の、カメラパラメータを取得するループ（`# カメラパラメータを取得` から、`Failed to get camera parameters` の `return False` まで）を、中身を変えずに次のメソッドへ移す。

```python
    def _read_camera_parameters(self) -> bool:
        """画像の大きさなどをカメラから読む"""
        # （移したループ）
        return True
```

`_calculate_and_schedule()` の終わりの予約のループを、次に置き換える。

修正前:

```python
        for slot in self._slots:
            if not self._configure_action_scheduler(slot):
                return False
```

修正後:

```python
        for slot in self._slots:
            if not self._schedule_action(slot, self._host_target_ns):
                return False
            self._log(f"[{slot.serial}] Scheduled at {self._host_target_ns}")
```

(5) `_configure_action_scheduler()` を、次の 2 つに置き換える。各命令と、失敗したときの扱いは変えない。予約のログは (4) で出す。

```python
    def _configure_trigger(self, slot: RecordingSlot) -> None:
        """Trigger設定"""
        prop_map = slot.grabber.device_property_map

        try:
            prop_map.set_value(ic4.PropId.TRIGGER_SELECTOR, "FrameStart")
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to set TRIGGER_SELECTOR: {e}")

        try:
            prop_map.set_value(ic4.PropId.TRIGGER_SOURCE, "Action0")
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to set TRIGGER_SOURCE: {e}")

        try:
            prop_map.set_value(ic4.PropId.TRIGGER_MODE, "On")
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to set TRIGGER_MODE: {e}")

    def _schedule_action(self, slot: RecordingSlot, target_ns: int) -> bool:
        """target_ns（PC の時刻）から一定の間隔で撮影するよう予約する"""
        prop_map = slot.grabber.device_property_map
        interval_us = round(1_000_000 / slot.trigger_interval_fps)

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_CANCEL, True)
        except ic4.IC4Exception as e:
            self._log(f"[{slot.serial}] Warning: failed to cancel action scheduler: {e}")

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_TIME, int(target_ns))
        except ic4.IC4Exception as e:
            self._set_error(f"Failed to set ACTION_SCHEDULER_TIME for {slot.serial}: {e}")
            return False

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_INTERVAL, interval_us)
        except ic4.IC4Exception as e:
            self._set_error(f"Failed to set ACTION_SCHEDULER_INTERVAL for {slot.serial}: {e}")
            return False

        try:
            prop_map.set_value(ic4.PropId.ACTION_SCHEDULER_COMMIT, True)
        except ic4.IC4Exception as e:
            self._set_error(f"Failed to commit ACTION_SCHEDULER for {slot.serial}: {e}")
            return False

        return True
```

(6) 次の 2 つのメソッドを `_calculate_and_schedule()` の前に追加する。

```python
    def _check_frame_delivery(self) -> bool:
        """試し撮りをし、フレームが届かないカメラは撮影を始め直す（bug-015）

        届くかどうかは撮影の開始で決まる。届いたカメラの撮影は、止めずにそのまま録画に使う。
        """
        for slot in self._slots:
            self._configure_trigger(slot)

        pending = list(self._slots)
        for attempt in range(1, self.TEST_ATTEMPTS + 1):
            for slot in pending:
                try:
                    if attempt > 1:
                        slot.grabber.acquisition_stop()
                    if not self._schedule_action(slot, time.time_ns() + int(self.TEST_LEAD_S * 1_000_000_000)):
                        return False
                    slot.grabber.acquisition_start()
                except ic4.IC4Exception as e:
                    self._set_error(f"Failed to start acquisition for {slot.serial}: {e}")
                    return False

            counts = self._take_test_frames(pending)
            if counts is None:
                return False
            pending = [slot for slot in pending if counts[slot.serial] < self.TEST_FRAMES]
            if not pending:
                self._log(f"Test frames OK: all {len(self._slots)} cameras")
                return True
            for slot in pending:
                self._log(
                    f"[{slot.serial}] Warning: only {counts[slot.serial]} of {self.TEST_FRAMES} test frames arrived "
                    f"(attempt {attempt}/{self.TEST_ATTEMPTS})"
                )

        self._set_error("No usable frames from: " + ", ".join(slot.serial for slot in pending))
        return False

    def _take_test_frames(self, slots: List[RecordingSlot]) -> Optional[Dict[str, int]]:
        """試し撮りのフレームを受け取って捨て、カメラごとの枚数を返す。止められなければ None（bug-015）"""
        counts = {slot.serial: 0 for slot in slots}

        def discard() -> bool:
            """届いている分を捨てる。1 枚でもあれば True"""
            found = False
            for slot in slots:
                while (buf := slot.recording_sink.try_pop_output_buffer()) is not None:
                    counts[slot.serial] += 1
                    slot.frame_number_base = buf.meta_data.device_frame_number
                    buf.release()
                    found = True
            return found

        slowest_fps = min(slot.trigger_interval_fps for slot in slots)
        deadline = time.monotonic() + self.TEST_LEAD_S + self.TEST_FRAMES / slowest_fps + self.TEST_MARGIN_S
        while time.monotonic() < deadline and min(counts.values()) < self.TEST_FRAMES:
            discard()
            time.sleep(0.001)

        for slot in slots:
            try:
                slot.grabber.device_property_map.set_value(ic4.PropId.ACTION_SCHEDULER_CANCEL, True)
            except ic4.IC4Exception as e:
                self._set_error(f"Failed to stop test frames for {slot.serial}: {e}")
                return None

        # 取り消す前に撮った分が届き終わるまで捨てる。さらに遅れた分は _discard_test_frame() が捨てる
        now = time.monotonic()
        quiet_from, limit = now, now + self.TEST_STOP_TIMEOUT_S
        while now - quiet_from < self.TEST_QUIET_S:
            if now > limit:
                self._set_error("Test frames did not stop")
                return None
            if discard():
                quiet_from = time.monotonic()
            time.sleep(0.001)
            now = time.monotonic()
        return counts
```

(7) `_worker_mp4()` と `_worker_raw()` の先頭の、`acquisition_start()` を呼ぶ `try` のブロック（上のコメント `# acquisition開始` を含む）を削除する。

(8) 次のメソッドを `_worker()` の前に追加する。

```python
    def _discard_test_frame(self, slot: RecordingSlot, buf: ic4.ImageBuffer) -> bool:
        """試し撮りの残りなら捨てて True を返す（bug-015）"""
        md = buf.meta_data
        if md.device_timestamp_ns >= self._host_target_ns - self.TEST_GUARD_NS:
            return False
        slot.frame_number_base = md.device_frame_number
        buf.release()
        return True
```

2 つのワーカーの、`buf is None` の場合の `continue` の直後（`# CSV記録` の前）に、次を追加する。

```python
            if self._discard_test_frame(slot, buf):
                continue
```

試し撮りは、開始時刻を決める前に撮り終わっている。開始時刻はその 1 秒以上後（画面の「Start after」の最小が 1 秒）で、カメラと PC の時計の差は 1.0 ms 以内と確かめてある。このため、試し撮りのフレームの時刻は必ず開始時刻の 0.5 秒より前、本番のフレームの時刻は必ず 0.5 秒前より後になる。

(9) 2 つのワーカーの `frame_no = f"{md.device_frame_number:05}"` を、次に変える。

```python
                    frame_no = f"{md.device_frame_number - slot.frame_number_base:05}"
```

#### 3.3 エラー処理

| 状況 | 動作 |
|---|---|
| 3 枚届かないカメラがある | 警告を出し、そのカメラだけ撮影を始め直す |
| 3 回とも届かない | `No usable frames from: {番号}` を出し、録画を始めない |
| 撮影の開始・停止・試し撮りの予約・取り消しが失敗した | カメラの番号を出し、録画を始めない |
| 取り消しの後も 5 秒間、0.3 秒の切れ目なくフレームが届く | `Test frames did not stop` を出し、録画を始めない |
| 取り消しの後、0.3 秒を超えて遅れて試し撮りのフレームが届いた | 録画スレッドが撮影時刻で見分けて捨て、番号の基準もその番号に直す |
| 試し撮りの最後の 1 枚が、ネットワークの取りこぼしで届かなかった | 録画は続ける。そのカメラの CSV のフレーム番号は、欠けた枚数だけ大きい番号から始まる。時刻と映像には影響しない。要求仕様書 2.6 で許容している。番号の基準を「本番で最初に届いたフレーム」にすれば常に 1 から始まるが、本番の 1 枚目が欠けたことが番号から分からなくなるので採らない |

録画を始めないときの後始末とダイアログは、既存の `_set_error()`・`_abort_prepare()`（bug-017）のまま。`_cleanup()` は、ストリームが動いていれば撮影とストリームを止める。

準備の順番が変わるため、時計の確認（bug-018）で録画を止めたときも、出力フォルダに見出しだけの CSV が残る。今も ffmpeg の起動に失敗したときは同じである。

#### 3.4 変更しないもの

- `ui_multi_view.py`: 失敗したときのダイアログは既にある
- 録画の途中でフレームが届かなくなったことの監視: 本案件の対象外。今回の現象は撮影の開始で決まる
- ライブビューだけのとき: 届かなければ画面で分かり、選び直せば撮影が始め直される。対象外
- カメラのファームウェア、ドライバ

#### 3.5 文書への反映（実装前に保存済み）

`docs/requirements.md` 2.6（新規）・5.2・5.3、`docs/feature_design.md` 3.1・3.2・3.3・4.1・7.2・9.1・10.1・11.2・12.4（新規）、`docs/architecture.md`「録画フロー」。

### 4. 影響範囲

- 録画の準備が約 1.5 秒長くなる
- 録画の前に、試し撮りの映像がライブビューに 0.1 秒ほど出る
- 映像・CSV・Raw の形式と、開始時刻の決め方は変わらない（試し撮りの後の 1 枚目の時刻は、試し撮りをしない場合と同じ。測定2）
- **リグレッションのおそれ**: 試し撮りのフレームが録画に混ざる、フレーム番号がずれる、停止の後始末が変わる。5.1 と 5.2 で確かめる

### 5. 確認方法

#### 5.1 自動テスト（`tests/test_recording_test_frames.py` を新しく作る）

カメラと IC4 のライブラリは使わない。偽のカメラは、`ACTION_SCHEDULER_COMMIT` を受けて予約し、`acquisition_start()` の後、予約の時刻から間隔ごとにフレームを出す。`ACTION_SCHEDULER_CANCEL` で止まる。何回目の `acquisition_start()` が悪い状態になるかを指定でき、悪い状態では 1 枚も出さない。フレーム番号は 1 から続き、`acquisition_start()` で 1 に戻る。`TEST_LEAD_S` などの秒数は短い値に差し替える。

| # | 条件 | 期待する結果 |
|---|---|---|
| 1 | 8 台とも正常 | True。`acquisition_start()` は各 1 回、`acquisition_stop()` は 0 回 |
| 2 | 3 台目だけ、1 回目が悪い | True。3 台目だけ開始 2 回・停止 1 回。ほかは開始 1 回・停止 0 回 |
| 3 | 3 台目だけ、3 回とも悪い | False。エラーに 3 台目の番号だけ。開始 3 回 |
| 4 | 3 台目と 5 台目の 1 回目、3 台目の 2 回目が悪い | True。開始は 3 台目 3 回、5 台目 2 回、ほか 1 回 |
| 5 | 1 台、取り消しの後に 1 枚遅れて届く | True。その 1 枚も捨てられ、`frame_number_base` はその番号 |
| 5a | 1 台、取り消しの 0.4 秒後（`TEST_QUIET_S` を過ぎた後）に、試し撮りの 4 枚目が届く。Raw と MP4 のそれぞれで録画する | 4 枚目は映像・CSV・Raw のどれにも入らない。CSV のフレーム番号は 1 から続く |
| 5b | 1 台、試し撮りが 1・2・3 番まで届き、最後の 4 番だけ欠ける。本番は 5 番から始まり、MP4 で録画する | 録画は成功。CSV のフレーム番号は 2 から続き、行数は映像の枚数と一致 |
| 6 | 1 台、取り消しの命令が `IC4Exception` | False。エラーにカメラの番号 |
| 7 | 1 台、取り消してもフレームが止まらない | False。`Test frames did not stop` |
| 8 | 1 台、`acquisition_start()` が `IC4Exception` | False。エラーにカメラの番号 |
| 9 | `prepare()` → `start()` で Raw と MP4 を録画する（1 回目が悪いカメラを含む） | CSV のフレーム番号が 1 から続き、映像の枚数と一致。試し撮りのフレームが入らない |
| 10 | 3 と同じ条件で `prepare()` を呼ぶ | False。状態は `IDLE`。次に正常な条件で `prepare()` を呼ぶと True |

- 既存のテストの偽のカメラは、試し撮りのフレームを出せるように変える。フレームの時刻は、予約の時刻をもとにした値にする（開始時刻よりずっと前の値だと、試し撮りの残りとして捨てられるため）。`_configure_action_scheduler` を使うテストは新しい名前に合わせる。確かめている内容は弱めない。`test_prepare_succeeds_after_ptp_timeout` は、`_read_camera_parameters` と `_check_frame_delivery` も True を返す関数に差し替える
- 3.2 の (3) の `_check_frame_delivery()` の呼び出しを外し、`acquisition_start()` だけを行うように変えると、2・3・4・10 に当たる異常が見つからなくなることを、複製で確かめる
- 全テストの出力を `tests/results/bug-015_test_result.txt` に保存する

#### 5.2 カメラを使う確認（Claude Code が実行。画面なし）

(A) 発生した回を含む、多数の録画。`experiments/check_recording.py` を作る。画面を使わず、直した `RecordingController` を 8 台で動かす。録画ごとに、ライブビューと同じストリームを始めてから `prepare()`・`start()` を呼ぶ。Start after 1 秒、Duration 1 秒、MP4、30 fps。約 1 分ずつに分けて、合計 150 回行う。途中で見つかって始め直した回が 3 回に満たなければ、3 回になるまで、最大 300 回まで続ける（発生率 2.8% なら、150 回で約 4 回）。

(B) アプリ全体の確認。bug-018 の `experiments/check_start_sync.py` の `normal` を 3 回。

合格の条件:

1. (A) の全ての回で、8 台とも 30 枚以上。`prepare()` の失敗が 0 回
2. (A) で、試し撮りで見つかって始め直した回が 3 回以上あり、その回も条件 1・3 を満たす
3. (A) の全ての回で、8 台とも最初のフレームの時刻が開始時刻から 1 コマ（33.3 ms）以内（＝本番の 1 枚目が欠けていない）で、8 台の差が 1.0 ms 以内。CSV の番号は 1 から始まり、抜けがない。CSV の行数と録画の枚数が一致する。最初の番号が 2 以上の回は、上の時刻の条件を満たし、その回の試し撮りの `StreamPacketLossFrameCount` がそのカメラで 1 以上増えていれば、3.3 の例外（試し撮りの最後が欠けた）として記録し、合格とする。どちらかを満たさなければ不合格
4. (B) が 3 回とも、bug-018 の合格の条件を満たす
5. 終了コード 0。`Traceback`・`Library.init was not called`・新しいコアダンプ・残った ffmpeg がない

300 回で条件 2 に届かないときは、合格にせず、ユーザーに報告する。返事の遅れで `prepare()` が失敗した回も条件 1 の不合格とし、原因を調べる。

#### 5.3 本物の画面での確認（ユーザーが実行）

ふだんどおりに 1 回録画し、エラーが出ずに終わることを見る。
