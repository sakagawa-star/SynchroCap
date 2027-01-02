# bug-018: 調査・修正計画

## 取り下げた旧案（2027-01-02）

最初の計画は「全カメラに共通の PC との時計の差を測り、開始時刻に足す」だった。ユーザーの指摘により取り下げた。PC とカメラの時計が合っていることを先に確かめるべきで、ずれを足してつじつまを合わせる前提が誤りだったため。旧案のレビューは `reviews/codex-01.result.md`。

## イテレーション1 (2027-01-02)

### 1. 不具合の特定

- **対応する要求**: `docs/requirements.md` 1.2（全カメラの FrameStart が Action Scheduler で発火し始めた時刻を「同時開始」とする）、2.3・2.4（開始時刻の計算）
- **対応する設計**: `docs/feature_design.md` 5.1（時刻計算フロー）、9.1（録画開始前のエラー）、12.2（定数）
- **現在の動作**: カメラごとに違う開始時刻を設定する。差は毎回 1.8〜5.4 ms、まれに約 750 ms。再現手順は `README.md`
- **期待する動作**: 全カメラに同じ開始時刻を設定する。カメラの時計が PC と合っていると確かめられないときは、録画を始めずにエラーを出す
- **エラーメッセージ**: なし（ずれに気づけないことも問題）

ずれた回のログ（`docs/issues/feat-026-recording-time-display/experiments/results/mp4_normal_2.log` から抜粋）:

```
[RecordingController] [41520554] delta_ms=-374.888
[RecordingController] [41520556] delta_ms=+376.113
[RecordingController] [41520554] Scheduled at 1798820981477631809, interval=33333us
[RecordingController] [41520556] Scheduled at 1798820982228632129, interval=33333us
```

### 2. 原因分析

**原因箇所**: `src/synchroCap/recording_controller.py` の `_calculate_and_schedule()` と `_configure_action_scheduler()`

1. **測り方が誤っている（根本原因）**。全カメラに順番に `TIMESTAMP_LATCH`（今の時刻を覚える命令）を送り、全体の前後の PC の時刻の平均を、全カメラ共通の基準にする。命令した順番と返事の遅れが、時計の差 `delta_ns` に混ざる
2. **その `delta_ns` を開始時刻に足している（根本原因）**。`camera_target_ns = self._host_target_ns + slot.delta_ns`。時計が合っていても、開始がずれる
3. **PC とカメラの時計が合っているかを確かめていない**。見ているのは `PtpStatus` の文字が `Slave` かどうかだけ。元のスクリプト `dev/tutorials/10_csv_continuity/s10_rec4cams.py` には差が 3.0 ms を超えたら終了する確認があったが、アプリに移した最初のコミット（`588110e`）から入っていない
4. **`TIMESTAMP_LATCH` の失敗を警告だけで済ませる**。直後に読む値は、前に覚えた古い時刻になる

**実験で確かめたこと**:

| 事実 | 記録 |
|---|---|
| 8 台に同じ開始時刻を渡すと、最初のフレームの時刻の差は 10 回とも 0.0003 ms 以内。録画中の全フレームでも 0.0005 ms 以内 | `experiments/common-start/experiment_log.md` 実験A |
| 下の 3.1 の確認の処理は、時計をずらした 1 台だけを見つけ、ほかの 7 台は合格にした。測ったずれは、分かっているずれと 0.06 ms の差で一致した | 同 実験B |
| 合っているカメラの「ずれの大きさ + 誤差」は最大 0.596 ms（実験A の 11 回の録画の前後、176 件） | 同 実験A |
| 命令の返事は、ふだん 0.7〜0.8 ms。864 巡（6912 回）のうち 12 回は約 750 ms 遅れた | `experiments/measurement_log.md` |

返事が約 750 ms 遅れる原因は未特定。本案件は、遅れても開始がずれないようにするもので、遅れそのものは直さない。

### 3. 修正内容

#### 3.1 考え方

1. カメラ 1 台ずつ、命令の直前と直後の PC の時刻で挟んで時計を読む。カメラが時刻を覚えるのは必ずこの間なので、「真ん中との差」がずれ、「往復の半分」がその誤差の最大になる
2. 1 台につき 5 回測り、往復が最も短い回だけを使う（返事の遅れた回を避けるため）
3. 「ずれの大きさ + 誤差」が 1.0 ms 以内なら、時計の差は 1.0 ms 以内だと言える。1 台でも超えたら録画を始めない
4. 全カメラに同じ開始時刻（PC の時刻 + Start after の秒数）を渡す。測ったずれは足さない

例: 直前 10.0000 秒、直後 10.0007 秒、カメラ 10.0003 秒なら、ずれ −0.05 ms、誤差 0.35 ms、合わせて 0.40 ms で合格。直後が 10.7500 秒なら誤差が 375 ms なので、その回は使わない。

1.0 ms は 30 fps の 1 コマ（33.3 ms）の 3%。実験の判定基準と同じ値である。

**保証する範囲**: 各カメラと PC の差が 1.0 ms 以内であること。2 台が反対向きにずれていれば、カメラどうしの差（＝録画の開始の差）は最大 2.0 ms（1 コマの 6%）になりうる。これを許容する。カメラどうしの差も 1.0 ms 以内に絞る判定は加えない。測定の誤差だけで 1 台あたり最大 0.38 ms あり、正しく合っている 2 台でも上限に近づいて、録画できない回が出るため。実験では、測ったずれはすべて誤差の範囲内で、実際のずれは見えていない。CSV の時刻はカメラ自身の時計の値なので、この差は CSV の比較では見つけられない

#### 3.2 `src/synchroCap/recording_controller.py`

(1) クラスの定数を `FFMPEG_WAIT_TIMEOUT_S` の次に追加する。

```python
    CLOCK_LIMIT_MS = 1.0  # カメラと PC の時計の差の上限（bug-018）
    CLOCK_REPEAT = 5      # 1 台あたりの、時計を測る回数
```

(2) `RecordingSlot` の `delta_ns: int = 0  # ホストとの時刻オフセット` の行を削除する。

(3) `_calculate_and_schedule()` の `# TIMESTAMP_LATCHでオフセット計算` の行から、カメラごとのオフセットを計算するループの終わりまで（`# スケジュール時刻計算` の直前まで）を、次に置き換える。

修正前:

```python
        # TIMESTAMP_LATCHでオフセット計算
        host_ref_before_ns = time.time_ns()
        for slot in self._slots:
            try:
                slot.grabber.device_property_map.set_value(ic4.PropId.TIMESTAMP_LATCH, True)
            except ic4.IC4Exception as e:
                self._log(f"[{slot.serial}] Warning: TIMESTAMP_LATCH failed: {e}")
        host_ref_after_ns = time.time_ns()
        host_ref_ns = (host_ref_before_ns + host_ref_after_ns) // 2

        # 各カメラのオフセットを計算
        for slot in self._slots:
            try:
                camera_time_ns = int(
                    slot.grabber.device_property_map.get_value_float(ic4.PropId.TIMESTAMP_LATCH_VALUE)
                )
                slot.delta_ns = camera_time_ns - host_ref_ns
                delta_ms = slot.delta_ns / 1_000_000.0
                self._log(f"[{slot.serial}] delta_ms={delta_ms:+.3f}")
            except ic4.IC4Exception as e:
                self._set_error(f"Failed to get timestamp for {slot.serial}: {e}")
                return False
```

修正後:

```python
        # カメラの時計が PC と合っているか確かめる（bug-018）
        if not self._check_camera_clocks():
            return False
```

メソッドの docstring を `"""時計の確認と Action Scheduler の設定"""` に、その上の区切りのコメント `# Phase 4: オフセット計算とスケジュール設定` を `# Phase 4: 時計の確認とスケジュール設定` に変える（`prepare()` の中の同じ文のコメントも変える）。

(4) `_calculate_and_schedule()` の後に、次の 2 つのメソッドを追加する。

```python
    def _check_camera_clocks(self) -> bool:
        """全カメラの時計が PC と合っているか確かめる。合っていると言えなければ録画を始めない（bug-018）"""
        problems = []
        for slot in self._slots:
            measured = self._measure_clock(slot)
            if measured is None:
                problems.append(f"{slot.serial} (could not read the clock)")
                continue
            offset_ms, error_ms = measured
            self._log(f"[{slot.serial}] clock offset_ms={offset_ms:+.3f}, error_ms={error_ms:.3f}")
            if abs(offset_ms) + error_ms > self.CLOCK_LIMIT_MS:
                problems.append(f"{slot.serial} (offset {offset_ms:+.3f} ms, error {error_ms:.3f} ms)")
        if problems:
            self._set_error(
                f"Camera clocks could not be confirmed to match the PC within {self.CLOCK_LIMIT_MS} ms: "
                + ", ".join(problems)
            )
            return False
        return True

    def _measure_clock(self, slot: RecordingSlot) -> Optional[Tuple[float, float]]:
        """カメラの時計と PC の時計の（ずれ, 誤差の最大）を ms で返す。1 回も読めなければ None（bug-018）"""
        prop_map = slot.grabber.device_property_map
        best: Optional[Tuple[int, int]] = None  # 往復が最も短い回の（往復, ずれ）ns
        for _ in range(self.CLOCK_REPEAT):
            try:
                before_ns = time.time_ns()
                prop_map.set_value(ic4.PropId.TIMESTAMP_LATCH, True)
                after_ns = time.time_ns()
                camera_ns = prop_map.get_value_int(ic4.PropId.TIMESTAMP_LATCH_VALUE)
            except ic4.IC4Exception as e:
                self._log(f"[{slot.serial}] Warning: failed to read the camera clock: {e}")
                continue
            round_trip_ns = after_ns - before_ns
            if round_trip_ns < 0:
                self._log(f"[{slot.serial}] Warning: the PC clock went back while reading the camera clock")
                continue
            if best is None or round_trip_ns < best[0]:
                best = (round_trip_ns, camera_ns - (before_ns + after_ns) // 2)
        if best is None:
            return None
        return best[1] / 1_000_000.0, best[0] / 2 / 1_000_000.0
```

`typing` の import に `Tuple` を追加する。

(5) `_configure_action_scheduler()` の `camera_target_ns = self._host_target_ns + slot.delta_ns` を削除し、このメソッドの中の `int(camera_target_ns)` と、ログの `{camera_target_ns}` を、それぞれ `self._host_target_ns`、`{self._host_target_ns}` に変える。

#### 3.3 エラー処理

| 状況 | 動作 |
|---|---|
| 命令か読み取りが失敗した（`IC4Exception`） | 警告を出し、残りの回を続ける |
| 測っている間に PC の時計が戻り、往復が負になった | 警告を出してその回を捨て、残りの回を続ける。往復より小さい戻り（1 ms 未満）は見分けられない |
| 5 回とも失敗した、または捨てた | そのカメラを `could not read the clock` として、録画を始めない |
| 返事が遅れた回がある | 往復が短い別の回を使う。約 750 ms の遅れ 1 回につき、準備が約 0.75 秒延びる |
| 「ずれの大きさ + 誤差」が 1.0 ms を超えた（実際のずれ、または 5 回とも返事が遅い） | カメラの番号と、ずれ、誤差を出し、録画を始めない |

全カメラを調べてから、問題のあるカメラをまとめて表示する。録画を始めないときの後始末と画面のダイアログは、既存の `_set_error()`・`_abort_prepare()`（bug-017）のまま。

PC の時計と PTP の配信元の時計がずれた場合（例: bug-010 の約 4.29 秒の飛び）も、確認の時点でずれていれば、録画を始めない。

#### 3.4 変更しないもの

- `_wait_all_slaves()`: `Slave` になるのを待つ処理として残す
- `ui_multi_view.py`: 失敗したときのダイアログは既にある
- `chktimestat.py`: 同じ誤った計算をしているが、アプリからは使われない。本案件の対象外
- `dev/tutorials/10_csv_continuity/s10_rec4cams.py`: 参照用のサンプル
- 準備が遅れて開始予定時刻を過ぎた場合の扱い（`docs/requirements.md` 2.4「補正は行わない」）: 本案件の対象外
- 録画中に時計がずれていくことの監視: 本案件の対象外

#### 3.5 文書への反映（実装前に保存済み）

`docs/requirements.md` 2.3・2.4、`docs/feature_design.md` 3.1・4.1・5.1・7.2・9.1・12.2・付録 A、`docs/architecture.md`「オフセット計算」（「時計の確認と開始時刻」に改題）。

### 4. 影響範囲

- 全カメラの録画の開始がそろう。Raw・MP4・CSV の形式と、フレームの間隔は変わらない
- ターミナルの `delta_ms` の行がなくなり、`clock offset_ms` と `error_ms` の行になる
- **リグレッションのおそれ**: 時計が合っていないと、今まで始まっていた録画が始まらなくなる。意図した変更である
- feat-026 の秒数の表示は変わらない（`_start_monotonic` を決める行は変えない）

### 5. 確認方法

#### 5.1 自動テスト（`tests/test_recording_start_sync.py` を新しく作る）

カメラと IC4 のライブラリは使わない。偽の時計を 1 つ用意して `recording_controller.time.time_ns` を差し替える。偽のカメラは「本当のずれ・命令の届く時間・返事の時間」を持ち、`TIMESTAMP_LATCH` を受けると、偽の時計を届く時間だけ進めて時刻を覚え、さらに返事の時間だけ進める。`get_value_int` は `TIMESTAMP_LATCH_VALUE` なら覚えた時刻、それ以外は 640 を返す。特に書かなければ、届く時間 0.2 ms、返事 0.5 ms、ずれ 0 とする。`_calculate_and_schedule()` を呼んで調べる。

| # | 条件 | 期待する結果 |
|---|---|---|
| 1 | 8 台 | True。8 台の `ACTION_SCHEDULER_TIME` がすべて `_host_target_ns` と同じ |
| 2 | 8 台、5 台目の 1 回目の返事だけ 750 ms | 1 と同じ |
| 3 | 8 台、3 台目のずれが +5 ms | False。エラーに 3 台目の serial だけが入る。`ACTION_SCHEDULER_TIME` を 1 台にも設定しない |
| 4 | 8 台、3 台目のずれが −5 ms | 3 と同じ |
| 5 | 8 台とも、ずれが +37 秒 | False。エラーに 8 台の serial |
| 6 | 1 台、ずれ +0.5 ms（測った値は +0.35、誤差 0.35、合わせて 0.70） | True |
| 7 | 1 台、ずれ +1.2 ms（測った値は +1.05） | False |
| 7b | 2 台、ずれ +0.5 ms と −0.5 ms（どちらも「ずれ + 誤差」は 1.0 ms 以内になるよう、2 台目は届く 0.5・返事 0.2 ms） | True（カメラどうしの差 1.0 ms は許容する。上限は 2.0 ms） |
| 8 | 1 台、5 回とも返事が 750 ms | False。エラーに serial |
| 9 | 1 台、1 回目の `TIMESTAMP_LATCH` だけ `IC4Exception` | True |
| 9b | 1 台、ずれ +5 ms、1 回目の命令の間に PC の時計だけが 10 ms 戻る（カメラの時計は戻らない。以後、カメラは PC より 15 ms 進む） | False |
| 9c | 1 台、5 回とも命令の間に PC の時計だけが 10 ms 戻る | False。エラーに `could not read the clock` |
| 10 | 1 台、`TIMESTAMP_LATCH` が毎回 `IC4Exception` | False。エラーに `could not read the clock`。命令は 5 回 |

- `tests/test_recording_controller.py` と `tests/test_recording_abort.py` の `_make_grabber()` は、`get_value_int` が `TIMESTAMP_LATCH_VALUE` に対して `time.time_ns()` を返し、それ以外には今と同じ固定値を返すように変える
- 3.2 の (3)〜(5) を元に戻すと、1・2・3・4・5・7・8・10 のテストが失敗することを確かめる
- 全テストの出力を `tests/results/bug-018_test_result.txt` に保存する

#### 5.2 カメラを使う確認（Claude Code が実行。画面なし）

`experiments/check_start_sync.py` を作る。起動・カメラの選択・終了・CSV の判定の方法は `experiments/common-start/run_a.py` と同じだが、`RecordingController` は差し替えず、直したアプリのまま動かす。Start after 5 秒、Duration 3 秒、MP4、8 台とも 30 fps。引数で次の条件を選ぶ。

| 条件 | 回数 | 内容 |
|---|---|---|
| normal | 5 | そのまま録画する |
| delay | 3 | 5 台目のカメラへの 1 回目の `TIMESTAMP_LATCH` だけ、本物の命令が終わった後に 0.75 秒待ってから返す（`ic4.PropertyMap.set_value` を包む）。実際に起きた遅れの再現 |
| off | 1 | 05520126 の `PtpEnable` を False にし、時計の確認だけを見るため `_wait_all_slaves` を True を返す関数に差し替えて Start を押す。終わったら `PtpEnable` を True に戻し、120 秒以内に 8 台とも `Slave` になることを確かめる |

合格の条件:

1. normal・delay の全 8 回: 8 台の CSV の最初の行の時刻の差と、同じ番号のトリガーのフレームの時刻の差が、どちらも 1.0 ms 以内。各 CSV が 90 行以上
2. off: 録画が始まらず、エラーに 05520126 だけが出る。その後 8 台とも `Slave` に戻る
3. 終了コード 0。`Traceback`・`Error calling Python override`・`Library.init was not called`・コアダンプ・残った ffmpeg がない

1 台のカメラのフレームが 0 枚だった回（bug-015 の現象）は無効とし、記録してやり直す。無効が 2 回を超えたら中断してユーザーに報告する。

続けて、feat-026 のカメラの確認 6 回（同案件の `design.md` 9.2）をやり直す。

#### 5.3 本物の画面での確認（ユーザーが実行）

ふだんどおりに 1 回録画し、エラーが出ずに終わることを見る。feat-026 の確認（秒数が読めるか）を兼ねる。開始がそろったかは、保存されたファイルで Claude Code が確かめる。
