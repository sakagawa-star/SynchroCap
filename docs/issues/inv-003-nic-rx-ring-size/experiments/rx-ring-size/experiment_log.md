# 実験ログ: rx-ring-size

- 案件: inv-003
- criteria: `criteria.md`

## criteria lock（2026-12-16）

- Codex レビュー codex-01〜07 で重要度「高・中」ゼロに収束（codex-04・05 は `/new` 後の全文ゲート、codex-06・07 は 8 章の更新の確認）
- 2026-12-16、ユーザーが criteria.md（8 章「本文書で置いた条件」の 12 項目を含む）を承認。以後、criteria.md を変える場合は改めてレビューと承認を経る
- 次: 測るためのスクリプト `tools/inv003_rx_ring_capture.py` とテストを Sonnet サブエージェントで実装（`../../README.md`「進め方」の 4）

## 実装（2026-12-16）

- Sonnet サブエージェントが `tools/inv003_rx_ring_capture.py`（728 行）と `tests/test_inv003_rx_ring_capture.py`（26 件）を作成。カメラには接続せず、スクリプトは実機で実行していない
- pytest 全件: 184 passed、1 skipped（既存）、failed 0。出力は `tests/results/inv-003_test_result.txt`
- `--help` は正常終了。読み取り専用のコマンドで `read_nic_conf()`・`check_nic_conf()`（不一致なし）・`collect_counters()`（233 項目）を確認（サブエージェントの報告）
- IC4 のストリームのカウンタの読み先: 実装は `grabber.driver_property_map`。2026-12-16 にカメラ 1 台を開いて読むだけで確認し、StreamDeliveredFrameCount・StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets がいずれも PropInteger として読めた（取り込み前で値は 0）。StreamPacketResendEnable は True（再送は有効、既定のまま）
- criteria に定めが無く、実装で置いたもの: `--out` の既定 `.`、`--label` の既定 `run`（実験では両方を必ず指定する）、取り込みの開始に `DEFER_ACQUISITION_START` を使うこと、QueueSink のバッファ数 500（`recording_controller.py` と同じ）、終了コード（無効なし 0、無効あり 1、保存失敗 2）、保存に失敗したときに結果の JSON を標準エラーに出すこと、`cameras` の補助のキー（`stop_failed`、`errors`、`settings_touched`）

## 区切り 1（2048 → 4096 → 8184）

### 直前予測（2026-12-16、区切り 1 の開始前に記録）

#### 根拠

- 負荷: 1 フレーム 2304000 B × 50 fps × 8 台 = 921.6 MB/s（画像データのみ、約 7.37 Gbps）
- パケット数: GevSCPSPacketSize 9012 B のうち GVSP・UDP・IP のヘッダを 36 B と仮定すると、1 パケットの画像データは 8976 B、1 フレーム約 257 パケット。8 台 × 50 fps × 257 ≈ 102800 パケット/秒（ヘッダの大きさは確かめていない）
- 受信バッファ 1 枠あたりの大きさ: atlantic は 1 つの記述子（ring の 1 枠）に 2048 B まで入れる（`aq_cfg.h:34` `AQ_CFG_RX_FRAME_MAX (2U * 1024U)`、XDP 無しの場合 `aq_ring.c:187`）。約 9030 B のフレームは 5 枠を使うので、約 514000 枠/秒を消費する（推定）
- したがって、受信の処理が止まったときに受信バッファがあふれるまでの時間は、2048 で約 4.0 ms、4096 で約 8.0 ms、8184 で約 15.9 ms（推定）
- 2026-12-16 の時点で、カメラのパケットはほぼ 1 つのキュー（Queue[4]）に集まっていた。受信の処理は実質 1 つの CPU が行う
- 受信バッファ 4096 のこの起動（2026-12-08 から）で InDroppedDma は 0。ただし、その間の負荷は分からない（8 台・50 fps の負荷がかかったことは無い）
- 割り込みの間引きは 112 µs（rx-usecs）。普段の受信の処理の間隔はこれと同程度で、数 ms 止まるのは他の処理に CPU を取られたときに限られると考える（推定）

#### 予測

| 項目 | 2048 | 4096 | 8184 |
|---|---|---|---|
| InDroppedDma の増分 | 0（確信は低い。1 以上なら数百件以下） | 0 | 0 |
| カメラごとの区間の StreamDeliveredFrameCount | 期待フレーム数の 99.9% 以上（3600 秒なら 179820 以上）、8 台とも | 同左 | 同左 |
| カメラごとの区間の StreamResendRequestedPackets | 0（InDroppedDma が 1 以上なら、それと同程度の件数） | 0 | 0 |
| softnet の dropped、Udp の RcvbufErrors の増分 | 0 | 0 | 0 |
| 無効になる回 | 無し（起こりうるのは `05520125` の映像が止まる (c)） | 無し | 無し |

### 1 回目（2048）の準備（2026-12-16）

- ユーザーが `sudo ethtool -G enp7s0 rx 2048` を実行。17:03:03 リンク断、17:03:09 リンク復帰（`journalctl -k`）
- ptp4l: 17:03:09 に PHC が作り直され `/dev/ptp0` に切り替え、FAULTY → LISTENING、LISTENING → MASTER（ptp4l の時刻 691563.072、約 17:03:17）
- phc2sys: PHC の作り直しで終了し、systemd が 17:03:08 に再起動（NRestarts 1、新しい PID 825918）。17:03 台のうちに s2（オフセット −117 ns、+3 ns）
- `ethtool -g`: RX 2048、TX 4096。rx-usecs 112、GRO・LRO on、IRQ 196〜205 は 0-7（変わっていない）
- 試行 1（`results/1-1-2048-try1.json`）: 無効 (b)。`05520126` の PtpStatus が Uncalibrated で、スクリプトは取り込みを始めずに終了（カメラの設定は変えていない）。原因: リンク復帰（17:03:09）から約 30 秒で起動した。ptp4l の MASTER 復帰だけを確かめ、カメラの Slave 復帰を待たなかった
- 待ち: PtpStatus を 10 秒ごとに読む（読み取りのみ）。`05520126` は 17:04:06 まで Uncalibrated、17:04:16 に 8 台すべて Slave。以後の回は、受信バッファを変えた後、8 台すべての Slave を読んで確かめてから起動する

### 1 回目（2048）の結果: `results/1-1-2048-try2.json`（2026-12-16 17:04:25〜18:04 頃）

- 有効（invalid なし、error なし、counters_missing なし、設定はすべて戻った）。ring RX 2048 / TX 4096。T0 17:04:25.003、8 台の開始のずれ 0.681 s、区間の開始の読みのずれ 0.0001 s、終わりの読みのずれ 0.0003 s
- 判定: InDroppedDma の増分 0 → **取りこぼしなし**

| 項目 | 予測 | 実測 | 照合 |
|---|---|---|---|
| InDroppedDma の増分 | 0（確信は低い） | 0 | 一致 |
| 区間の StreamDeliveredFrameCount | 8 台とも 179820 以上 | 180290〜180293（期待 180000 に対し +0.16%） | 一致 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 0 | 8 台とも 0 | 一致 |
| AllocFails・SkbAllocFails（全キュー） | （予測の枠外） | 0 | — |
| softnet の dropped | 0 | 0 | 一致 |
| Udp の RcvbufErrors・InErrors | 0 | 42・42 | **乖離** |
| 無効になる回 | 無し | 無し（試行 1 は準備の誤りで無効、上に記録） | 一致 |

- 乖離 1（Udp RcvbufErrors 42）: カメラ 8 台のストリームの 4 つのカウンタはどれも 0 で、カメラの画像の受信は欠けていない。42 件は別の UDP の受信のソケットである可能性があるが、どのソケットかは確かめていない（未確認）。criteria の 6 章のとおり、カーネル側の取りこぼしは受信バッファの判定を変えず、別に報告する
- 乖離 2（予測の前提）: 予測の根拠に「カメラのパケットはほぼ Queue[4] に集まる」と書いたが、実測では Queue[0]・[3] に各約 9380 万、Queue[1]・[4]・[6]・[7] に各約 4700 万で、6 つのキューに分かれていた（8 台の送り元が RSS で分散したと考える。推定）。受信の処理が 1 つの CPU に集まるという前提は誤り。判定の項目には影響しない
- StreamDeliveredFrameCount が期待より +0.16% 多い: 8 台ともほぼ同じ量なので、カメラの実際のフレームレートが 50 fps より少し高い（約 50.08 fps）と考える（推定、未確認）
- 乖離 1 の確認（18:06 頃、読み取りのみ）: `/proc/net/udp` で drops が 0 でないソケットは 1 つだけで、ローカルの 0.0.0.0:4000（0x0FA0）、uid 122（`nx`、NoMachine のユーザー）、drops 158。この起動の RcvbufErrors は区間の前に 109 あったので、増分の 42 を含めてこのソケットで説明できる（109 + 42 = 151、その後の増加を含めて 158）。カメラの画像の受信のソケットではない
  - 18:06 の `/proc/net/snmp` の Udp RcvbufErrors は 158 で、上のソケットの drops 158 と等しい。この起動の Udp RcvbufErrors はすべてこのソケット

### 2 回目（4096）の直前予測（2026-12-16 18:07、1 回目の実測を使って記録）

- 根拠: 2048 で 3600 秒、InDroppedDma 0。受信バッファを大きくして取りこぼしが増える理由は無い。パケットは 6 つのキューに分かれる（1 回目の実測）
- Udp RcvbufErrors は NoMachine のソケット（0.0.0.0:4000）で増える。1 回目と同程度と見る

| 項目 | 4096 |
|---|---|
| InDroppedDma の増分 | 0 |
| 区間の StreamDeliveredFrameCount | 8 台とも 180280〜180300 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 8 台とも 0 |
| AllocFails・SkbAllocFails・softnet の dropped | 0 |
| Udp の RcvbufErrors の増分 | 20〜80（すべて NoMachine の 0.0.0.0:4000） |
| 無効になる回 | 無し |

### 2 回目（4096）の準備（2026-12-17）

- ユーザーが `sudo ethtool -G enp7s0 rx 4096` を実行。09:37:32 リンク断、09:37:37 リンク復帰。`ethtool -g`: RX 4096、TX 4096。rx-usecs 112、GRO・LRO on、IRQ は 0-7（変わっていない）
- ptp4l: 09:37:37 に `/dev/ptp1` に切り替え（PHC が作り直された）、LISTENING。09:37:40 に foreign master として `000748.fffe.14c0fe`（05520126）と `000748.fffe.14c0fd`（05520125）を記録。09:37:44 に LISTENING → MASTER。2048 への切り替え（2026-12-16）では foreign master の記録は無かった
- phc2sys: systemd が再起動（NRestarts 2）。09:37:48 に s1（オフセット 525197 ns）、09:37:53 に s2
- カメラ: `05520125` は 09:38:34 まで Uncalibrated、09:38:44 に 8 台すべて Slave（10 秒ごとに読み取りのみ）
- 試行 1（`results/1-2-4096-try1.json`、09:38:5x）: 無効 (g)。8 台すべての GevSCPSPacketSize が 9000（2026-12-16 17:04 の `1-1-2048-try2` の開始時は 8 台とも 9012）。スクリプトは取り込みを始めずに終了（カメラの設定は変えていない）
- 確認（読み取りのみ、09:40 頃）: 8 台とも ExposureAuto Continuous、GainAuto Continuous、AcquisitionFrameRate 15、TriggerMode Off、BayerGR8、DeviceLinkThroughputLimitMode Off（`1-1-2048-try2` が戻した値と同じ）。PC の MTU は 9126 のまま。`src/` と `tools/` に GevSCPSPacketSize を書くコードは無い（inv003 のスクリプトは読むだけ）。PC は 2026-12-08 16:57 から起動したまま。9012 から 9000 に変わった原因は未確認
- L2SW の `show logging buffered`（ユーザーが 2026-12-17 に貼った）: L2SW の時計はずれている。0/9 の Link Down「Dec 3 09:08:56」と「Dec 4 01:43:25」の間隔（16:34:29）は、PC の 2048・4096 への切り替えのリンク断（2026-12-16 17:03:03、2026-12-17 09:37:32）の間隔と一致するので、この 2 件が受信バッファの切り替えに当たる。最後の起動（ファームウェア更新、「Dec 3 07:25:04」）の後に記録された出来事は、0/8 の PoE power up と Link Up（8 台目のカメラの接続）、0/9 の Link Down・Up 2 回、admin のログイン 2 回だけ。カメラのポート 0/1〜0/8 の Link Down や PoE の電源断は無い。したがって、カメラの電源が切れてパケットサイズが戻ったという推定は誤り
- IC4 の `driver_property_map`（05520129 で読み取りのみ）に、パケットサイズを自動で決めるプロパティは無い。9012 から 9000 に変わった原因は未確認のまま
- ユーザーの承認（「いいよ、9012に書き戻して4096をやり直して」）を受けて、09:50:15 に 8 台の GevSCPSPacketSize を 9000 → 9012 に書き戻した（このプロパティのみ。書いた後に読んで 8 台とも 9012、PtpStatus Slave、DeviceLinkThroughputLimitMode Off）。続けて試行 2 を起動
- 試行 2（`results/1-2-4096-try2.json`）: 09:50 台に開始し、取り込みは始まった（120 秒の時点で 8 台とも約 6020〜6040 フレーム）。ユーザーから受信バッファの設定をやり直すと言われ、私が 09:53:04 にスクリプトへ SIGINT を送って止めた → 無効 (f)（KeyboardInterrupt）。後始末は正常（8 台とも unrestored・stop_failed・errors なし）
- ユーザーの `sudo ethtool -G enp7s0 rx 4096` は 09:52:53 に実行された（`journalctl` の sudo の記録）。値が今と同じ 4096 なので、リンク断は起きなかった（`journalctl -k` に 09:50 以降の link change なし、carrier_changes 33）。同じ値の指定は何も変えない

### パケットサイズが 9000 に変わる原因の確認（2026-12-17、ユーザー承認「いいよ、その手順で確かめて」）

- 問い: カメラの GevSCPSPacketSize を 9012 から 9000 に変えているのは何で、いつか
- 読み取りで分かっていたこと: IC4 の GigE ドライバ `libic4-gentl-gev.cti` に `StreamChannel, testing packet size of s={}, min={}, max={}` と `DeviceStreamChannelNegotiatePacketSize`（「カメラ・ホスト・経路を考えて最適なパケットサイズを決める」）の文字列がある。いつ走るかはドライバの説明書に無い
- 仮説: H1 IC4 のドライバがストリームの準備で決め直す / H2 ツールの止め方・閉じ方 / H3 取り込みと無関係
- 手順: 05520129 の 1 台。ツールと同じ呼び出し（QueueSink、BayerGR8、`stream_setup(DEFER_ACQUISITION_START)`、バッファ 500、`acquisition_start`）。カメラのほかの設定は今のまま（15 fps など）。ドライバのログを `IC4_GENTL_GEV_DEBUG=1` で出す。読む時点: (1) 開いた直後 (2) 9012 を書いた後 (3) stream_setup 後 (4) acquisition_start の 2 秒後 (5) acquisition_stop 後 (6) stream_stop 後 (7) 閉じて開き直した後
- 予測（H1）: (1) 9000、(2) 9012、(3)〜(7) 9000。ドライバのログに packet size を試す記録が出る
- 実行（09:58:15〜18）と照合: (1) 9000、(2) 9012、(3) 9000、(4) 9000（2 秒で 26 フレーム）、(5) 9000、(6) 9000、(7) 9000。予測と全点一致 → **H1**
- ドライバのログ（`IC4_GENTL_GEV_DEBUG=1`）: stream_setup の時に `Opening StreamChannel chn_idx=0 local_endpoint=10.10.10.101:49152 remote_endpoint=10.10.10.4:3956 max_pckt_size=9000 payload_size=2304000`。stream_stop の時に `Closing StreamChannel chn_idx=0`。「testing packet size」の記録は info の段階では出なかった。9000 という値をドライバがどう決めるか（固定の上限か、MTU などから求めるか）は未確認
- 結論: IC4 で取り込むと、ストリームの準備の時点でカメラのパケットサイズは 9000 になる（ツールのコードが原因ではない）。SynchroCap の録画も同じ呼び出しなので、9000 で取り込んでいると考える（SynchroCap では確かめていない）。`1-1-2048-try2` も開始時の読み取りは 9012 だが、取り込みは 9000 で行われたと考える。criteria の「GevSCPSPacketSize 9012 で固定、開始時に確かめる」は前提が誤り。05520129 は 9000 のまま（書き戻していない）
- ユーザーの決定（「いいよ、1は受け入れる、2はイで決めて」）: (1) criteria の直し方（パケットサイズは開始時は記録だけ、取り込み中の区間の始まりと終わりに 9000 を確かめる）を受け入れる (2) `1-1-2048-try2` は無効とし、区切り 1 を 2048 からやり直す。criteria.md・README を直した。Codex のレビュー、ユーザーの承認、スクリプトの修正の後に再開する
- Codex レビュー: codex-08（改訂の反復、高 0・中 0）、codex-09（`/new` 後の全文ゲート、高 0・中 0）。ユーザーの承認待ち
- ユーザーが改訂を承認（「ok, GO!」、2026-12-17）。スクリプトの修正を Sonnet サブエージェントに任せる

## スクリプトの修正（2026-12-17、criteria の改訂に合わせて）

- Sonnet サブエージェントが `tools/inv003_rx_ring_capture.py` を修正。カメラには接続していない
  - `EXPECTED_PACKET_SIZE` を 9000 に変更。開始時の GevSCPSPacketSize は `packet_size_start` に記録するだけ（判定から外した）
  - 区間の始まりの時刻の記録の後に 8 台の GevSCPSPacketSize を読み `packet_size_window_start` に、読み取り時刻の記録の後に読み `packet_size_window_end` に記録。9000 でないか読めなければ invalid に (g) を加え、取り込みは続ける（`read_packet_size`、`packet_size_reason` を追加）
  - JSON の `cameras` の `packet_size` は `packet_size_start` に改名
- テスト: `TestPacketSizeReason` 3 件を追加。全件 187 passed、1 skipped（既存）。`tests/results/inv-003_test_result.txt`
- 私がコードを読んで確認: パケットサイズの読み取りは、区間の始まりの時刻・読み取り時刻の記録の後で、計数秒数に入らない

## 区切り 1 のやり直し（2048 → 4096 → 8184）

### 直前予測（2026-12-17、`1-1-2048-try2`（無効扱い、取り込み自体は 3600 秒完走）の実測を使って記録）

- 根拠: `1-1-2048-try2` で InDroppedDma 0、IC4 のカウンタの欠けなし、StreamDeliveredFrameCount 180290〜180293。Udp RcvbufErrors は NoMachine の 0.0.0.0:4000 で 3600 秒に 42 件。パケットサイズは 2026-12-17 の確認で、`stream_setup` の後 9000

| 項目 | 2048 | 4096 | 8184 |
|---|---|---|---|
| InDroppedDma の増分 | 0 | 0 | 0 |
| 区間の StreamDeliveredFrameCount | 8 台とも 180280〜180300 | 同左 | 同左 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 8 台とも 0 | 同左 | 同左 |
| AllocFails・SkbAllocFails・softnet の dropped | 0 | 0 | 0 |
| Udp の RcvbufErrors の増分 | 20〜80（すべて NoMachine の 0.0.0.0:4000） | 同左 | 同左 |
| 取り込み直後・区間の終わりの GevSCPSPacketSize | 8 台とも 9000 | 同左 | 同左 |
| 無効になる回 | 無し | 無し | 無し |

### 1 回目（2048）の準備（2026-12-17）

- ユーザーが `sudo ethtool -G enp7s0 rx 2048` を実行。11:04:54 リンク断、11:05:00 リンク復帰。RX 2048、TX 4096。phc2sys は systemd が再起動（NRestarts 3）
- ptp4l: 11:05:03 に foreign master `000748.fffe.14c0fd`（05520125）を記録、11:05:07 に LISTENING → MASTER。11:05:16 に phc2sys s2
- カメラ（10 秒ごとに読み取りのみ）: 11:05:05 に `05520125` が PtpStatus **Master**、他の 7 台は Uncalibrated。11:05:16 に 7 台 Slave、`05520125` は Uncalibrated。11:06:07 に 8 台すべて Slave。PC のリンク断の間に `05520125` が master になったと考える（4096 への切り替えの時も `05520125` が foreign master として記録されている）

### 1 回目（2048）の結果 `1-1-2048-try3`（2026-12-17）

- 結果のファイル: `results/1-1-2048-try3.json`。T0 11:06:15.863、区間 3600.0003 秒、読み取り 12:06:15.863。`invalid` 空、`error` 空、`counters_missing` 空
- 開始の時刻のずれ 0.504 秒、区間の始まりのずれ 0.00017 秒、読み取りのずれ 0.00012 秒
- 8 台とも PtpStatus Slave、`unrestored`・`stop_failed`・`errors` 空
- 終了後、標準エラーに `Sink.__del__` の `RuntimeError: Library.init was not called` が 25 行。`saved:` の行の後（結果の保存後）に出ている。`1-1-2048-try2`・`1-2-4096-try2` の出力にも同じく 25 行あり、今回だけのものではない

| 項目 | 予測 | 実測 | 照合 |
|---|---|---|---|
| InDroppedDma の増分 | 0 | 0 | 一致 |
| 区間の StreamDeliveredFrameCount | 8 台とも 180280〜180300 | 180290〜180293（05520125 180293、05520126 180293、05520128 180292、05520129 180292、09620700 180293、41520554 180292、41520556 180292、41520557 180290） | 一致 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 8 台とも 0 | 8 台とも 0 | 一致 |
| AllocFails・SkbAllocFails・softnet の dropped | 0 | 0 | 一致 |
| Udp の RcvbufErrors の増分 | 20〜80（NoMachine） | **0**（InErrors も 0） | 乖離（下記） |
| 取り込み直後・区間の終わりの GevSCPSPacketSize | 8 台とも 9000 | 8 台とも 9000（開始時の `packet_size_start` も 8 台とも 9000） | 一致 |
| 無効になる回 | 無し | 無し | 一致 |

- Udp の RcvbufErrors の乖離: 区間の前後とも 218 で増分 0。`/proc/net/udp` で drops があるのは NoMachine の 0.0.0.0:4000（uid 122）の 218 だけで、カウンタの総数と一致する。予測は `1-1-2048-try2` の区間に NoMachine が 42 件落としたことから立てたが、今回は区間中に NoMachine の取りこぼしが起きなかった。判定に使う値ではなく、カメラの受信とは別のソケット
- そのほかの記録（判定には使わない）: SndbufErrors の増分 76。carrier_changes の増分 0
- キューの分かれ方（判定には使わない）: Queue[1] 93,757,827、Queue[2] 93,847,626、Queue[0] 46,928,636、Queue[3] 46,883,712、Queue[4] 47,100,814、Queue[6] 46,935,351、Queue[5] 16,848、Queue[7] 43,419。`1-1-2048-try2` では約 9,380 万が Queue[0] と Queue[3] だった。リング変更でリンクを張り直したことで、カメラの流れがどのキューに入るかが変わったと考える（確かめていない）
- 判定（criteria 4.3・6 章に従う）: 2048 の 1 回目は有効、取りこぼし無し

### 2 回目（4096）の準備（2026-12-17）

- ユーザーが `sudo ethtool -G enp7s0 rx 4096` を実行。12:14:02 リンク断（ptp4l は直前に `timed out while polling for tx timestamp` → `send sync failed` → MASTER to FAULTY を記録）。12:14:08 FAULTY → LISTENING。RX 4096。carrier_changes 36。phc2sys は systemd が再起動（NRestarts 4）
- ptp4l: 12:14:11 に foreign master `000748.fffe.14c0fe`（05520126）と `000748.fffe.14c0fd`（05520125）を記録、12:14:15 に LISTENING → MASTER。12:15:19 に phc2sys（pid 904557）s2
- カメラ（10 秒ごとに読み取りのみ。`ptp_wait.py`、スクラッチ）: 12:14:17 に `05520125` が PtpStatus **Master**、他の 7 台は Slave。12:14:27〜12:15:07 は `05520125` が Uncalibrated。12:15:17 に 8 台すべて Slave

### 2 回目（4096）の結果 `1-2-4096-try3`（2026-12-17）

- 結果のファイル: `results/1-2-4096-try3.json`（try 番号はスクリプトが既存の `1-2-4096-try1`・`try2`（無効）に続けて付けた）。T0 12:15:23.660、区間 3600.0005〜3600.0008 秒。リング RX 4096。`invalid` 空、`error` 空、`counters_missing` 空
- 開始の時刻のずれ 0.487 秒、区間の始まりのずれ 0.00009 秒、読み取りのずれ 0.00041 秒
- 8 台とも PtpStatus Slave、`unrestored`・`stop_failed`・`errors` 空
- 終了後の `Sink.__del__` の `RuntimeError: Library.init was not called` は 25 行（`saved:` の後。2048 の回と同じ）

| 項目 | 予測 | 実測 | 照合 |
|---|---|---|---|
| InDroppedDma の増分 | 0 | 0 | 一致 |
| 区間の StreamDeliveredFrameCount | 8 台とも 180280〜180300 | 180290〜180293（05520125 180292、05520126 180293、05520128 180292、05520129 180293、09620700 180293、41520554 180292、41520556 180292、41520557 180290） | 一致 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 8 台とも 0 | 8 台とも 0 | 一致 |
| AllocFails・SkbAllocFails・softnet の dropped | 0 | 0 | 一致 |
| Udp の RcvbufErrors の増分 | 20〜80（NoMachine） | **0**（前後とも 218） | 乖離（2048 の回と同じ。NoMachine が区間中に落とさなかった） |
| 取り込み直後・区間の終わりの GevSCPSPacketSize | 8 台とも 9000 | 8 台とも 9000（開始時も 9000） | 一致 |
| 無効になる回 | 無し | 無し | 一致 |

- そのほかの記録（判定には使わない）: SndbufErrors の増分 0、carrier_changes の増分 0
- キューの分かれ方（判定には使わない）: Queue[6] 140,705,062、Queue[1] 93,761,966、Queue[3] 46,882,581、Queue[5] 46,897,141、Queue[7] 46,928,925、Queue[0] 59,818、Queue[2] 109,061、Queue[4] 253,817。今回は 5 つのキューに分かれ、Queue[6] に約 1 億 4,070 万（カメラ 3 台分と考える）が入った
- 判定（criteria 4.3・6 章に従う）: 4096 の 1 回目は有効、取りこぼし無し
- 8184 の予測: 区切り 1 の直前予測の表のとおり（変更しない）。Udp の RcvbufErrors は 2 回続けて予測を外したが、判定に使わない値であり、予測の値は記録済みのものを残す

### 3 回目（8184）の準備（2026-12-17）

- ユーザーが `sudo ethtool -G enp7s0 rx 8184` を実行。13:22:47 リンク断（ptp4l は直前に `send sync failed` → MASTER to FAULTY を記録）、13:22:52 リンク復帰（カーネルのログで link change 10000 → 0 → 10000 の 1 回だけ）。RX 8184。carrier_changes 39（4096 の準備で記録した 36 はリンク断の最中に読んだ値）。phc2sys は systemd が再起動（NRestarts 5）
- ptp4l: 13:22:52 FAULTY → LISTENING、13:22:55 に foreign master `14c0fe`（05520126）と `14c0fd`（05520125）を記録、13:22:58 に LISTENING → MASTER。13:23:02 に phc2sys（pid 909142）s2
- カメラ（10 秒ごとに読み取りのみ）: 13:22:58 に `05520125` が PtpStatus **Master**、他の 7 台は Uncalibrated。13:23:08 に 7 台 Slave、`05520125` は Uncalibrated。13:23:58 に 8 台すべて Slave

### 3 回目（8184）の結果 `1-3-8184-try1`（2026-12-17）— 無効、NIC が PCIe の致命的エラーで止まった

- 結果のファイル: `results/1-3-8184-try1.json`。T0 13:24:04.652。スクリプトは 3600 秒の後に終了コード 1 で終わった（14:24）
- フレーム数の出力: 60 秒 3006〜3031、120 秒 5370〜5396、その後 3540 秒まで 8 台とも増えなかった
- 区間の増分: StreamDeliveredFrameCount 5370〜5373、StreamPacketLossFrameCount 8 台とも 1、StreamResendRequestedPackets 2300〜25000（05520125 25000、05520126 18500、05520128 5800、05520129 23200、09620700 15200、41520554 11300、41520556 2300、41520557 13300）、StreamLostFrameCount 0
- `counters_diff`: InDroppedDma 0、AllocFails・SkbAllocFails 0、softnet の dropped 0、Udp の RcvbufErrors 0、carrier_changes 0。InPackets 11,184,892（2048・4096 の回の約 3% ）
- パケットサイズ: 開始・取り込み直後・区間の終わり、8 台とも 9000
- `invalid`: 8 台とも (f)「戻せなかったプロパティ」（AcquisitionFrameRate、ExposureTime、ExposureAuto、Height、Width、PixelFormat、TriggerMode が `GenICamDeviceError 102 Generic Error`）。(c) はスクリプトは判定しない仕様で、増分 5370〜5374 は 179820 未満なので (c) にも当たる
- 判定: 無効（(c) と (f)）

#### カーネルのログ（`journalctl -k`）

- 13:24:03 から、NIC の上流の PCIe ポート `0000:06:01.0`（`[8086:15c0]`、Thunderbolt のブリッジ。NIC `0000:07:00.0` はこの下。`lspci -tv` で `00:07.0 → 06:01.0 → 07:00.0`）で、訂正可能なエラー（`severity=Correctable, type=Data Link Layer`、`[7] BadDLLP`）が続いた
- **13:25:51** `AER: Uncorrectable (Fatal) error message received from 0000:06:01.0`、`severity=Uncorrectable (Fatal), type=Transaction Layer`、`[13] FCP`。`atlantic 0000:07:00.0: AER: can't recover (no error_detected callback)`。13:25:52 `Downstream Port link has been reset`、`device recovery failed`
- 13:25:52 ptp4l `timed out while polling for tx timestamp` → MASTER to FAULTY。phc2sys `clockcheck: clock jumped forward`。13:26:02 atlantic `PTP Timeout`。13:26:08 ptp4l `ioctl SIOCSHWTSTAMP failed: Remote I/O error`
- フレームが増えなくなったのは 60〜120 秒の間（5370〜5396 は 50 fps で約 107 秒分）。T0 13:24:04 + 107 秒 ≒ 13:25:51 で、致命的エラーの時刻と合う

#### 14:24 の時点の状態（読み取りのみで確認）

- enp7s0 は `UP,LOWER_UP` のまま。`ethtool -S` の InPackets は 3 秒で増えない。カメラ（10.10.10.4）への ping は 100% 損失
- phc2sys は s0、offset が 4294963592166250719 のような異常値（PHC が読めていない）
- カメラの設定は戻っていない（50 fps、ExposureAuto Off、ExposureTime 10000 など）と考える（戻す書き込みが 8 台とも失敗したため。カメラは読めていない）

#### ほかの回の PCIe の訂正可能なエラー（新しく分かったこと）

- `aer_ratelimit: N callbacks suppressed`（5 秒ごとに出る、抑えた件数）を取り込みの最初の約 2 分で足した値と、5 秒あたりの平均:

| 回 | 最初の約 2 分の合計 | 5 秒あたり |
|---|---|---|
| `1-1-2048-try2`（2026-12-16 17:04） | 10,229 | 445 |
| `1-1-2048-try3`（11:06） | 26,924 | 1,224 |
| `1-2-4096-try3`（12:15） | 34,658 | 1,444 |
| `1-3-8184-try1`（13:24〜13:25:50） | 1,144,243 | 54,488 |

- 取り込みの 1 時間全体では、`1-1-2048-try2` 約 34 万、`1-1-2048-try3` 約 71 万、`1-2-4096-try3` 約 86 万。取り込みをしていない間（12:07〜12:14、13:16〜13:22）は数件〜数百件
- この訂正可能なエラーは、2048・4096 の回でも取り込み中ずっと出ていた。8184 の回では 5 秒あたりで約 40 倍になり、約 107 秒後に致命的なエラーになった。リングの大きさとエラーの多さの関係は、この 1 回の観察だけで確かめていない
- この起動（2026-12-08 16:57）の後、致命的なエラーはこの 1 回だけ

#### ユーザーの決定（2026-12-17 14:3x）

- 「再起動していいよ、カメラの設定も戻して」: PC を再起動して NIC を戻す。再起動後、8 台のカメラの設定を `1-3-8184-try1.json` の `original` の値に戻す（スクリプトの戻し順と同じ、`settings_touched` の逆順。スクラッチ `restore_cams.py`）
- 実験の続け方（8184 の測り直し、PCIe のエラーの扱い）は未決定。再起動と設定の戻しの後に相談する

#### 再起動の後（2026-12-17）

- ユーザーが PC を再起動（起動 14:33:15）。15:59 に確認: enp7s0 UP、リング RX 2048（既定に戻った）、carrier_changes 1、ptp4l-gm は 14:33:33 に MASTER、phc2sys-gm は s2、カメラ 10.10.10.4 への ping 応答あり
- 再起動後のカーネルの AER: `0000:00:06.4`（NVMe の上流）の `RxErr` 37 件、`0000:06:01.0` の `BadDLLP` 4 件（取り込みをしていない状態で約 1 時間半）。致命的なエラーは無し
- カメラ（読み取り）: 8 台とも PtpStatus Slave、GevSCPSPacketSize 9000。設定は 8 台とも AcquisitionFrameRate 50、ExposureTime 10000、ExposureAuto Off のまま（Height・Width・PixelFormat・TriggerMode は元と同じ）
- 15:59 設定を `1-3-8184-try1.json` の `original` に戻した（ユーザーの承認による）。書いた後に読み返し、8 台とも AcquisitionFrameRate 15.0、ExposureAuto Continuous、ExposureTime 333.0（05520129 は 8592.0）。失敗なし

### 3 回目（8184）の測り直し `1-3-8184` 直前予測（2026-12-17）

- ユーザーの方針: 「8184は測り直す。おそらく再発するはず。再発したら原因を調査したい。」（criteria 4.3 により無効の回を同じ値で測り直す。同じ理由で 2 回続けば 4.4 により止め、原因を調べる）
- 根拠: `1-3-8184-try1` で、取り込みの開始から PCIe の BadDLLP が 5 秒あたり約 54,000 件（2048・4096 の約 40 倍）、約 107 秒後に致命的なエラー（FCP）で NIC が止まった。止まるまで InDroppedDma 0

| 項目 | 予測 |
|---|---|
| 取り込み中の `06:01.0` の BadDLLP（`aer_ratelimit` の 5 秒あたり） | 40,000〜70,000 |
| PCIe の致命的なエラー（`Uncorrectable (Fatal)`） | 起きる。開始から 10 分以内 |
| 致命的なエラーまでの InDroppedDma | 0 |
| 致命的なエラーの後 | フレーム数が 8 台とも増えなくなる。カメラの設定を戻せない。無効（(c)・(f)） |
| 致命的なエラーが起きなかった場合 | 予測と違う。InDroppedDma などの予測は区切り 1 の表のとおり |

- 進め方（私が決めたこと）: 取り込み中はカーネルのログを見張り、致命的なエラーが出たら、そこで取り込みのスクリプトを SIGINT で止める（無効は変わらず、残りの約 1 時間を待たないため）。止めた後、NIC とカメラの状態を読み取りで記録し、再起動とカメラの設定の戻しはユーザーの承認を得てから行う

### `1-3-8184-try2`（2026-12-17 16:25）— 無効 (g)、取り込みを始めずに終わった

- 準備: ユーザーが 16:24 に `sudo ethtool -G enp7s0 rx 8184`。16:24:23 リンク断、16:24:29 復帰。16:24:36 ptp4l MASTER。16:25:35 に 8 台 Slave（`05520125` は 16:24:35 に Master、その後 Uncalibrated）。16:25:38 phc2sys s2
- スクリプトは 5.2 の 3 で (g) を出して終わった: IRQ 196〜205 の `smp_affinity_list` が `0-23`（2 章の値は `0-7`）。カメラの設定には触れていない（`settings_touched` 空）
- 原因: 14:33 の再起動で IRQ の割り当てが既定の `0-23` に戻った。`0-7` にするのは `~/bin/start_camera_aurora2.sh` の 1 で、再起動の後に実行していない。私が再起動の後の確認でこの項目を見ていなかった

### `1-3-8184-try3`（2026-12-17 16:27〜）取り込み中の経過

- 16:27:34 に固定条件を読み直し（IRQ 196〜205 すべて `0-7`、MTU 9126、GRO・LRO on、rx-usecs 112、RX 8184、carrier_changes 3、phc2sys s2）、取り込みを開始。カーネルのログを見張る（致命的なエラー・NIC の出来事はすぐ、`aer_ratelimit` は 5 分ごとの合計）
- 開始から 10 分（16:37:48）の時点の照合:

| 項目 | 予測 | 実測（10 分） | 照合 |
|---|---|---|---|
| `06:01.0` の BadDLLP（`aer_ratelimit` の 5 秒あたり） | 40,000〜70,000 | 971〜1,359（16:27:50〜16:32:47 の平均 1,139、16:32:47〜16:37:48 の平均 1,142） | **乖離**。2048・4096 の回（1,224・1,444）と同じ程度 |
| PCIe の致命的なエラー | 開始から 10 分以内に起きる | 起きていない | **乖離** |
| フレーム数 | — | 8 台とも 50 fps で増えている（420 秒で 21053〜21079） | — |

- 乖離の意味（事実）: 「リングを 8184 にすると BadDLLP が約 40 倍になり NIC が止まる」という予測の前提は、この回では成り立っていない。`1-3-8184-try1` の約 54,000 件と致命的なエラーが何によって起きたかは分からない。この回の違いとして分かっているのは、再起動の後であること（`try1` は 2026-12-08 の起動から 9 日目）だけ。原因は推測しない
- 取り込みは続ける（criteria の中止の条件には当たらない）

### 3 回目（8184）の結果 `1-3-8184-try3`（2026-12-17）

- 結果のファイル: `results/1-3-8184-try3.json`。T0 16:27:38.081、区間 3600.0001〜3600.0002 秒。RX 8184。`invalid` 空、`error` 空、`counters_missing` 空
- 開始の時刻のずれ 0.517 秒、区間の始まりのずれ 0.00021 秒、読み取りのずれ 0.00012 秒
- 8 台とも PtpStatus Slave、`unrestored`・`stop_failed`・`errors` 空。終了後の `Library.init was not called` は 25 行（ほかの回と同じ）

| 項目 | 予測 | 実測 | 照合 |
|---|---|---|---|
| `06:01.0` の BadDLLP（5 秒あたり） | 40,000〜70,000 | 1 時間で 441,334 件、5 秒あたり平均 615（最初の 10 分は約 1,140、終わりの 5 分は 377） | 乖離 |
| PCIe の致命的なエラー | 起きる（10 分以内） | 起きなかった | 乖離 |
| InDroppedDma の増分 | 0 | 0 | 一致 |
| 区間の StreamDeliveredFrameCount | 8 台とも 180280〜180300（区切り 1 の表） | 180290〜180294（05520125 180294、05520126 180292、05520128 180292、05520129 180293、09620700 180293、41520554 180292、41520556 180292、41520557 180290） | 一致 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 8 台とも 0 | 8 台とも 0 | 一致 |
| AllocFails・SkbAllocFails・softnet の dropped | 0 | 0 | 一致 |
| Udp の RcvbufErrors の増分 | 20〜80（区切り 1 の表） | 0（InErrors 0） | 乖離（2048・4096 と同じ。判定に使わない） |
| 取り込み直後・区間の終わりの GevSCPSPacketSize | 8 台とも 9000 | 8 台とも 9000（開始時も 9000） | 一致 |

- そのほかの記録: SndbufErrors 0、carrier_changes 0、InPackets 375,921,419
- キューの分かれ方（判定には使わない）: Queue[5] 187,700,944、Queue[1] 93,878,539、Queue[3] 46,886,410、Queue[4] 47,120,931、ほかは 0.5 万〜10 万
- 判定（criteria 4.3・6 章）: 8184 の 1 回目（有効）、取りこぼし無し

### 区切り 1 のまとめ（2026-12-17）

| 値 | 有効な回 | InDroppedDma | 回ごとの判定 |
|---|---|---|---|
| 2048 | `1-1-2048-try3` | 0 | 取りこぼし無し |
| 4096 | `1-2-4096-try3` | 0 | 取りこぼし無し |
| 8184 | `1-3-8184-try3` | 0 | 取りこぼし無し |

- 無効の回: `1-1-2048-try1`（b）、`1-1-2048-try2`（ユーザーの決定で無効扱い）、`1-2-4096-try1`（g）、`1-2-4096-try2`（f、私の SIGINT）、`1-3-8184-try1`（c・f、PCIe の致命的なエラーで NIC が停止）、`1-3-8184-try2`（g、再起動で IRQ の割り当てが `0-23`）
- 分かっていないこと: `1-3-8184-try1` で BadDLLP が約 54,000 件／5 秒に増え、致命的なエラーになった原因。`try3` では 8184 でも 2048・4096 と同じ程度だった。BadDLLP は 2048・4096・8184 のすべての取り込みで出ている（取り込みをしていない間は数件〜数百件）

### `1-3-8184-try1` と `try3` の違いの調査（2026-12-17、ユーザーの指示「1回目と何が違うのか調べて」）

調べた材料: 結果のファイル（JSON）、カーネルのログ（前の起動 `-b -1` と今の起動）、sudo の記録（journal の `COMMAND=`）、sysfs（PCIe・Thunderbolt・AER の数・温度）。

#### NIC のつながり方（今回確かめた事実。全部の回に共通）

- NIC は PC 内蔵ではなく、Thunderbolt の外付けアダプタ **StarTech.com TB310G2**（Thunderbolt 3、`thunderbolt 0-1`）。中のブリッジは Intel JHL6240（`05:00.0`、`06:01.0`）
- PCIe の経路: `00:07.0`（Thunderbolt 4 のルートポート、2.5 GT/s x4）→ `05:00.0`（2.5 GT/s x4）→ `06:01.0`（8.0 GT/s x2）→ `07:00.0` AQC107（8.0 GT/s x2、最大 x4）。カーネルは起動時に「8.000 Gb/s available PCIe bandwidth, limited by 2.5 GT/s PCIe x4 link at 0000:00:07.0」と出す（前の起動・今の起動とも同じ）
- Thunderbolt のリンク（今）: 20 Gb/s × 2 レーン、generation 3
- カメラの映像のデータ量: 1920 × 1200 × 1 B × 50 fps × 8 台 = 約 7.37 Gb/s（ヘッダを除く）

#### 同じだったもの

| 項目 | try1 | try3 |
|---|---|---|
| `nic_conf`（MTU、IRQ の割り当て、GRO・LRO、rx-usecs） | 同じ（JSON で一致を確認） | 同じ |
| リング | RX 8184、TX 4096 | RX 8184、TX 4096 |
| カメラの設定・元の値 | 同じ（05520129 だけ ExposureTime 8592、他は 333） | 同じ |
| 取り込みの前の、リング変更後の静かな間の BadDLLP | 13:22:52〜13:24:03 に 2 件 | 数件（2048・4096 と同じ程度） |
| ドライバのページの扱い（InPackets あたりの PageFlips・PageFrees・PageReuses・Polls） | 0.56・0.14・4.25・0.91 | 0.99・0.37・3.59・0.69（2048-try3 は 0.65・0.05・4.25・0.89、4096-try3 は 0.69・0.16・4.11・0.81）。try1 は 2048・4096 の範囲の中 |

#### 違ったもの

| 項目 | try1 | try3 |
|---|---|---|
| 起動してからの時間 | 8 日 20 時間（2026-12-08 16:57 起動） | 約 2 時間（2026-12-17 14:33 起動） |
| その起動の中でのリングの変更（リンクの張り直し） | 6 回目（12-16 17:03 → 2048、12-17 09:37 → 4096、09:52 → 4096（同じ値）、11:04 → 2048、12:14 → 4096、13:22 → 8184） | 1 回目（16:24 → 8184） |
| その起動の中で取り込みを続けた時間 | 直前の 1 時間（4096、13:15 まで）を含め、12-16 から 1 時間の取り込みを 3 回 | 無し（初めての取り込み） |
| 直前の取り込みの終わりからの間 | 約 9 分（4096-try3 は 13:15 終了） | 約 2 時間（取り込み無し） |
| 取り込み開始からの BadDLLP | 最初の 5 秒（13:24:03〜08）で 46,430 件、以後 5 秒あたり 40,000〜62,000 件 | 最初の 5 秒で 1,272 件、以後下がって終わりは 377 件 |
| キューへの分かれ方 | 6 キュー（Queue[6]・[7] に 2 台分ずつ、[1]〜[4] に 1 台分ずつ） | 4 キュー（Queue[5] に 4 台分、[1] に 2 台分、[3]・[4] に 1 台分ずつ） |

- 補足: 4096-try3 も直前の取り込み（2048-try3、12:06 終了）の約 9 分後に始まったが、BadDLLP は 5 秒あたり約 1,444 件だった。キューの分かれ方は回ごとに違い（2048-try3 は 6 キュー、4096-try3 は 5 キュー）、try1 だけの特徴ではない

#### 記録が無く比べられないもの

- 温度（NIC の PHY、アダプタ）: try1 の時の記録は無い。今（17:4x、取り込みの後）の PHY Temperature は 64.3 °C
- Thunderbolt のリンクの速さ・レーン数の try1 の時の値（今は 20 Gb/s × 2）。前の起動のログには、起動時の認識（12-08 16:57）の後の Thunderbolt の記録は無い
- `06:01.0` の AER の数の累積（sysfs の数は再起動で消えた。今の起動で BadDLLP 444,708、BadTLP 4,490、Timeout 2）

#### 分かったこと・分からないこと

- 分かったこと: try1 の BadDLLP の多さは、取り込みを始めた最初の 5 秒からで、だんだん増えたのではない。取り込みの前（リング変更の後の静かな間）は普段と同じだった。NIC の設定・リング・カメラの設定は同じ
- 違いとして記録に残っているのは、起動からの時間と、その起動の中でのリンクの張り直し・取り込みの履歴（と、回ごとに変わるキューの分かれ方）だけ。どれが原因かは、この材料では決められない

## ユーザーの決定（2026-12-18）: 区切り 2 から補助記録を加える

- 決定: 区切り 2 以降のすべての取り込みで、次の 3 つを記録する（`1-3-8184-try1` と `try3` の違いの調査で、比べる材料がなかったため）。
  1. NIC の PHY と MAC の温度（hwmon `temp1_input` / `temp2_input`、単位 m°C）
  2. Thunderbolt のリンクの状態（`/sys/bus/thunderbolt/devices/0-1/{rx,tx}_{speed,lanes}`）と、PCIe のリンクの速さ・幅（`00:07.0`、`06:01.0`、`07:00.0`）
  3. `06:01.0` の BadDLLP（sysfs `aer_dev_correctable` の累計。差分から 5 秒あたりの件数を出す）と、`07:00.0` の Fatal の累計
- **criteria 外の補助記録で、判定（criteria 5 章）には使わない。** 読み取りのみで、NIC・カメラの設定には触れない。
- 方法: `aux_monitor.sh <出力tsv> 60` を取り込みの開始前から終了後まで動かす（60 秒ごとに 1 行）。出力は `results/{run_id}-aux.tsv`。カーネルログの AER の監視（Fatal と NIC のイベントは即時報告）もこれまでどおり続ける。
- sysfs の累計を選んだ理由: カーネルログの `aer_ratelimit: N callbacks suppressed` から数えるより正確（ログの間引きの影響を受けない）。
- 2026-12-18 09:42 の動作確認: PHY 63.4 °C、MAC 58.9 °C、TB 20.0 Gb/s × 2（rx/tx）、PCIe 00:07.0 2.5 GT/s x4・06:01.0 8.0 GT/s x2・07:00.0 8.0 GT/s x2、BadDLLP 累計 444,761、Fatal 0。

## ユーザーの決定（2026-12-18）: 区切り 2 を始める。PCIe の致命的エラーは再発したら考える

- 「区切り2を始める。PCIeは再発したら考える」。`1-3-8184-try1` の PCIe の致命的エラーは別の案件にしない。再発した場合は、その回を止めて（4.3 の無効）ユーザーに報告し、扱いを相談する
- 区切り 2 の順番（criteria 4.1）: 4096 → 8184 → 2048

### 区切り 2 の開始前の確認（2026-12-18 09:43、読み取りのみ）

- 起動から 19 時間 10 分（2026-12-17 14:33 に起動）。この起動でのリングの切り替えは 1 回（16:24:23 の 8184）、1 時間の取り込みは `1-3-8184-try3` の 1 回
- RX 8184、TX 4096、rx-usecs 112、GRO・LRO on、MTU 9126、IRQ 196〜205 すべて 0-7、ptp4l-gm・phc2sys-gm active
- 補助記録（09:42）: PHY 63.4 °C、TB 20 Gb/s × 2、BadDLLP 累計 444,761、Fatal 0

### 区切り 2 の直前予測（2026-12-18 09:45、区切り 1 の実測を使って記録）

- 根拠: 区切り 1 の有効な 3 回（`1-1-2048-try3`、`1-2-4096-try3`、`1-3-8184-try3`）はすべて InDroppedDma 0、Delivered 180290〜180294、損失 0、RcvbufErrors 0。区切り 2 で条件は変えていないので同じ結果を予測する
- 補助記録の予測（判定には使わない）: BadDLLP は 5 秒あたり 400〜1,500（区切り 1 の有効な回の平均は 1,224・1,444・615）。Fatal 0

| 項目 | 4096 | 8184 | 2048 |
|---|---|---|---|
| InDroppedDma の増分 | 0 | 0 | 0 |
| 区間の StreamDeliveredFrameCount | 8 台とも 180280〜180300 | 同左 | 同左 |
| StreamLostFrameCount・StreamPacketLossFrameCount・StreamResendRequestedPackets | 8 台とも 0 | 同左 | 同左 |
| AllocFails・SkbAllocFails・softnet の dropped | 0 | 0 | 0 |
| Udp の RcvbufErrors の増分 | 0〜80（増えるなら NoMachine の 0.0.0.0:4000 のみ） | 同左 | 同左 |
| 無効になる回 | 無し | 無し | 無し |

### 1 回目（4096）の準備と開始 `2-1-4096`（2026-12-18）

- ユーザーが `sudo ethtool -G enp7s0 rx 4096` を実行。09:45:28 リンク断、09:45:33 リンク復帰（carrier_changes 5）。09:45:39 ptp4l LISTENING → MASTER。phc2sys は 09:45:43 に s2（NRestarts 2）
- 確認: RX 4096、rx-usecs 112、GRO・LRO on、IRQ 196〜205 すべて 0-7（変わっていない）
- カメラ: 09:46:41 に 8 台すべて PtpStatus Slave（読み取りのみ）
- 補助記録 `results/2-1-4096-try1-aux.tsv` を 09:46:48 に開始、取り込み `2-1-4096` を 09:46 台に開始。カーネルログの監視（Fatal・NIC のイベント）を開始
- 60 秒の時点: Delivered 3006〜3032。InDroppedDma 0。BadDLLP は 09:46:48〜09:47:48 で 11,404 件（5 秒あたり約 950、予測 400〜1,500 の範囲内）、Fatal 0

### `2-1-4096-try1` — 無効、NIC が PCIe の致命的エラーで止まった（再発、2 回目）

- T0 09:46:49.146。取り込み開始から約 358 秒後の **09:52:47.239** に、`1-3-8184-try1` と同じ一連のカーネルログが出た:
  - `pcieport 0000:00:07.0: AER: Uncorrectable (Fatal) error message received from 0000:06:01.0`
  - `severity=Uncorrectable (Fatal), type=Transaction Layer`、`[13] FCP (First)`
  - `atlantic 0000:07:00.0: AER: can't recover (no error_detected callback)`
  - 09:52:47.405 `Downstream Port link has been reset (0)`、`device recovery failed`
  - 09:52:57 `atlantic ... enp7s0: PTP Timeout. Clearing Tx Timestamp SKBs`
- その後の NIC: `ip link` は UP のままだが InPackets は 413,613,868 で止まった（3 秒あけて同じ値）。phc2sys は s0 でオフセットが異常な値（4294966798849154156 など）。`07:00.0` の aer_dev_fatal FCP 1
- InDroppedDma は 0 のまま。360 秒の時点の Delivered は 17931〜17958（300 秒から 360 秒は約 2894。それまでの 60 秒あたり 3008 より少ない＝途中で止まった）
- 私が 09:53 台にスクリプトへ SIGINT を送って止めた（区切り 2 の直前予測で決めた扱い）。結果 `results/2-1-4096-try1.json`: invalid (f) KeyboardInterrupt、8 台すべてで設定（AcquisitionFrameRate、ExposureTime、ExposureAuto、Height、Width、PixelFormat、TriggerMode）を戻せなかった。カメラは 50 fps・Exp 10000 などのままと考える（未確認。NIC が止まっていて読めない）
- **予測との照合**: 「無効になる回 無し」に対して無効（乖離）。補助記録の BadDLLP の予測（5 秒あたり 400〜1,500）は致命的エラーまで範囲内

#### `1-3-8184-try1` との違い（今回の補助記録とカーネルログから）

| 項目 | `1-3-8184-try1` | `2-1-4096-try1` |
|---|---|---|
| リング | 8184 | 4096 |
| 致命的エラーまでの時間 | 取り込み開始から約 2 分 | 約 358 秒 |
| 致命的エラーの前の BadDLLP（5 秒あたり） | 最初の 5 秒から約 54,488 | 977〜1,133（09:51:34〜09:52:44 の `callbacks suppressed` の値）。**直前まで普段どおり** |
| 起動からの時間 | 8 日 20 時間 | 19 時間 16 分 |
| その起動でのリングの切り替え | 6 回目 | 2 回目 |
| その起動での直前の 1 時間の取り込み | 3 回 | 1 回（`1-3-8184-try3`、約 16 時間前に終了） |

- 補助記録（`results/2-1-4096-try1-aux.tsv`、60 秒ごと）: 致命的エラーの前は PHY 63.2〜64.2 °C、MAC 58.8〜59.6 °C、TB 20 Gb/s × 2、PCIe 00:07.0 2.5 GT/s x4・06:01.0 8.0 GT/s x2・07:00.0 8.0 GT/s x2 で変化なし。BadDLLP は 60 秒あたり 11,404〜12,832。09:52:48 の行は致命的エラーの後で PHY 温度が読めず空、MAC 164973（異常値）
- 09:50:00〜09:53:30 のカーネルログで BadDLLP 以外の訂正可能エラー: `06:01.0` BadTLP 1 件（09:51:39）、`00:06.4` RxErr 2 件（09:52:34、09:52:47.636）。`00:06.4` は NIC の経路の外（別のルートポート）
- 分かったこと（事実）: (1) 致命的エラーはリング 8184 に限らない（4096 でも起きた） (2) 直前に BadDLLP が急増するとは限らない (3) 長く起動していることは条件ではない（19 時間でも起きた） (4) 温度・TB のリンク・PCIe のリンクの速さと幅は、エラーの前に変化がなかった
- 分からないこと: FCP（Flow Control Protocol Error）を `06:01.0`（JHL6240 の下流ポート）が受けた原因

#### 扱い

- 同じ原因（PCIe の FCP で NIC が止まる）での失敗が 2 回目。リングの値は違うので criteria 4.4 の文面には当たらないが、CLAUDE.md「行き詰まり検出」に従って測り直しに進まず、実験を止めてユーザーに相談する（ユーザーの決定「PCIeは再発したら考える」）
- NIC は再起動まで戻らない（`1-3-8184-try1` の後と同じ）。カメラの設定を戻すのは再起動の後、ユーザーの承認を得てから

### 過去のログに同じエラーがあるかの調査（2026-12-18、ユーザーの依頼「過去のログを調べ、同じ内容があるかどうかを調査してください」）

- 調べた範囲: journal の全 12 起動（2026-10-06 14:30 〜 現在。`journalctl --list-boots`）と `/var/log/kern.log`・`kern.log.1`・`kern.log.2.gz`〜`kern.log.4.gz`（2026-10-06 14:30 〜 現在）、`/var/log/syslog*`。両者の範囲は同じで、これより前の記録は PC に無い。起動 -9（2026-10-09〜10-14）は journal にカーネルの記録が無い（kern.log.3.gz・4.gz には範囲として含まれる）
- 探した文字列: `Uncorrectable`、`] FCP`、`recovery failed`、`can't recover`
- **結果: 2 件だけ。2026-12-17 13:25:51（`1-3-8184-try1`）と 2026-12-18 09:52:47（`2-1-4096-try1`）**。それより前には一度も無い
- 起動ごとの様子（journal のカーネルの記録から）:

| 起動 | 開始 | TB アダプタ（`thunderbolt 0-1`）の認識 | `06:01.0` の訂正可能エラー（記録された行 / `callbacks suppressed` の合計） | 100 件/5 秒以上の時間 | 最大の件数/5 秒 | Fatal |
|---|---|---|---|---|---|---|
| -10 | 2026-10-06 14:32 | あり | 6,425 / 205,980 | 0.8 h | 709 | 0 |
| -8 | 2026-10-20 15:35 | あり | 3,004 / 64,509 | 0.3 h | 623 | 0 |
| -7〜-2 | 2026-12-07〜12-08 | あり | 0〜35 / 0 | 0 | — | 0 |
| -1 | 2026-12-08 16:57 | あり | 46,836 / 3,163,353 | 3.1 h（12-16 1.0、12-17 2.1） | 62,084（12-17 の `1-3-8184-try1`） | 1 |
| 0 | 2026-12-17 14:33 | あり | 7,895 / 512,820 | 1.1 h（12-17 1.0、12-18 0.1） | 1,359 | 1 |

- 「100 件/5 秒以上の時間」は、`aer_ratelimit: N callbacks suppressed` の N が 100 以上だった 5 秒の区間の合計。BadDLLP は取り込み中に増えるので、重い受信をしていた時間のおおよその目安として使った（推定。その時間に何を受信していたかはこの表からは分からない）
- 分かったこと（事実）: (1) TB アダプタと BadDLLP は 2026-10 から記録にある (2) 致命的エラー（FCP）は inv-003 の実験中の 2 回だけ (3) 100 件/5 秒以上の時間は合計約 5.3 時間で、そのうち約 4.2 時間が inv-003（2026-12-16 以降）

#### 2026-10 の受信の中身（SynchroCap の録画の記録 `src/synchroCap/captures/` から）

- ユーザーの記憶（2026-12-18）: 「10月6日はカメラ7台で撮影している。10月20日は分からない」
- 録画のフォルダの CSV（カメラごとの `frame_number,device_timestamp_ns`）と raw（1 フレーム 2,073,624 バイト ＝ 1920 × 1080 × 8 bit ＋ 24 バイト）から:

| フォルダ | カメラ数（CSV の数） | フレーム数 | 長さ | fps |
|---|---|---|---|---|
| 20261006-150251 | 6 | 305 | 10.1 s | 30.0 |
| 20261006-150317 | 6 | 305 | 10.1 s | 30.0 |
| 20261006-151330 | 6 | 54,007 | 1800.2 s | 30.0 |
| 20261020-163924 | 7 | 905 | 30.1 s | 30.0 |
| 20261020-164902 | 7 | 905 | 30.1 s | 30.0 |
| 20261020-165005 | 7 | 905 | 30.1 s | 30.0 |

- 2026-10-06 の録画のフォルダにあるのは 6 台分（05520125、05520126、05520128、05520129、09620700、41520556）。ユーザーの記憶の 7 台との違いは未確認（7 台目が録画に入らなかったのか、録画のフォルダ以外で撮ったのかは分からない）
- 受信の量の比較（映像のみ、ヘッダを除く）: 1920 × 1080 × 30 fps × 8 bit ＝ 1 台 約 0.50 Gb/s。6 台 約 2.99 Gb/s、7 台 約 3.48 Gb/s。inv-003 は 8 台 × 1920 × 1200 × 50 fps × 8 bit ＝ 約 7.37 Gb/s（カーネルが出す使える帯域 8.0 Gb/s の約 92 %）
- 分かったこと（事実）: 2026-10 の録画は、inv-003 の約 0.4〜0.5 倍の量で、最長 30 分。この条件では致命的エラーは出ていない。inv-003 の量で受信したのは 2026-12-16 以降だけ

#### カーネルとドライバの更新の時期との関係（2026-12-18、ユーザーの「ドライバを更新した影響かと思った」を受けて）

- 時系列（`journalctl` の起動ごとの `Linux version`、`/var/log/dpkg.log`、sudo の記録、ファイルの時刻から）:
  - 2026-10-06〜2026-12-08 09:52 の起動（-10〜-5）: カーネル 6.17.0-35、atlantic は in-tree
  - 2026-12-08 09:38: カーネル 7.0.0-44 を入れた（dpkg）。10:10 の起動（-4）から 7.0.0-44、atlantic は in-tree
  - 2026-12-08 14:38: bug-010 の DKMS 版 atlantic（`atlantic-ptpfix-7.0.0-44.44`）を入れた（`/usr/src/` 14:38:34、`updates/dkms/atlantic.ko.zst` 14:38:55）。14:40 の起動（-2）から DKMS 版（今の `modinfo` も `updates/dkms/atlantic.ko.zst`。起動ごとにどちらが読まれたかはログに出ていないので、ファイルの時刻からの推定）
- 条件の組み合わせ:

| 時期 | カーネル | atlantic | 受信の量 | BadDLLP | FCP（致命的） |
|---|---|---|---|---|---|
| 2026-10 | 6.17 | in-tree | 約 3.0〜3.5 Gb/s（6〜7 台、1080p、30 fps） | あり（最大 709 件/5 秒） | なし |
| 2026-12-16 以降（inv-003） | 7.0 | DKMS 版（bug-010 のパッチ） | 約 7.37 Gb/s（8 台、1200p、50 fps） | あり（ふだん 1,000〜1,400、一度 62,084 件/5 秒） | 2 回 |

- 分かったこと（事実）: BadDLLP（訂正可能）はカーネル・ドライバの更新の前から出ている。**FCP（致命的）は更新の後にしか出ていないが、同じ時期に受信の量も約 2 倍になっている**。カーネルの更新、ドライバのパッチ、受信の量の 3 つが同時に変わっているので、今のログからはどれが FCP に関わるか分けられない

## ユーザーの決定（2026-12-18）: FCP は不具合の案件として対応する

- 「方針としては、FCPは不具合の案件として対応する」。inv-003 の区切り 2 は止めたまま（再開はその案件の結果を受けて決める）
- 再起動の前に読み取りのみで状態を保存: `results/2-1-4096-try1-after-fcp-state.txt`（PCIe 4 か所のリンクと AER の累計、TB のリンク、enp7s0 のカウンタ。root でないため `lspci -vv` の詳細は読めていない）
- カメラを戻すための補助スクリプト `restore_cams.py`・`ptp_wait.py` を scratchpad から本フォルダに写した（再起動で scratchpad が消えるため）
- 戻す値（`results/2-1-4096-try1.json` の original）: 8 台とも TriggerMode Off、BayerGR8、1920 × 1200、ExposureAuto Continuous、AcquisitionFrameRate 15、ExposureTime 333（05520129 のみ 8592）

### 再起動の前の `sudo lspci -vvv`（2026-12-18 16:29、ユーザーが実行）

- 写し: `results/2-1-4096-try1-lspci-0601.txt`（`06:01.0`、JHL6240 の下流ポート）、`results/2-1-4096-try1-lspci-0700.txt`（`07:00.0`、AQC107）
- `06:01.0`:
  - UESta `FCP+`（そのほかの訂正できないエラーは -）。AERCap の First Error Pointer `0d`（= bit 13、FCP）。UESvrt で FCP は Fatal 扱い（`FCP+`）
  - CESta `BadTLP+`（BadDLLP は -。ドライバが読んで消した後の値と考える。推定）
  - HeaderLog `40000020 070006ff f0ac9780 7a80787c`。TLP のヘッダとして読むと: Fmt 3DW・データあり、Type メモリ書き込み、長さ 0x20 = 32 DW（128 バイト）、要求元 07:00.0（NIC）、Tag 0x06、アドレス 0xf0ac9780。つまり NIC からホストのメモリへの DMA 書き込み（受信データの書き込みと考える。推定）。**FCP のときにヘッダログが意味を持つかどうかは PCIe の仕様で確かめていない**
  - LnkSta 8 GT/s x2、LnkCtl `ASPM Disabled`、`CommClk+`。DevSta のエラーは全部 -
- `07:00.0`（NIC）:
  - Control `Mem- BusMaster-`、BAR 3 つとも `[disabled]`。**リンクのリセットで NIC の設定空間が初期値に戻り、ドライバが復旧しない（`can't recover`）ので、そのままになっている**。NIC が止まったままなのはこのため（設定空間からの事実と、カーネルログからの推定）
  - UESta `CmpltTO+`、`UnsupReq+`、First Error Pointer `14`（= bit 20、UnsupReq）。HeaderLog `40000001 0000000f 66447d90 00000000` は、要求元 0000（ホスト）からアドレス 0x66447d90 への 1 DW の書き込み。0x66447d90 は NIC の Region 0（66440000、64K）の中なので、メモリのデコードが無効になった NIC のレジスタにホスト（ドライバ）が書こうとして UnsupReq になったものと読める。**FCP の後に起きた結果であって原因ではないと考える（推定）**
  - LnkSta 8 GT/s x2 (downgraded)（NIC は x4 まで対応、ブリッジ側が x2 なので）。LnkCtl `ASPM Disabled`、`CommClk-`、DevCtl のエラー報告は全部 -（設定空間が初期値に戻った後の値なので、故障の前の値は分からない）

### 再起動の後（2026-12-18）

- ユーザーが再起動。起動 16:34:42。enp7s0 UP 10000 Mb/s、ptp4l 16:35:02 に MASTER、phc2sys s2、10.10.10.4 への ping 応答あり。この起動での `Uncorrectable`・`FCP` は 0 件。PCIe 06:01.0・07:00.0 とも 8.0 GT/s x2、TB 20 Gb/s × 2
- 再起動で戻ったもの（inv-003 は止めているので直さず記録のみ）: RX 2048（TX 4096）、IRQ 196〜205 の `smp_affinity_list` すべて 0-23
- カメラ: 戻す前の読み取りで 8 台とも PtpStatus Slave、GevSCPSPacketSize 9000、AcquisitionFrameRate 50、ExposureTime 10000、ExposureAuto Off（05520129 も同じ）。Height・Width・PixelFormat・TriggerMode は元の値と同じ
- `restore_cams.py results/2-1-4096-try1.json` で戻した（ユーザーの承認「せっていをもどして再起動」）。書いた後の読み取りで 8 台とも AcquisitionFrameRate 15.0、ExposureTime 333.0（05520129 は 8592.0）、ExposureAuto Continuous。失敗 0
