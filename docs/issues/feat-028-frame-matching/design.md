# feat-028: 同じ瞬間の画像の突き合わせ 機能設計書

コード例は、設計の意図を示すもの。名前・処理の順番・文言は、この設計書のとおりにする。

## 1. 対応要求マッピング

| 要求 | 設計 |
|------|------|
| FR-001・FR-002・FR-003 | 4.1・4.3 |
| FR-004 | 4.1・4.3・4.4 |
| FR-005 | 4.4 |
| FR-006 | 4.5 |
| FR-007 | 4.2 |
| FR-008 | 4.3・4.4 |

## 2. システム構成

| ファイル | 変更 |
|---------|------|
| `src/synchroCap/frame_matcher.py` | 新規。突き合わせの判定だけを行うクラス。カメラ・ファイル・スレッドを使わない |
| `src/synchroCap/recording_controller.py` | 突き合わせのスレッドを加え、MP4 の書き込みを、突き合わせた画像を受け取る形に変える |
| `tests/test_frame_matcher.py`、`tests/test_recording_matching.py` | 新規（9.1） |
| `tests/test_recording_abort.py`、`tests/test_recording_result.py` | 新しい動作に合わせる（9.1） |

```
カメラ 1〜8 → QueueSink 1〜8 → 突き合わせスレッド（1 本。FrameMatcher）
                                  ├→ write_queue 1 → 書き込みスレッド 1 → ffmpeg 1、CSV 1
                                  └→ write_queue 8 → 書き込みスレッド 8 → ffmpeg 8、CSV 8
```

`recording_controller.py` が `frame_matcher.py` を使う。逆はない。Raw は今までの `_worker_raw()` のまま。

## 3. 技術スタック

Python 3.10、標準ライブラリ（`collections`、`queue`、`threading`）、imagingcontrol4。追加のライブラリはない。

## 4. 詳細設計

### 4.1 `frame_matcher.py`（判定）

時刻はすべて整数の ns。各カメラの撮影時刻から、そのカメラの露光時間と、一定の遅れ 2.17 ms を引いた値（以下「補正した時刻」）を渡す。補正した時刻は、露光時間によらず、予約した瞬間とほぼ同じになる（README.md の測定では、露光 5・10・15 ms、8 台で、差は 0.01 ms 以内）。

```python
@dataclass
class Group:
    index: int            # 0 から始まる瞬間の番号
    instant_ns: int       # この瞬間の、補正した時刻
    items: List[Optional[Any]]  # カメラの順。届かなければ None


class FrameMatcher:
    def __init__(self, cameras: int, start_ns: int, interval_ns: int, total: int, wait_ns: int,
                 discard: Callable[[Any], None]) -> None:
        self._heads = [deque() for _ in range(cameras)]   # (補正した時刻, 画像, 受け取った時刻)
        self._active = [True] * cameras
        self._last_ns = start_ns - interval_ns            # 直前の瞬間
        self._next_index = 0
        self.late_counts = [0] * cameras
        # interval_ns, total, wait_ns, discard も保持する

    @property
    def finished(self) -> bool:
        return self._next_index >= self._total

    def push(self, camera: int, time_ns: int, item: Any, now_ns: int) -> None:
        """受け取った画像を加える。now_ns は PC の単調時計"""

    def retire(self, camera: int) -> None:
        """このカメラを待つのをやめ、持っている画像を捨てる"""

    def next_group(self, now_ns: int, wall_ns: int, drained: Sequence[bool]) -> Optional[Group]:
        """書いてよい次の瞬間の組を返す。まだ待つなら None

        now_ns（単調時計）と wall_ns（PC の時刻）は、今回の取り出しを始める前に読んだ値。
        drained はカメラごとに、その取り出しで、届いている画像をすべて取り出し終えたか。
        """

    def close(self) -> None:
        """持っている画像をすべて捨てる"""
```

`push()` は、`retire()` されたカメラの画像なら、加えずに捨てる。「捨てる」は `discard(item)` を呼ぶこと。

`next_group()` の手順:

1. `finished` なら None
2. 各カメラの先頭の画像が直前の瞬間以前のもの（`2 * (時刻 - _last_ns) < interval_ns`）なら、捨てて `late_counts` に 1 を足す。これを、先頭がそうでなくなるまで繰り返す
3. どのカメラにも画像がなければ:
   - `_active` のカメラの中に `drained` が False のものがあれば None（まだ取り出していない画像がある）
   - `wall_ns - (_last_ns + interval_ns) <= wait_ns` なら None
   - それを超えたら、次の瞬間は全カメラが欠けたと決める。手順 6 で、時刻を `_last_ns + interval_ns`、画像をすべて None にする
4. `_active` のカメラのうち、画像を持たないものがあれば、次のどちらかのとき None（まだ待つ）: 画像を持たない `_active` のカメラの中に `drained` が False のものがある、または、先頭の画像を受け取ってからの時間の最大が `wait_ns` 以下
5. 先頭の補正した時刻の最小を `ref` とする
   - `2 * (ref - _last_ns) >= 3 * interval_ns` なら、次の瞬間は全カメラが欠けている。手順 6 で、時刻を `_last_ns + interval_ns`、画像をすべて None にする。先頭の画像は残す
   - そうでなければ、`2 * (時刻 - ref) < interval_ns` の先頭の画像を取り出して組にし、ほかは None にする。時刻は `ref`
6. `Group(_next_index, 時刻, 画像)` を作り、`_last_ns` を時刻に、`_next_index` を 1 増やして返す

**届いている画像を欠けと間違えない理由**: 欠けは、「取り出しを始める前の時刻」で待ち時間を過ぎていて、かつ、その取り出しで SDK の側を空にしたときだけ決める。処理が一時的に遅れて SDK の側に画像がたまっていても、取り出し切るまでは欠けと決めない。

**誤差がたまらない理由**: 瞬間の番号は、直前の瞬間との差を整数のコマ数に直して進める。1 回ごとに端数が消え、`_last_ns` は実際に届いた画像の時刻に置き直される。間隔の値が実際とわずかに違っても、差は次へ残らない。全カメラの画像を、同じ 1 つの番号で数えるので、数え違いがあってもカメラの間ではずれない。

**最初の瞬間**: `start_ns` は予約した開始時刻。1 枚目の補正した時刻は開始時刻とほぼ同じなので、番号 0 になる。準備が遅れて最初の数枚を撮り逃したときは、手順 5 で埋める。開始時刻より前の撮影は、手順 2 で捨てる。

**時計が飛んだとき**（bug-010 の、NIC の時計が約 4.29 秒進んで戻る現象）: 進んだ分を埋め、戻った後は追いつくまでの画像を捨てる。全カメラで同じように起き、番号は元に戻る。埋めた枚数と捨てた枚数は警告に出る。

### 4.2 準備（FR-007）

`RecordingSlot` の最後に追加する。

```python
    # 同じ瞬間の画像の突き合わせ（feat-028）
    timestamp_delay_ns: int = 0  # 瞬間から撮影時刻までの遅れ（露光時間 + 一定の遅れ）
    write_queue: queue.SimpleQueue = field(default_factory=queue.SimpleQueue)
    writer_done: threading.Event = field(default_factory=threading.Event)
    filled_count: int = 0   # 埋めた枚数
```

`RecordingController` に、定数 `MATCH_WAIT_S = 1.0`、`MATCH_MAX_FPS = 200.0`、`MATCH_POP_LIMIT = 10`、`TIMESTAMP_DELAY_NS = 2_170_000`（露光時間を除いた、瞬間から撮影時刻までの遅れ。README.md の測定）、属性 `_total_frames: int = 0`（予定枚数）と `_matched_count: int = 0`（突き合わせた瞬間の数）を追加する。`prepare()` の `self._problems = []` の次で、どちらも 0 に戻す。

`prepare()` の PTP の確認（Phase 3）の後、`_calculate_and_schedule()` の前に、次を加える。

```python
        if self._output_format == OutputFormat.MP4 and not self._check_matching_conditions():
            return self._abort_prepare()
```

`_check_matching_conditions()` は次を順に行う。失敗したら `_set_error()` で理由を出し、False を返す。

1. `trigger_interval_fps` が全カメラで同じか。違えば `Trigger intervals differ between cameras: {番号} {fps} fps, …`（全カメラを並べる）。同じでも `MATCH_MAX_FPS` を超えていれば `MP4 recording supports up to 200 fps: {全カメラの番号}`
2. 各カメラの `ic4.PropId.EXPOSURE_AUTO` を `get_value_str()` で読む。`Off` でなければ `Auto exposure must be off for MP4 recording: {番号}, …`（当たるカメラをすべて並べる）
3. 各カメラの `ic4.PropId.EXPOSURE_TIME` を `get_value_float()` で読み（単位は µs）、`slot.timestamp_delay_ns = round(値 * 1000) + self.TIMESTAMP_DELAY_NS` とする
4. 2・3 で `ic4.IC4Exception` が出れば `Failed to read the exposure of {番号}: {e}`
5. `self._total_frames = round(self._duration_s * fps)`

露光時間は準備のときに 1 回だけ読む。録画中はタブがロックされ、アプリからは変わらない。

### 4.3 突き合わせスレッド（FR-001〜FR-004・FR-008）

`start()` で、MP4 のときだけ、全カメラの書き込みスレッドを始めた後に、`_match_frames()` を動かすスレッド（名前 `FrameMatcher`、daemon）を始め、`self._threads["matcher"]` に入れる。`_monitor_completion()` は今までどおり、`_threads` のすべてを待つ。

```python
    def _match_frames(self) -> None:
        """全カメラの同じ瞬間の画像を組にして、書き込みスレッドに渡す（feat-028）"""
        slots = self._slots
        interval_ns = round(1_000_000 / slots[0].trigger_interval_fps) * 1000
        matcher = FrameMatcher(len(slots), self._host_target_ns, interval_ns, self._total_frames,
                               int(self.MATCH_WAIT_S * 1e9), lambda buf: buf.release())
        try:
            while not matcher.finished and not self._stop_event.is_set():
                now_ns, wall_ns = time.monotonic_ns(), time.time_ns()
                drained = [True] * len(slots)
                for camera, slot in enumerate(slots):
                    if slot.writer_done.is_set():
                        matcher.retire(camera)
                        continue
                    for _ in range(self.MATCH_POP_LIMIT):
                        buf = slot.recording_sink.try_pop_output_buffer()
                        if buf is None:
                            break
                        matcher.push(camera, buf.meta_data.device_timestamp_ns - slot.timestamp_delay_ns, buf,
                                     time.monotonic_ns())
                    else:
                        drained[camera] = False  # 上限まで取り出した。まだ残っているかもしれない
                if all(slot.writer_done.is_set() for slot in slots):
                    break
                while not self._stop_event.is_set():
                    group = matcher.next_group(now_ns, wall_ns, drained)
                    if group is None:
                        break
                    self._matched_count += 1
                    for slot, buf in zip(slots, group.items):
                        slot.write_queue.put((group.index, group.instant_ns, buf))
                time.sleep(0.001)
        except Exception as e:
            for slot in slots:
                self._add_problem(slot, f"frame matching stopped by an error: {e}")
        finally:
            matcher.close()
            for slot, late in zip(slots, matcher.late_counts):
                if late:
                    self._add_problem(slot, f"{late} late or duplicate frames were discarded")
                slot.write_queue.put(None)
```

- 1 回の巡回で 1 台から取り出すのは 10 枚まで。画像が続けて届いても、ほかのカメラの取り出し、突き合わせ、打ち切りの確認に必ず戻るため。1 回の巡回は 1 ms 余りなので、200 fps でも取り出しは遅れない
- `push()` が例外を出すのは `meta_data` を読めないときだけで、そのときは録画全体を止め、全カメラに問題を記録する。画像は Python が参照をなくしたときに SDK へ戻る
- 画像の置き場所は、カメラごとに 500 枚分ある。1 台の書き込みが遅れると、そのカメラの 500 枚だけを使い切る。その後に届いた画像はそのカメラだけで失われ、突き合わせでは欠けになる。ほかのカメラの置き場所は減らない
- 書き込みが終わったカメラ（ffmpeg が落ちたなど）は `retire()` するので、ほかのカメラは待たされない
- 打ち切りは、1 組を作るたびに、その前に確かめる。打ち切りの要求の後は、次の組を作らずに終わる。作った組は必ず全カメラに渡してから確かめるので、渡し終えた組は全カメラで同じで、枚数もそろう
- `_add_problem()` は書き込みスレッドからも呼ばれる。リストへの追加は Python では 1 回の操作で、記録が壊れることはない

### 4.4 書き込みスレッド（FR-004・FR-005・FR-008）

`_worker_mp4()` の、`end_time` の計算から取得ループの終わりまでを、次に置き換える。撮影の開始と、その失敗の扱い、ループの後の `flush()` とログは変えない。

```python
        slot.frame_count = 0
        payload = bytes(slot.width * slot.height)  # 直前の画像。最初は黒

        while True:
            if ffmpeg_proc.poll() is not None:
                self._add_problem(slot, "ffmpeg stopped during recording")
                break
            try:
                item = slot.write_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            index, instant_ns, buf = item
            timestamp_ns = instant_ns + slot.timestamp_delay_ns
            if buf is not None:
                try:
                    timestamp_ns = buf.meta_data.device_timestamp_ns
                    payload = buf.numpy_wrap().tobytes()
                finally:
                    buf.release()
            try:
                output_stream.write(payload)
                output_stream.flush()
            except (OSError, ValueError) as e:
                self._add_problem(slot, f"failed to write video: {e}")
                break
            slot.frame_count += 1
            if buf is None:
                slot.filled_count += 1
            self._append_csv(slot, [f"{index + 1:05}", timestamp_ns, int(buf is None)])
```

- `_worker()` の `finally` の先頭（`_stop_camera()` の前）に `slot.writer_done.set()` を加える。Raw では使われないだけで、害はない
- ffmpeg が落ちたことは、今と同じく、1 枚ごとに `poll()` で確かめる。画像が来ない間も、0.1 秒ごとに確かめる
- 書き込みスレッドは `_stop_event` を見ない。終わりは、突き合わせスレッドが最後に入れる `None` で分かる

**CSV**: `_record_csv()` から、行の追加と書き出しの部分を `_append_csv(slot, row)` に分ける。失敗したときの扱い（問題を記録し、そのカメラの CSV だけをやめる）は変えない。`_record_csv()` は Raw だけが使い、番号の抜けを数えて `_append_csv()` を呼ぶ。メタデータの読み取りの失敗も、今までどおり `failed to write CSV` として扱う。見出しは、MP4 なら `["frame_number", "device_timestamp_ns", "filled"]`、Raw なら今までの 2 列。

**残った画像**: `_monitor_completion()` で、全スレッドの終わりを待った後、`_cleanup()` の前に、各カメラの `write_queue` を空になるまで取り出し、画像があれば `release()` する。

### 4.5 録画の後の確認（FR-006）

`_check_frame_count()` の先頭に、MP4 の場合を加える。この後の今までの処理は、Raw だけになる。

```python
        if self._output_format == OutputFormat.MP4:
            if slot.filled_count > 0:
                self._add_problem(slot, f"{slot.filled_count} of {slot.frame_count} frames did not arrive and were filled")
            expected = self._matched_count if self._stop_event.is_set() else self._total_frames
            if slot.frame_count < expected:
                self._add_problem(slot, f"only {slot.frame_count} of {expected} frames were recorded")
            return
```

`_cleanup()` のレポートの `expected` は、MP4 では `_total_frames`、Raw では今までの式にする。MP4 の枚数の確認（`_check_mp4()`）は変えない。

### 4.6 エラー処理と境界条件

| 状況 | 動作 |
|------|------|
| 1 台に 1 枚も届かない（bug-015 の現象） | 予定枚数の黒い MP4。`900 of 900 frames did not arrive and were filled` |
| 1 台が途中で止まった | 最後の画像で、予定枚数まで埋める |
| 全カメラに 1 枚も届かない | 予定の時刻を 1 秒過ぎるごとに、1 コマずつ埋めて進み、予定枚数で終わる |
| 露光が長く、1 枚おきにしか撮れない | 撮れなかった瞬間を埋める。MP4 の速さは正しいまま。警告が出る |
| 1 台の ffmpeg が落ちた | そのカメラだけ終わる。ほかは続く |
| 1 台の ffmpeg が固まった | ほかのカメラは予定枚数で MP4 に渡し終える。録画の終わりは、今までどおりそのカメラを待つ |
| 全カメラの書き込みが終わった | 突き合わせスレッドも終わる |
| 録画の開始前の打ち切り | 0 枚。問題にしない |
| 1 台だけの録画 | 同じ処理。間の瞬間が欠ければ埋める |
| 予定枚数が 0（Duration が最小の 1 秒で、0.5 fps 以下） | すぐに 0 枚で終わる |

## 5. 状態遷移

変えない。録画の終わりは、時計ではなく、全カメラの書き込みが終わったときになる。

## 6. ファイル

MP4 の場所・名前・変換の設定は変えない。CSV は MP4 の録画だけ、`filled` の列が増える。例:

```csv
frame_number,device_timestamp_ns,filled
00001,1798884357115376315,0
00002,1798884357148709297,1
00003,1798884357182042401,0
```

`frame_number` は、今まではカメラが付けた番号だったが、MP4 では瞬間の番号にする。欠けがなければ、今までと同じ値になる。

## 7. インターフェース

公開メソッドは増やさない。`FrameMatcher` は 4.1 のとおり。

## 8. ログ

突き合わせの終わりに `[RecordingController] Matched {数} of {予定枚数} instants` を出す。問題は feat-027 と同じ形で出す。

## 9. 確認方法

### 9.1 自動テスト

**`tests/test_frame_matcher.py`**（カメラ・スレッド・実時間を使わない。時刻を作って渡す）

| # | 条件 | 期待する結果 |
|---|------|-------------|
| 1 | 8 台、正常、10 コマ | 10 組。None なし。番号 0〜9。`finished` |
| 2 | 1 台だけ 3 コマ欠け、次の画像が届く | 待たずに、その 3 コマだけ None。次から正しい組 |
| 3 | 1 台が届かない。待ち時間の直前・直後 | 直前は None（まだ待つ）、直後は組を返す |
| 4 | 1 台が欠けと決まった後に、その画像が届く | 捨てて `late_counts` が 1。次の組は正しい |
| 5 | 同じ瞬間の画像が 2 枚 | 2 枚目を捨て、`late_counts` が 1 |
| 6 | 全カメラが同じ 2 コマを欠く。後の画像が届く | 2 コマとも全カメラ None。番号は飛ばない |
| 7 | 6 で、2 台目の画像だけがまだ届いていない（待ち時間の中） | まだ待つ。届いた後に正しい組 |
| 8 | 全カメラに何も届かない | `wall_ns` が予定 + 待ち時間を過ぎるごとに 1 組。予定枚数で `finished` |
| 8a | 8 で、1 台の `drained` が False | 待ち時間を過ぎていても None |
| 8b | 3 で、届かないカメラの `drained` が False | 待ち時間を過ぎていても None。True になれば組を返す |
| 9 | 最初の 2 コマを全カメラが欠く | 番号 0・1 が None、番号 2 から画像 |
| 10 | 開始時刻より前の画像 | 捨てる |
| 11 | 補正した時刻がカメラの間で ±0.5 ms 違い、コマごとにも揺れる | すべて正しい組 |
| 12 | 時刻が途中で 4.29 秒進み、3 コマ後に戻る | 番号が元に戻り、戻って追いついた後の組が正しい |
| 13 | `retire()` したカメラ | 待たない。持っていた画像と、後から加えた画像が捨てられる |
| 14 | `close()` | 残りがすべて捨てられる。渡した画像と捨てた画像の合計が、加えた数と一致 |
| 14a | 8 台、200 fps。カメラの間の差が最大 2.0 ms | 最初の瞬間から、すべて正しい組 |
| 15 | 2 台、108,000 コマ（1 時間）。間隔の値を 1/30 秒に変えたものも。ところどころ欠けさせる | 位置の誤り 0 |

**`tests/test_recording_matching.py`**（偽のカメラ・ffmpeg。`RecordingController` を動かす）

| # | 条件 | 期待する結果 |
|---|------|-------------|
| 20 | 2 台、正常。予定枚数より 5 枚多く届く | 2 台とも予定枚数ちょうど。問題なし。`filled` はすべて 0。全画像が `release()` される |
| 21 | 1 台目の途中の 3 枚が欠ける | 1 台目の ffmpeg への入力で、その 3 枚が直前の画像。後の画像は 2 台目と同じ位置。CSV の 3 行だけ `filled` が 1 で、時刻は計算値。問題は 1 台目だけ |
| 22 | 1 台目の最初の 2 枚が欠ける | 黒い画像 2 枚から始まる |
| 23 | 1 台目に 1 枚も届かない | 黒い画像が予定枚数。`N of N frames did not arrive` |
| 24 | 露光時間が 5 ms と 10 ms のカメラ | 埋めた画像 0 |
| 25 | 1 台目の ffmpeg が途中で落ちる | 2 台目は予定枚数で、埋めた画像 0。1 台目の問題に、`failed to write video` または `ffmpeg stopped during recording` と、`only` がある |
| 25a | 2 台目の書き込みを合図があるまで止めておき、1 台目の書き込みを失敗させる | 2 台目が終わる前に、1 台目の撮影とストリームが止まる |
| 26 | 1 台目の書き込みが 1.5 秒止まる | 2 台目の書き込みは遅れず、埋めた画像 0 |
| 27 | 途中で打ち切り | 2 台とも同じ枚数。CSV の行数も同じ。問題なし |
| 27a | 突き合わせの処理を 2 秒止め、その間の 60 枚を 2 台とも偽の Sink にためておく | 埋めた画像 0、捨てた画像 0。位置の誤り 0 |
| 27b | 何も届かない状態で、大量に埋めている途中に打ち切る（`next_group()` の 5 回目の呼び出しの中で要求する） | 2 台とも 5 枚。6 組目を作らない |
| 27c | 画像の取り出しの途中（1 台目の 3 枚目）に打ち切る | その取り出しの分からは組を作らない。2 台とも同じ枚数。全画像が `release()` される |
| 28 | トリガーの fps が違う、fps が 200 を超える（200.0 は通り、201.0 は断る）、`ExposureAuto` が `Continuous`、露光時間が読めない | `prepare()` が False。文言と番号。直すと True。Raw ではどれも True |
| 29 | Raw の録画 | CSV は 2 列。突き合わせスレッドは始まらない |
| 30 | `next_group()` が例外を出す | 録画が終わり、全カメラに `frame matching stopped by an error` |
| 31 | `tools/check_csv_continuity.py` の読み込みの関数に、21 の CSV を渡す | 例外が出ない |

**既存のテスト**（`tests/test_recording_result.py`、`tests/test_recording_abort.py`。全 51 ケースを新しい設計と照合した）

原則: MP4 の動作が変わったために合わなくなった期待だけを、新しい動作に合わせて変えてよい。次の確認は、どのテストからも取り除かない。

- 問題が起きたカメラだけが一覧に入る
- 取り出した画像がすべて `release()` される
- 書けた枚数と CSV の行数が一致し、行の順番が映像の順番と一致する
- 問題のないカメラは予定枚数まで続く
- どのカメラも撮影とストリームが止まる

偽の部品の変更: 画像の撮影時刻を、開始時刻から 30 fps の間隔で進む値（露光時間と一定の遅れを足す）にする。偽のカメラに `EXPOSURE_AUTO`・`EXPOSURE_TIME` の値を加える。`tests/test_recording_abort.py` の `FakeSink` は、常に画像を返すままでよい（取り出しは 1 回に 10 枚までなので、打ち切りの確認に戻る）。

| 対象 | 変更 |
|---|---|
| CSV の期待（見出しと行。両ファイル） | MP4 では 3 列（`filled` を加える）。Raw は 2 列のまま |
| feat-027 の #1・#2・#4・#6（MP4） | 正常なカメラの「予定枚数以上」を「予定枚数ちょうど」にする |
| feat-027 の #3・#4・#5（MP4） | 取り出した枚数を失敗の位置（5 枚・3 枚）と比べるのをやめる。先に取り出すので増えるため。書けた枚数と CSV の行数は失敗の位置と比べる |
| feat-027 の #4 の、止まった順番 | 1 台目が先に止まることを確かめるのをやめ、2 台がそれぞれ 1 回止まったことを確かめる。正常なカメラも枚数がそろえばすぐ終わり、順番が決まらないため。ほかのカメラを待たずに止まることは、下の 25a で確かめる |
| feat-027 の #7（3 枚目の `meta_data` の読み取りの失敗） | Raw で行う。1 枚の画像の `meta_data` を、映像の保存のための読み取り（1 回目）では返し、CSV のための読み取り（2 回目）で失敗させる |
| feat-027 の #8・#9（フレーム番号の抜け） | Raw で行う。MP4 の欠けは 21・22 で確かめる |
| feat-027 の #10（1 枚も届かない） | 期待を `30 of 30 frames did not arrive and were filled` にする |
| feat-027 の #11・#12・#12a（`_check_frame_count()` の直接の呼び出し） | 出力形式を Raw にして行う |
| feat-027 の #13（終了コード）の、画像が届かない場合 | 埋めた 30 枚を書いているので、終了コードを問題として記録する期待に変える。1 枚も書かないときに記録しないことは、開始前の打ち切りで確かめる |

上の表にないテストが通らないときは、原則に当たる理由を報告に書いたうえで、原則の範囲で変えてよい。原則の確認を取り除かないと通らないとき、または `src/` の側を設計と違う形にしないと通らないときは、中断して報告する。

実装のときに、次の 2 つを加えた（2027-01-02。`src/` は設計どおり）。

- `tests/test_recording_controller.py`（bug-017）の偽のカメラは、どの文字列の値にも PTP の状態を返すため、露光の確認で止まる。`ExposureAuto` には `Off` を返すようにした
- `tests/test_recording_result.py` と `tests/test_recording_matching.py` の偽のカメラの時計は、本物と同じく「ラッチした時点」の時刻を返すようにした。値を読んだ時点の時刻を返す作りでは、Python のガベージコレクション（約 20 ms）が間に入ると、時計の確認（bug-018）がずれと判定し、`test_frame_number_gap` が時々失敗した

全テストの出力を `tests/results/feat-028_test_result.txt` に保存する。

### 9.2 長時間の計算（Claude Code が実行）

`experiments/check_one_day.py` を作る。`FrameMatcher` に、8 台・30 fps・1 日分（2,592,000 コマ）の時刻を渡す。時刻には、カメラの間の差とコマごとの揺れ（±0.5 ms）を入れ、1 台あたり 0.01% の画像を欠けさせる。位置の誤りが 0 件で合格。範囲を分けて並列に動かすときも、番号は 1 日を通した値で確かめる。

### 9.3 カメラを使う確認（Claude Code が実行。画面なし）

feat-027 の `experiments/check_result.py` をもとに、`experiments/check_matching.py` を作る。欠けは、スクリプトが、届いた画像を突き合わせの前に捨てて起こす。位置は、CSV の撮影時刻（露光時間を引いた値）が、開始時刻 + (N − 1) × 間隔 + 2.17 ms から 1 ms 以内であることで確かめる。

| # | 条件 | 合格の条件 |
|---|------|-----------|
| A | 8 台、30 fps、MP4、10 秒を 5 回 | 全台 300 枚ちょうど。埋めた画像 0、問題なし。位置の誤り 0 |
| B | 8 台、30 fps、10 秒。1 台で 3 枚、別の 1 台で 2 秒分を捨てる | 全台 300 枚。埋めた行が、捨てた画像と一致。ほかの行の位置の誤り 0。その 2 台だけに警告 |
| C | 8 台、30 fps、10 秒。途中で 1 台の ffmpeg を止める | ほかの 7 台は 300 枚、埋めた画像 0 |
| D | 8 台、30 fps、10 秒。途中で 1 台の ffmpeg を 3 秒だけ一時停止する（SIGSTOP、SIGCONT） | 全台 300 枚、埋めた画像 0 |
| E | 8 台、30 fps、5 分を 1 回 | 全台 9,000 枚、埋めた画像 0、位置の誤り 0 |
| F | 8 台、トリガー 40 fps、露光 2 ms、10 秒を 2 回。露光は全 8 台を一時的に変え、例外が出ても最後に必ず元の値に戻して読み直す | 全台 400 枚、埋めた画像 0、位置の誤り 0 |
| G | 8 台、Raw、5 秒 | feat-027 の確認と同じ条件 |

最後の瞬間から、全台の書き込みの終わりまでの時間を A で測り、2 秒以内であることも確かめる。

### 9.4 本物の画面での確認（ユーザーが実行）

ふだんどおり 1 回録画し、ダイアログが出ずに `Ready` に戻ることを見る。枚数は Claude Code がファイルで確かめる。

## 10. 設計判断

| 判断 | 採用 | 却下した案と理由 |
|------|------|------------------|
| 判定の単位 | 全カメラを 1 つの番号で数える | カメラごとに数える: 数え違えたカメラだけが、最後までずれる |
| 番号の進め方 | 直前の瞬間との差を整数のコマ数に直す | 開始時刻からの経過を間隔で割る: 間隔の値のわずかな誤差が、枚数分たまる（1/30 秒で計算すると 1 時間で 36 ms） |
| 露光時間の補正 | 露光時間と一定の遅れを引いてから比べる | 引かない: 露光 2 ms と 10 ms のカメラで 8 ms の差が出る。40 fps では、判定の幅（±12.5 ms）の半分以上を使う |
| 自動露光 | 録画を始めない | 警告だけ: 露光時間が録画中に変わると、時刻の差の原因を区別できない。いまの保存済みの設定は、全カメラで `Off` |
| 途中で止まったカメラ | 最後まで埋める | そこで終える: 止まったのか、後で戻るのかを、その時点では区別できない。全台の枚数もそろわない |
| 書き込み | カメラごとのスレッドを残す | 突き合わせスレッドがまとめて書く: 1 台の ffmpeg が遅れると、全カメラが止まる |
| CSV の番号 | 瞬間の番号 | カメラの番号のまま: 埋めた画像に番号がない。欠けの位置は `filled` で分かる |
| Raw | 変えない | 同じ処理にする: Raw は 1 枚ごとに撮影時刻を持ち、後から対応を取れる。1 枚の書き直しの問題がない |

## 11. ほかの文書と案件への反映（完了するとき）

- `docs/requirements.md`: 3 章に「全カメラの MP4 の N 枚目は同じ瞬間の画像（feat-028）」を加える。5.1・5.2 を、突き合わせスレッド 1 本とカメラごとの書き込みスレッドに直す。4.4 に埋めた枚数を加える。2 章に、撮影時刻は「予約した時刻 + 露光時間 + 約 2.17 ms」であることを加える
- `docs/feature_design.md`: 2 章以降の構成図、3.1・3.2、4.2・4.3、5 章、9.1（4.2 の条件）、9.2、10.1・10.2、12.3（`MATCH_WAIT_S`）
- `docs/architecture.md`: ファイル構成と録画フロー
- `docs/issues/feat-001-csv-frame-timestamp-logging/requirements.md` 2.1・2.3、`docs/issues/feat-025-abort-recording-on-close/requirements.md` 4 節、`docs/issues/feat-027-recording-result-check/requirements.md` FR-001・FR-004: 「feat-028 で変更」の注記
- `docs/issues/inv-002-device-timestamp-meaning/README.md`: 測定の結果の注記
- `CLAUDE.md` のディレクトリ構成: `frame_matcher.py` を加える
- `docs/issues/bug-015-camera-all-frames-incomplete/investigation.md`: 注意書きに、feat-028 でも変わったことを加える。試し撮りのフレームは、開始時刻より前なら突き合わせで捨てられるが、`late or duplicate` に数えられる。フレーム番号の引き算は MP4 では要らなくなる
