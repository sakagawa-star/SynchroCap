# 実験 criteria: enp7s0 の受信バッファ（rx ring）の設定は必要か、必要なら値はいくつか

- 案件: inv-003
- 作成日: 2026-12-16
- 改訂: 2026-12-17 パケットサイズの確かめ方を変更（2 章、4.3 の (g)、5.2 の 2・5・6、5.3、8 章の 1・13。`../../README.md` 決定事項の 2026-12-17 の行、`experiment_log.md`「パケットサイズが 9000 に変わる原因の確認」）
- 関連:
  - `../../README.md`「決定事項」（本文書の条件・測り方・判定線は、ここに記録した 2026-12-16 の決定に従う）、「調査メモ」（カメラから読んだ値、Technical Reference Manual の最大フレームレート、受信の取りこぼしのカウンタ、SynchroCap の Action Scheduler の設定）
  - `../../../bug-010-atlantic-phc-time-jump/experiments/fix-verification/experiment_log.md`「A の調査: 起動スクリプトの目的」（受信バッファを 4096 にする処理の経緯）
- 本文書は CLAUDE.md「実験・検証の進め方（予測→実行→照合）」に従う。Codex レビューで重要度「高・中」がゼロになり、ユーザーが承認してから実験に着手する（criteria lock）

## 1. 答える問い

カメラ 8 台が 1920 × 1200・BayerGR8・50 fps で同時に送り続けるとき:

- Q1: 受信バッファが既定の 2048 で、enp7s0 は受信パケットを取りこぼすか（受信バッファの設定は必要か）
- Q2: 取りこぼす場合、4096 と 8184 のどちらで取りこぼさなくなるか（必要なら値はいくつか）

### 用語

| 用語 | 意味 |
|---|---|
| 受信バッファ | enp7s0 の rx ring の大きさ。`ethtool -g enp7s0` の Current hardware settings の RX。既定 2048、最大 8184 |
| 回 | 1 つの受信バッファの値で、3600 秒取り込む 1 回 |
| 区切り | 2048・4096・8184 を 1 回ずつ、計 3 回測るまとまり（約 3 時間）。区切りを 1 つのフェーズとする（7 章） |
| 取りこぼしあり | その回の InDroppedDma の増分（取り込みの後の値 − 前の値）が 1 以上 |
| 期待フレーム数 | 50 × そのカメラの計数秒数（5.2 の 5〜6。8 台がそろった後の共通の区間）。計数秒数が 3600 秒ちょうどなら 180000 |
| 有効な回 | 4.3 の無効の条件のどれにも当たらない回 |

### 予想（判定基準ではない）

事前のデータが無いため、値の予想は立てない。値の予想は各区切りの直前に、前の区切りの実測を使って立てる（7 章）。参考の事実:

- 2026-12-16 の時点（受信バッファ 4096、2026-12-08 16:57:13 の起動から）で InDroppedDma は 0。ただし、この間にどれだけの負荷がかかったかは分からない
- 同じ時点で `/proc/net/snmp` の Udp RcvbufErrors は 109、InErrors は 109（いつ増えたかは分からない）

### 本実験の範囲

- 結論は「4 章の手順・2 章の条件で、受信バッファの値ごとに InDroppedDma が増えたか」に限る
- 録画（保存・エンコード）の負荷は含まない。SynchroCap は動かさない。保存やエンコードで CPU の負荷が増えたときの結果は、本実験からは言えない
- 受信バッファの値を PTP を止めずに適用する方法、ソケットの受信バッファ（`rmem`）は範囲外（`../../README.md`「範囲外」）

## 2. 実験の環境と固定する条件

### 環境

| 項目 | 値 |
|---|---|
| PC | aurora2。Intel Core Ultra 9 275HX（P コア 8 = CPU 0〜7、E コア 16）。カーネル 7.0.0-44-generic |
| NIC | StarTech TB310G2（AQC107）、enp7s0、10000Mb/s 全二重。ドライバ atlantic（bug-010 の DKMS パッチ版 `atlantic-ptpfix-7.0.0-44.44`） |
| L2SW | NETGEAR M4250-8G2XF-PoE+、ファームウェア 13.0.7.7。カメラは 1000BASE-T のポート 0/1〜0/8、PC は SFP+ のポート 0/9。全ポート `mtu 9412`・`ptp clock e2e-transparent` |
| カメラ | DFK 33GR0234 × 7（`05520125`、`05520126`、`05520128`、`05520129`、`41520554`、`41520556`、`41520557`）、DBK 33GR0234 × 1（`09620700`）。計 8 台 |
| GigE ドライバ | ic4-gentl-driver-gigevision 1.5.2.1108、Python の imagingcontrol4（SynchroCap の micromamba 環境） |
| PTP | ptp4l-gm（`/etc/ptp4l-gm.conf`、UDPv4、E2E、GM）、phc2sys-gm（`-f /etc/phc2sys-gm.conf`、`max_frequency 1000000`） |

### 固定する条件（回ごとに変えない）

| 項目 | 値 | 根拠 |
|---|---|---|
| 解像度 | 1920 × 1200 | `../../README.md` 決定事項「負荷の条件」 |
| ピクセル形式 | BayerGR8 | 同上 |
| AcquisitionFrameRate | 50 | 同上 |
| TriggerMode | Off（フリーラン） | 決定事項「取り込み方（上の行を変更）」 |
| 露光 | ExposureAuto Off、ExposureTime 10000 µs | 決定事項「測り方: カメラの設定」 |
| ゲイン | 変えない（2026-12-16 の時点は GainAuto Continuous） | 同上 |
| PTP | 有効のまま。ptp4l-gm・phc2sys-gm は動かしたまま | 決定事項「取り込み方（上の行を変更）」 |
| パケット再送 | 有効のまま（IC4 の既定） | 決定事項「測る値」 |
| GevSCPSPacketSize | スクリプトは書かない。IC4 の GigE ドライバがストリームの準備（`stream_setup`）のときにカメラに設定する値を使う。取り込み中に 9000 であることを確かめる（5.2 の 5・6） | 決定事項「固定する条件: パケットサイズ（変更）」（2026-12-17）。取り込みの前の値（2026-12-16 は 9012、2026-12-17 は 9000）は取り込みでは使われない（`experiment_log.md`「パケットサイズが 9000 に変わる原因の確認」） |
| DeviceLinkThroughputLimitMode | 変えない（2026-12-16 の時点は Off） | 本文書で置いた条件（8 章） |
| enp7s0 の MTU | 9126（変えない） | 本文書で置いた条件（8 章） |
| enp7s0 の送信側の ring（TX） | 変えない（2026-12-16 の時点は 4096） | 本文書で置いた条件（8 章） |
| enp7s0 の割り込みの CPU | 変えない（2026-12-16 の時点は IRQ 196〜205 すべて `smp_affinity_list` 0-7） | 本文書で置いた条件（8 章） |
| enp7s0 の GRO・LRO、割り込みの間引き | 変えない（2026-12-16 の時点は GRO on、LRO on、rx-usecs 112） | 本文書で置いた条件（8 章） |
| `net.core.rmem_max`・`rmem_default` | 26214400（`/etc/sysctl.conf`、変えない） | 範囲外（1 章） |
| 実験中に PC で動かすもの | ptp4l-gm、phc2sys-gm、本実験のスクリプトのみ。SynchroCap は動かさない | 本文書で置いた条件（8 章） |

各回の開始時に、スクリプトが上の値のうち PC とカメラから読めるもの（受信バッファの RX・TX、MTU、割り込みの CPU、カメラの設定）を結果のファイルに記録する（5 章）。

## 3. 設定の切り替え

受信バッファはスクリプトでは変えない（決定事項「測り方: 受信バッファの変え方」）。回と回の間に、人が次を行う:

1. `sudo ethtool -G enp7s0 rx {値}`（値は 2048・4096・8184 のどれか）
2. `ethtool -g enp7s0` の Current hardware settings の RX が {値} であることを確かめる
3. `journalctl -k` で enp7s0 の `link change old 0 new 10000` が出たこと、`journalctl -u ptp4l-gm` で `LISTENING to MASTER` が出たことを確かめる
4. 3 の後、スクリプトを起動する（全カメラの PTP Slave はスクリプトが確かめる。5 章の手順 (2)）

前の回と同じ値のときは 1〜3 を省く（4.1 の順番では起きない）。

## 4. 手順

### 4.1 区切りと順番

| 区切り | 1 回目 | 2 回目 | 3 回目 |
|---|---|---|---|
| 1 | 2048 | 4096 | 8184 |
| 2 | 4096 | 8184 | 2048 |
| 3 | 8184 | 2048 | 4096 |

どの値も、区切りの中の各位置（1〜3 回目）に 1 回ずつ来る（決定事項「区切りの中の順番」）。1 日に 1〜2 区切りずつ進める（決定事項「1 条件あたりの時間と回数」）。区切りの直前に予測を立てる（7 章）。

### 4.2 1 回の手順

1. 3 章の手順で受信バッファを {値} にする
2. スクリプトを `--expect-rx {値} --duration 3600` で起動する（5 章）
3. スクリプトの終了を待つ。結果のファイルを `results/` に保存する（スクリプトが行う。測り直しても前の試行のファイルは残る。5.1）
4. 4.3 で有効か無効かを判定し、`experiment_log.md` に記録する。無効なら同じ値でその回を測り直す。有効として判定に使う試行のファイル名を `experiment_log.md` に記録する

### 4.3 無効の条件

次のどれかに当たった回は判定に使わず、同じ値で測り直す（決定事項「合否の判定線: その回を無効にする条件」）:

- (a) 取り込み中に enp7s0 のリンクが切れた。`/sys/class/net/enp7s0/carrier_changes` の取り込みの前後の値が違えば「切れた」とする
- (b) 開始時に、8 台すべてが PtpStatus Slave でなかった（スクリプトは始めずに終わる）
- (c) どれか 1 台で、計数区間（8 台がそろった後の共通の区間。5.2 の 5〜6）の StreamDeliveredFrameCount + StreamPacketLossFrameCount + StreamLostFrameCount の増分が、そのカメラの期待フレーム数（50 × 計数秒数）の 99.9% 未満。計数秒数が 3600 秒ちょうどなら 179820 未満

加えて、次の場合もその回を無効とし測り直す（本文書で置いた条件。8 章）:

- (d) 開始時に `ethtool -g enp7s0` の RX が `--expect-rx` と違った（スクリプトは始めずに終わる）
- (e) 開始時に IC4 で見えるカメラが 2 章の 8 台と一致しない（スクリプトは始めずに終わる）
- (f) スクリプトが途中で異常終了した、またはカメラの設定を元に戻せなかった
- (g) 開始時に、2 章「固定する条件」の値のうちスクリプトが読めるもの（5.2 の 1・2・3 で確かめるもの）が、2 章の値と違った（スクリプトは始めずに終わる）。または、取り込み中に読んだ GevSCPSPacketSize（5.2 の 5・6）が、どれか 1 台・どちらかの時点で 9000 でなかった、または読めなかった（スクリプトは途中で止めずに最後まで測り、結果のファイルに理由を書く）
- (h) 判定に必要なカウンタ（5.2 の 7 に挙げるもの）が、前後のどちらかで読めなかった、または差が負になった。欠けた値を 0 として扱ってはならない

### 4.4 中止の条件

- 同じ値で、同じ無効の理由が 2 回続いたら、測り直さずに実験を止め、原因を調べる（CLAUDE.md「行き詰まり検出」）。調べた結果と再開の可否を `experiment_log.md` に記録し、ユーザーの承認を得てから再開する
- 取り込みの途中でカメラの映像が来なくなった（StreamDeliveredFrameCount が増えなくなった）場合も、(c) で無効になる。これが 2 回続いた場合も同じく止める

## 5. 測るためのスクリプトの仕様

決定事項「測り方」（カメラを動かすもの、スクリプトの流れ、カメラの設定、テスト）に従う。実装は Sonnet サブエージェントに任せる（`../../README.md`「進め方」の 4）。

### 5.1 置き場所と起動

- スクリプト: `tools/inv003_rx_ring_capture.py`
- 起動: `micromamba run -n SynchroCap python tools/inv003_rx_ring_capture.py --expect-rx {値} --duration 3600 --out docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/results --label {区切り}-{回}-{値}`
  - `--expect-rx`: 3 章で設定した受信バッファの値。必須
  - `--duration`: 取り込みの秒数。既定 3600
  - `--out`: 結果のファイルを置くディレクトリ
  - `--label`: 結果のファイル名に使う識別子（例: `1-1-2048`）
- 結果のファイル名は `{--label}-try{N}.json`。N は 1 から始め、`--out` に同じ `--label` のファイルが既にあれば、まだ使われていない最小の番号にする。既存のファイルは上書きしない（排他的な作成で開き、既にあれば次の番号にする）
- sudo を使わない。`ethtool -g`・`ethtool -S` は一般ユーザーで読める（2026-12-16 に確認）

### 5.2 流れ

決定事項「測り方: スクリプトの流れ」の (1)〜(9) を、次のとおり実装する:

1. `ethtool -g enp7s0` を読み、RX・TX の現在値を記録する。RX が `--expect-rx` と違えば、結果のファイルに理由（d）を書いて終わる。TX が 4096 でなければ理由（g）を書いて終わる
2. IC4 でカメラを列挙する。シリアル番号の集合が 2 章の 8 台と一致しなければ、理由（e）を書いて終わる。8 台を開き、PtpStatus、GevSCPSPacketSize、DeviceLinkThroughputLimitMode を読む。GevSCPSPacketSize は「開始時の値」として記録するだけで、判定には使わない（2 章）。1 台でも Slave でなければ理由（b）を、DeviceLinkThroughputLimitMode が Off でなければ理由（g）を書いて終わる（カメラの設定は変えていないので戻す処理は無い）
3. PC の固定条件を読み、2 章の値と比べる。違えば理由（g）を書いて終わる: MTU（`/sys/class/net/enp7s0/mtu` が 9126）、enp7s0 の割り込み（`/proc/interrupts` で enp7s0 を含む行の IRQ 番号ごとに `/proc/irq/{番号}/smp_affinity_list` が `0-7`）、GRO・LRO（`ethtool -k enp7s0` の generic-receive-offload と large-receive-offload が on）、割り込みの間引き（`ethtool -c enp7s0` の rx-usecs が 112）。続いて、取り込みの前のカウンタを読む: `ethtool -S enp7s0` の全項目、`/proc/net/softnet_stat`、`/proc/net/snmp` の Udp 行、`/sys/class/net/enp7s0/carrier_changes`
4. 8 台それぞれについて、次のプロパティの現在値を控えてから、2 章の値に設定する: Width、Height、PixelFormat、AcquisitionFrameRate、TriggerMode、ExposureAuto、ExposureTime。設定の順は、TriggerMode → PixelFormat → Width → Height → ExposureAuto → ExposureTime → AcquisitionFrameRate
5. 8 台の取り込みを 1 台ずつ開始する。各カメラに QueueSink を付け、届いたフレームはコールバックで取り出してすぐ捨てる（保存しない）。カメラごとに、取り込みの開始の処理から戻った直後の時刻を「開始時刻」として記録する。8 台目の開始時刻を T0 とする。T0 の直後に、1 台ずつ StreamDeliveredFrameCount、StreamPacketLossFrameCount、StreamResendRequestedPackets、StreamLostFrameCount の 4 つを読み、読み終えた直後の時刻を「区間の始まりの時刻」として記録する（区間の始まりの値）。続けて 1 台ずつ GevSCPSPacketSize を読み、「取り込み直後の値」として記録する。9000 でないか読めなければ理由（g）を書く（取り込みは続ける）。`time.monotonic()` で T0 + `--duration` 秒になるまで待つ。待つ間、60 秒ごとに各カメラの StreamDeliveredFrameCount を標準出力に出す（進み具合の確認用。判定には使わない）
6. T0 + `--duration` 秒になったら、1 台ずつ、StreamDeliveredFrameCount、StreamPacketLossFrameCount、StreamResendRequestedPackets、StreamLostFrameCount を読み、読み終えた直後の時刻を「読み取り時刻」として記録する。続けて 1 台ずつ GevSCPSPacketSize を読み、「区間の終わりの値」として記録する。9000 でないか読めなければ理由（g）を書く。8 台すべて読んでから、8 台の取り込みを止める。カメラごとの「計数秒数」は 読み取り時刻 − 区間の始まりの時刻 とし、4 つのカウンタの「区間の増分」は 6 で読んだ値 − 区間の始まりの値 とする（無効の条件 c に使うのは、そのうち StreamDeliveredFrameCount、StreamPacketLossFrameCount、StreamLostFrameCount の 3 つ）。計数区間はどのカメラでも 8 台すべてが取り込んでいる間に収まる。時刻はすべて `time.monotonic()` で測り、あわせて壁時計の時刻（ISO 8601、ローカル時刻）も記録する
7. 3 と同じカウンタを読み、前後の差を計算する。判定に必要なカウンタは次のとおりで、前後のどちらかで読めないか差が負なら理由（h）を書く: InDroppedDma、`carrier_changes`、softnet の dropped、Udp の RcvbufErrors・InErrors、各キューの AllocFails・SkbAllocFails、カメラごとの 4 つの IC4 のカウンタ（区間の始まりと 6 の、どちらかで読めないか、区間の増分が負の場合）。欠けた値を 0 で補わない
8. 4 で控えた値を、控えたときと逆の順で 8 台に設定し直し、カメラを閉じる。戻せなかったプロパティがあれば、結果のファイルに記録する（無効の条件 f）
9. 結果を `{--out}/{--label}-try{N}.json` に保存する（5.1）

8 台が同時に取り込んでいる時間は、T0 から T0 + `--duration` までの少なくとも `--duration` 秒になる。負荷の確認（無効の条件 c）は、8 台がそろった後の計数区間の増分だけで行うので、8 台がそろう前の期間のフレーム数は混ざらない。NIC とカーネルのカウンタ（判定に使う InDroppedDma を含む）は取り込みの前後で読むため、8 台がそろう前・止める途中の期間も含むが、その期間は負荷が 8 台分より軽いだけで、判定を甘くする方向には働かない。このため、開始と停止のずれに許容秒数は設けず、ずれ（開始時刻・区間の始まりの時刻・読み取り時刻それぞれの最大 − 最小）を記録する

途中で例外が起きた場合は、次の順で後始末をしてから終わる（正常に 6 まで進んだ場合も、8 の前に 8 台の取り込みが止まっていることを確かめる）:

1. 取り込みを開始したカメラすべてについて、取り込みとストリームを止める
2. 設定を変えたカメラすべてについて、8 のとおり控えた値に戻し、カメラを閉じる
3. 9 のとおり、それまでの結果を保存する

1 台の停止・設定の戻し・閉じる処理で例外が起きても、そのことを結果に記録して、残りのカメラの後始末と結果の保存を続ける。止められなかったカメラ・戻せなかったプロパティは、結果のファイルに記録する（無効の条件 f）。

### 5.3 結果のファイル（JSON）

| キー | 中身 |
|---|---|
| `label`、`try`、`expect_rx`、`duration_s` | 起動の引数と試行の番号 N |
| `t0`、`start_skew_s`、`window_start_skew_s`、`read_skew_s` | T0 の壁時計の時刻、開始時刻・区間の始まりの時刻・読み取り時刻のずれ（秒） |
| `ring` | `ethtool -g` の RX・TX の現在値 |
| `nic_conf` | MTU、割り込みごとの `smp_affinity_list`、GRO・LRO、rx-usecs |
| `cameras` | カメラごと: シリアル番号、控えた元の設定、設定した値、PtpStatus、GevSCPSPacketSize（開始時の値・取り込み直後の値・区間の終わりの値の 3 つ）、DeviceLinkThroughputLimitMode、開始時刻・区間の始まりの時刻・読み取り時刻（monotonic と壁時計）、計数秒数、期待フレーム数（50 × 計数秒数）、区間の始まりの 4 つの IC4 のカウンタの値、6 で読んだ 4 つの IC4 のカウンタ、区間の増分、戻せなかったプロパティ |
| `counters_before`、`counters_after`、`counters_diff` | `ethtool -S` の全項目、softnet の dropped（CPU ごとの 2 列目の合計）、Udp の全項目、`carrier_changes` |
| `counters_missing` | 前後の片方にしか無かった項目の名前 |
| `invalid` | 無効の理由（a〜f のうちスクリプトが判定できるもの。無ければ空）|
| `error` | 例外の内容（無ければ空） |

スクリプトは「取りこぼしあり」の判定はしない（判定は 6 章に従い人が行う）。無効の条件のうち (a) (b) (d) (e) (f) (g) (h) はスクリプトが判定して `invalid` に書く。(c) は `cameras` の値から人が判定する。

### 5.4 テスト

決定事項「測り方: テスト」に従う。カメラなしで動く次の関数を pytest で試す。テストは `tests/test_inv003_rx_ring_capture.py`、結果は `tests/results/inv-003_test_result.txt`（CLAUDE.md「テスト」）。

| 関数 | 入力 | 出力 | テストする場合 |
|---|---|---|---|
| `parse_ethtool_ring(text)` | `ethtool -g` の出力 | Current hardware settings の RX・TX（int） | 2026-12-16 の実際の出力（RX 4096、TX 4096） |
| `parse_ethtool_stats(text)` | `ethtool -S` の出力 | 項目名 → int の辞書 | 項目名に空白や `[`・`]` を含む行（例: `Queue[4] InPackets`） |
| `parse_softnet_dropped(text)` | `/proc/net/softnet_stat` の中身 | 全 CPU の 2 列目（16 進）の合計（int） | 複数行、2 列目が 0 でない行を含む |
| `parse_snmp_udp(text)` | `/proc/net/snmp` の中身 | Udp の項目名 → int の辞書 | 見出し行と値の行の対応 |
| `diff_counters(before, after)` | 2 つの辞書 | 項目ごとの差（after − before）と、片方にしか無い項目の名前の一覧 | 片方にしか無い項目（差に含めず、別に列挙する）、差が負の項目 |
| `parse_ethtool_features(text)` | `ethtool -k` の出力 | 項目名 → on/off の辞書 | `generic-receive-offload: on`、`[fixed]` の付いた行 |
| `parse_ethtool_coalesce(text)` | `ethtool -c` の出力 | rx-usecs（int） | 2026-12-16 の実際の出力（rx-usecs 112、`n/a` の行を含む） |
| `check_required(diff, missing, required)` | 差の辞書、片方にしか無い項目の一覧、必須の項目名の一覧 | 必須の項目が欠けているか差が負なら、その項目名の一覧（無ければ空） | 必須の項目が欠けた場合、差が負の場合、0 の場合（0 は問題なし） |

## 6. 判定基準

決定事項「合否の判定線（骨組み）」「許容の幅」「カーネル層で落ちた場合」に従う。各値について有効な回が 3 回そろってから判定する。

### 回ごとの判定

- 取りこぼしあり: `counters_diff` の InDroppedDma が 1 以上
- 取りこぼしなし: InDroppedDma が 0
- 許容の幅は設けない

### 値ごとのまとめ

各値について、有効な 3 回のうち 1 回以上で取りこぼしありなら「あり」、3 回すべてで取りこぼしなしなら「なし」とする。

### 結論

決定事項「合否の判定線（骨組み）」と「逆転した結果の扱い」に従う。2048・4096・8184 の「あり／なし」の組み合わせ 8 通りを、次の 5 つの結論のどれか 1 つに割り当てる。

| 2048 | 4096 | 8184 | 結論 |
|---|---|---|---|
| なし | なし | なし | 不要 |
| あり | なし | なし | 必要、値は 4096 |
| あり | あり | なし | 必要、値は 8184 |
| あり | あり | あり | 受信バッファでは解決しない |
| それ以外（小さい値が「なし」で、それより大きい値が「あり」の組み合わせ: なし・なし・あり、なし・あり・なし、なし・あり・あり、あり・なし・あり） | | | 判定不能。受信バッファの大きさで説明できない取りこぼしがあるため、原因を調べてから扱いを決める |

### 判定に使わず記録するもの

- StreamPacketLossFrameCount、StreamResendRequestedPackets、StreamLostFrameCount（カメラごと）
- softnet の dropped、Udp の RcvbufErrors・InErrors の増分。増えた回があれば、結論に「別の層（カーネル）で落ちた」と書き、別の問題として報告する。受信バッファの判定は変えない
- 各キューの AllocFails・SkbAllocFails の増分

## 7. 直前予測と照合

### 直前予測

各区切りの直前に、次を `experiment_log.md` に数値で書いてから始める。値は前の区切りまでの実測を使って立てる（区切り 1 は事前のデータが無いため、根拠と一緒に立てる）。

| 項目 | 予測の書き方 |
|---|---|
| 受信バッファの値ごとの InDroppedDma の増分 | 0 か、1 以上ならおよその件数 |
| カメラごとの StreamDeliveredFrameCount | 件数（期待フレーム数との差） |
| カメラごとの StreamResendRequestedPackets | 0 か、およその件数 |
| softnet の dropped、Udp の RcvbufErrors の増分 | 0 か、およその件数 |
| 無効になる回の有無 | 有無と理由 |

### 照合

各回の終了後に、予測と実測を `experiment_log.md` に並べて書く。予測と実測が食い違った場合は、原因を調べて記録してから次の回に進む（CLAUDE.md「実験・検証の進め方」3）。

## 8. 本文書で置いた条件（決定事項に無く、本文書を書くときに置いたもの）

2026-12-16 までの決定事項に無く、本文書で置いたもの。レビューとユーザーの承認の対象:

1. 固定する条件のうち、DeviceLinkThroughputLimitMode、MTU、TX の ring、割り込みの CPU、GRO・LRO・rx-usecs を「変えない」とし、開始時の値を記録すること
2. 実験中に PC で動かすものを ptp4l-gm、phc2sys-gm、本実験のスクリプトに限ること
3. リンク断の検出に `carrier_changes` を使うこと（無効の条件 a）
4. 無効の条件 (d) (e) (f) を加えたこと
5. 中止の条件（4.4）
6. スクリプトの名前 `tools/inv003_rx_ring_capture.py`、引数、カメラの設定の順、60 秒ごとの進み具合の表示、結果のファイルの形式
7. 無効の条件 (g)（固定条件の不一致）と (h)（必須カウンタの欠け・負の差）、結果のファイル名の試行番号と上書きの禁止、期待フレーム数を 8 台がそろった後の共通の区間（計数区間）について 50 × 計数秒数とし、フレームのカウンタもその区間の増分で比べること（codex-01 の指摘 2〜5、codex-02 の指摘 1 への対応）
8. 実験の後に受信バッファを 4096 に戻すこと（9 章）
9. 開始と停止のずれに許容秒数を設けず、ずれ（開始時刻・区間の始まりの時刻・読み取り時刻それぞれの最大 − 最小）を記録するだけにすること（5.2 の末尾。codex-01 の指摘 2、codex-02 の指摘 1 への対応）
10. 区間の始まりで IC4 の 4 つのカウンタ（StreamResendRequestedPackets を含む）を読み、4 つとも区間の増分を計算すること（5.2 の 5〜7。codex-04 の指摘 1 への対応）
11. 異常時の後始末の順番（開始したカメラすべての取り込み・ストリームを止める → 設定を戻して閉じる → 結果を保存する）と、1 台で失敗しても残りの後始末と保存を続けること（5.2 の末尾。codex-04 の指摘 2 への対応）
12. 結論が「判定不能」の場合、原因を調べ、扱いを決めてユーザーの承認を得るまで、Status を Closed にせず完了の処理（BACKLOG・CHANGELOG）も行わないこと（9 章。codex-02 の指摘 2 への対応）
13. （2026-12-17 追加）取り込み中の GevSCPSPacketSize を確かめる値を 9000 とすること（2 章、5.2 の 5・6）。9000 は 2026-12-17 の確認でドライバが使った値で、ドライバがこの値をどう決めるかは確かめていない。9000 以外が出た回は無効とし、原因を調べる

## 9. 実験の後の扱い

- 結論を `../../README.md` に書き、Status を Closed にする（`../../README.md`「進め方」の 6）。ただし結論が「判定不能」の場合は、原因を調べ、扱いを決めてユーザーの承認を得るまで、Status を Closed にせず完了の処理（BACKLOG・CHANGELOG）も行わない
- 実験の後、受信バッファを 4096 に戻す（実験の前の値。起動スクリプトが今も 4096 にするため）。起動スクリプト `~/bin/start_camera_aurora2.sh` の受信バッファの行をどうするかは、本案件の結論を受けて別に決める
