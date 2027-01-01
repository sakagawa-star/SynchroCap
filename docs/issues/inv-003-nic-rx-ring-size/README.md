# inv-003: GigE カメラ受信用 NIC の受信バッファ（rx ring）の設定は必要か、必要なら値はいくつか

## Status: Closed（2027-01-01）

2027-01-01 再開（ユーザーの指示）。bug-012 の対策で NIC の PCIe リンクが Gen2 になり、前の実験 `experiments/rx-ring-size/`（50 fps・フリーラン）の条件は帯域を超えて使えなくなった。録画に合わせた条件の新しい実験 `experiments/rx-ring-sync/criteria.md` で、3 つの値を最初から測り直す。

前の実験の区切り 1（2026-12-17、Gen3。2048・4096・8184 とも InDroppedDma 0）は参考の記録とし、判定には使わない。区切り 2 以降は行わない。2026-12-18〜2027-01-01 の On Hold の理由は、実験中に NIC が PCIe の致命的エラー（FCP）で 2 回止まったため（bug-012、`docs/issues/bug-012-tb-nic-pcie-fcp-fatal/`）。

## 結論（2027-01-01）

**受信バッファを既定の 2048 から変える必要はない。**

- 録画と同じ条件（PCIe Gen2、8 台を同期、1920 × 1200、30 fps）で、2048・4096・8184 を各 3 回、1 回 5 分測った。フレームの欠けはどれも 0（値ごとに約 216,000 枚）
- NIC が捨てたパケットは、画像 1 枚（約 258 パケット）あたり 2048 で 39.76、4096 で 39.83、8184 で 39.72（3 回の平均）。差は 0.3 % 以内で、「変える意味がある」とする線（2 割以上の減少）に遠く届かない
- 「取りこぼしが無い」という意味ではない。どの値でも約 15 % のパケットを捨てており、カメラの送り直しで補っている。原因は受信バッファではなく、8 台の同時の送信が Gen2 の帯域を一時的に超えるためと見る（推定）
- 範囲: 録画の保存・エンコードの負荷は含まない。フレームレートや台数を増やした場合は測っていない
- 判定の詳細: `experiments/rx-ring-sync/experiment_log.md`「判定」
- 測定中に見つかった別の不具合: bug-015、bug-016

### 起動スクリプトの変更（2027-01-01、ユーザーの承認）

- `~/bin/start_camera_aurora2.sh`（リポジトリ外）から、受信バッファを 4096 にする部分を削除した。カメラの応答を待つ処理（bug-014）は残した
- 変更前の控え: `~/bin/start_camera_aurora2.sh.bak-20270101-inv003`
- 確認（2027-01-01、17:47 に PC を再起動した後）: RX は 2048。起動からリンク断なし。起動スクリプトの表示は「カメラ 8 台が応答」。SynchroCap のログで 8 台とも `start ok`、PTP Slave、8 台分の映像の受信の処理が動いていた。Tab3 の画面に 8 台とも映ったことをユーザーが確認

## Summary

PTP グランドマスター兼カメラ受信用の NIC（aurora2 の enp7s0）について、受信バッファ（rx ring）の大きさを既定値（2048）から変える必要があるか、必要ならどの値にすべきかを実験で確定させる。

## Background

- SynchroCap の起動スクリプト `~/bin/start_camera_aurora2.sh`（リポジトリ外、更新日 2026-02-15）の 52 行目は、`sudo ethtool -G enp7s0 rx 4096` を実行する
- 実行中にこの値を変えると enp7s0 のリンクが切れ、PTP が止まる。bug-010 の実機確認では、リンク断が約 6 秒、ptp4l が MASTER でない時間が約 13 秒あった（2026-12-15 の記録）
- この 4096 は誰かが選んで確かめた値ではない。経緯は次のとおり（詳細は bug-010 の `experiments/fix-verification/experiment_log.md`「A の調査」）
  - スクリプトは、カメラ販売店からの CPU アフィニティの助言に応えて、ユーザーが AI で作った
  - 販売店の助言には、受信バッファの変更は含まれていない
  - カメラメーカー（The Imaging Source）の推奨は見つからない（付属文書・Web 検索）。他社（Basler、Imperx）には 4096 や最大値を勧める文書がある
- 4096 で取りこぼしのカウンタはすべて 0（2026-12-16 時点）。2048 で取りこぼすかどうかを測った記録は無い

## 問い

1. 受信バッファの設定は必要か（既定の 2048 で取りこぼしが起きるか）
2. 必要なら、値はいくつか

## 範囲外

- 受信バッファの値を PTP を止めずに適用する方法（本案件の結論が「必要」の場合に別途扱う）
- ソケットの受信バッファ（`/etc/sysctl.conf` の `net.core.rmem_max`・`rmem_default`）

## 進め方

この節は、inv-003 の進め方を定めると同時に、将来 inv 案件の進め方を CLAUDE.md に定める update 案件の資料として書く。本案件で決めたこと・元にした決まり・運用して分かったことを残す。

### 前提（2026-12-16 時点の CLAUDE.md）

- inv 案件の進め方の定めは無い。inv が出てくるのは「ドキュメント管理ルール > 案件管理」の「BACKLOG.md: 全案件（機能追加 feat / 不具合修正 bug / ドキュメント更新 update / 調査 inv）の一覧とステータス」の 1 箇所だけ
- 「機能ごとの開発フロー」「不具合修正フロー」「ドキュメント更新フロー」は、それぞれ feat・bug・update だけが対象
- 「実験・検証の進め方（予測→実行→照合）」は案件の種類を問わず、数値判定を伴う実験に適用される
- 過去の inv 案件（inv-001、inv-002）は requirements.md・design.md を作っていた（inv-002 は investigation.md も）。どちらも Codex レビューの記録（`reviews/`）は無い

### inv-003 の進め方（2026-12-16 決定）

| # | 段階 | やり方 | 元にした決まり |
|---|---|---|---|
| 1 | 案件作成 | `docs/issues/inv-{番号}-{slug}/README.md`（Summary、Background、問い、範囲外、進め方、決定事項、Environment）を作り、`docs/BACKLOG.md` の Open 表に Type: Investigation で追加する | 各フローのステップ 1 |
| 2 | 判定基準 | `experiments/{実験名}/criteria.md` に、答える問い・測る値・測り方・判定閾値・合格ラインを数値で書く | 実験・検証の進め方 1 |
| 3 | レビュー | criteria.md を Codex でレビューし、重要度「高・中」がゼロになるまで回す。結果は `reviews/codex-NN.result.md`。ストリーム名は `rev-sc-inv-{番号}`。その後に人がレビューする | 実験・検証の進め方 1、Codex によるレビューの実行方法（Herdr 対話方式） |
| 4 | 測るためのスクリプト | 仕様を criteria.md の「測り方」に書き、3 のレビューに含める。実装は Sonnet サブエージェントに任せる。置き場所は `tools/` | 不具合修正フロー・機能ごとの開発フローの「保存→レビュー→実装」の順と、実装の実行方法（Sonnet サブエージェント）。`tools/` は inv-002 の前例（`tools/timestamp_test.py`） |
| 5 | 実験 | フェーズごとに、直前に予測を `experiments/{実験名}/experiment_log.md` に書き、実行後に照合する | 実験・検証の進め方 2〜4 |
| 6 | 完了 | README に結論を書き Status を Closed にする。`docs/BACKLOG.md` で Open 表から Closed 表へ移す。`docs/CHANGELOG.md` に記録する。ファイルを足したら CLAUDE.md のディレクトリ構成を直す | 各フローの完了ステップ |

- requirements.md・design.md は作らない。実験で答えを出す案件では、criteria.md が「何を確かめ、どう測るか」を定める文書になるため
- 本案件の進め方は本案件だけのもの。CLAUDE.md に inv 案件の決まりを作るのは別の update 案件で行う

### update 案件で検討すること（運用して分かったことを追記する）

- 実験を伴わない inv 案件（コード読解・文書調査だけで答える案件）の進め方。本案件の進め方は実験を伴う場合しか想定していない
- 測るためのスクリプトのテスト（pytest）と `tests/results/` への保存を求めるか。本案件では、カメラなしで動く部分（カウンタの読み取り・差の計算）だけ pytest で試し、`tests/results/inv-003_test_result.txt` に保存すると決めた（2026-12-16）
- 4 の Sonnet への委任の指示に、何を含めるか（「実装の実行方法」の 1〜6 のうち、どれをそのまま使えるか）

## 決定事項

| 日付 | 項目 | 決定 | 理由 |
|---|---|---|---|
| 2026-12-16 | 負荷の条件 | 1920 × 1200、BayerGR8、50 fps、8 台同時 | 同時に撮影できる最大数（8 台）で、Technical Reference Manual 17 ページの 8-Bit Bayer Raw・1920 × 1200 の最大フレームレート（50）。下の調査メモを参照 |
| 2026-12-16 | 測る値 | NIC: `ethtool -S enp7s0` の InDroppedDma、各キューの AllocFails・SkbAllocFails（実験の前後の差）。カーネル: `/proc/net/softnet_stat` の 2 列目、`/proc/net/snmp` の Udp RcvbufErrors・InErrors（前後の差）。IC4（カメラごと、取り込みの終わり）: StreamDeliveredFrameCount、StreamPacketLossFrameCount、StreamResendRequestedPackets、StreamLostFrameCount。期待フレーム数 = 50 × 取り込み秒数。再送は有効のまま（既定） | 落ちた場所を層ごとに分け、受信バッファによるものかを見分けるため。再送は録画と同じ条件にするため有効のまま。再送で補われた欠落も InDroppedDma と StreamResendRequestedPackets に表れる。下の調査メモ「受信の取りこぼしのカウンタ」を参照 |
| 2026-12-16 | 測り方: カメラを動かすもの | `tools/` に置く専用スクリプト。SynchroCap は使わない。受け取ったフレームは保存せず捨てる | SynchroCap は IC4 のカウンタを読まず、読ませるには `src/` の変更（feat 案件）が要る。録画すると保存の帯域が結果に混ざる（feat-006 では 8 台・30 fps・1920x1080 の T5 EVO への保存でフレーム落ち。今回の条件はその約 1.85 倍のデータ量）。ネットワークの受信だけを測るため |
| 2026-12-16 | 取り込み方 | Action Scheduler で 8 台を PTP の時刻に合わせて同時に撮る（録画と同じ） | 実際の録画と同じパケットの届き方にするため。8 台が同じ瞬間にフレームを送り出し、受信バッファに最も負荷が集中する条件で確かめるため |
| 2026-12-16 | 取り込み方（上の行を変更） | フリーラン（TriggerMode Off、AcquisitionFrameRate 50）。PTP は有効のまま | Action Scheduler で 50 fps にするには AcquisitionFrameRate を 50 より高くする必要があると考えられるが、上限が 50（bug-004、調査メモ「SynchroCap の Action Scheduler の設定」）。また 50 fps では 1 フレーム（2304000 B）を 1 Gbps で送るのに約 18.4 ms かかり、フレーム間隔 20 ms の約 92% を送信が占めるため、タイミングを揃えても揃えなくても PC への届き方の差は小さい。上の行の理由（同時に送り出すと負荷が集中する）は 50 fps ではほとんど成り立たない |
| 2026-12-16 | 測り方: スクリプトの流れ | (1) `ethtool -g enp7s0` で受信バッファの値を記録 (2) 全カメラが PTP Slave であることを確認、違えば始めない (3) NIC・カーネルのカウンタを読む（前） (4) 8 台を開き、元の設定を控えて実験の条件に設定 (5) 8 台の取り込みを始め、決めた秒数続ける。フレームは捨てる (6) カメラごとに IC4 のカウンタを読み、取り込みを止める (7) NIC・カーネルのカウンタを読み（後）、差を計算 (8) カメラの設定を控えた元の値に戻す (9) 結果を `experiments/{実験名}/results/` に保存 | 受信バッファの値・PTP の状態・カウンタの前後を同じ実行の中で揃えて記録するため。(2) は PTP を有効のままにしたため。(8) はカメラの設定を実験の前の状態に戻すため |
| 2026-12-16 | 測り方: カメラの設定 | 1920 × 1200、BayerGR8、AcquisitionFrameRate 50、TriggerMode Off、ExposureAuto Off・ExposureTime 10000 µs。ゲインは変えない（現在は自動） | 負荷の条件どおり。露光が自動のままだと 20 ms を超えて 50 fps が出なくなるおそれがあるため固定し、値は録画の保存値（`camera_settings.json` の `exposure_time` 10000.0）に合わせた。ゲインはフレームレートと送る量に関係しない |
| 2026-12-16 | 測り方: 受信バッファの変え方 | スクリプトでは変えない。条件と条件の間に手で `sudo ethtool -G enp7s0 rx {値}` を実行する。リンクが戻り、ptp4l が MASTER に戻ってから取り込みを始める（全カメラの PTP Slave はスクリプトの流れ (2) で確認） | 変更には sudo が要り、リンクが切れて PTP が止まるため、スクリプトの外で人が行い、復帰を確かめてから測る |
| 2026-12-16 | 測り方: テスト | カウンタを読む部分と差を計算する部分をカメラなしで動く関数にし、その部分だけ pytest で試す。結果は `tests/results/inv-003_test_result.txt` | CLAUDE.md「テスト」の保存先・ファイル名の決まりに合わせる。カメラを使う部分は実験そのもので確かめる |
| 2026-12-16 | 比べる受信バッファの値 | 2048（既定）、4096（起動スクリプトの値）、8184（NIC の最大） | 2048 と 4096 で「必要か」を、8184 で「4096 でも足りないときに最大で足りるか」を同じ実験で確かめる。4096 で取りこぼしが出たときだけ 8184 を足す分岐を criteria に書くより簡単なため |
| 2026-12-16 | 1 条件あたりの時間と回数 | 1 回 3600 秒。各値 3 回（計 9 回、9 時間）。2048・4096・8184 を 1 回ずつ測る区切り（約 3 時間）を 3 つ作り、区切りごとに値の順番を変える（具体的な順番は criteria.md で決める。下の「区切りの中の順番」の行）。1 日に 1〜2 区切りずつ進める | 普段の録画 1 回が約 1 時間（ユーザーの回答）で、実際の録画と同じ長さで取りこぼしが出ないかを確かめるため。1 回だけでは偶然と値の差を見分けにくいため 3 回。受信バッファは手で変える（3-4）ので夜通しは回せず、区切りに分ける。各区切りに 3 つの値がそろうので、日による違いが特定の値に偏らない |
| 2026-12-16 | 区切りの中の順番 | 区切り 1: 2048 → 4096 → 8184、区切り 2: 4096 → 8184 → 2048、区切り 3: 8184 → 2048 → 4096（`experiments/rx-ring-size/criteria.md` 4.1） | どの値も区切りの中の各位置（1〜3 回目）に 1 回ずつ来るようにし、時間とともに変わるもの（カメラの温度など）の影響が特定の値に偏らないようにするため。実験名 `rx-ring-size` とあわせてユーザーが承認 |
| 2026-12-16 | 合否の判定線（骨組み） | 「取りこぼしあり」= その回の InDroppedDma の増分が 1 以上（パケットの段階）。不要: 2048 の 3 回すべてで 0。必要: 2048 の 3 回のうち 1 回以上で 1 以上。そのとき値は 4096・8184 のうち 3 回すべてで 0 だった小さいほう。受信バッファでは解決しない: 8184 でも 1 回以上で 1 以上。StreamPacketLossFrameCount（フレームの欠け）は判定に使わず記録する | 再送で補えても再送そのものが負荷を増やす（販売店のメール: 再送要求がスイッチ内のパケット詰まりを積み重ねる）。InDroppedDma は受信バッファ不足で増えると考えられる直接の指標（推定）。許容の幅・カーネル層の扱い・無効にする条件は別に決める |
| 2026-12-16 | 合否の判定線: 逆転した結果の扱い（骨組みに追加） | 小さい値で 3 回すべて取りこぼしなし、かつそれより大きい値で 1 回以上取りこぼしあり、という組み合わせが 1 つでもあれば「判定不能」とし、原因を調べてから扱いを決める。それ以外は骨組みの判定（不要・必要・受信バッファでは解決しない）のまま | 受信バッファが原因なら、大きくすると取りこぼしは減るはず。逆転は受信バッファの大きさで説明できない原因があることを示す。骨組みだけでは、例えば 2048・4096 で 0、8184 で 1 以上のとき「不要」と「受信バッファでは解決しない」の両方に当たる（codex-01 の指摘 1） |
| 2026-12-16 | 合否の判定線: 許容の幅 | 設けない。InDroppedDma の増分が 1 以上なら「取りこぼしあり」 | 判定をパケットの段階にした理由（再送そのものが負荷を増やす）から、少しなら許すとする根拠がない |
| 2026-12-16 | 合否の判定線: その回を無効にする条件 | 次のどれかに当たった回は判定に使わず測り直す: (a) 取り込み中に enp7s0 のリンクが切れた (b) 開始時に全カメラが PTP Slave でなかった (c) どれか 1 台で（StreamDeliveredFrameCount + StreamPacketLossFrameCount + StreamLostFrameCount）が期待フレーム数の 99.9% 未満。期待フレーム数は、8 台がそろった後の共通の区間（約 3600 秒）について 50 × その区間の秒数とし、カウンタもその区間の増分で比べる（codex-02 の指摘で、当初の「50 × 3600 = 180000 と取り込み全体の件数」から変更） | (a) 受信バッファ以外の原因で落ちる (b) 決めた条件（PTP 有効）と違う (c) 負荷の条件（8 台・50 fps）を満たしていない。99.9% は取り込みの始めと終わりのずれを許す幅として置いた値で、強い根拠は無い |
| 2026-12-16 | 合否の判定線: カーネル層で落ちた場合 | `/proc/net/softnet_stat` の dropped や `/proc/net/snmp` の Udp RcvbufErrors・InErrors が増えても、受信バッファの判定は変えない。結果に「別の層で落ちた」と書き、別の問題として報告する | 受信バッファとは別の層の取りこぼしを示すため |
| 2026-12-17 | 固定する条件: パケットサイズ（変更） | GevSCPSPacketSize はスクリプトでは書かない。開始時の値は記録だけにし、取り込み中（区間の始まりと終わり）に 8 台とも 9000 であることを確かめる。9000 でない回は無効 (g) | IC4 の GigE ドライバが `stream_setup` のときにカメラの値を 9000 にすることを確かめた（`experiments/rx-ring-size/experiment_log.md`「パケットサイズが 9000 に変わる原因の確認」）。取り込みの前の 9012 は取り込みで使われない値だった |
| 2026-12-17 | `1-1-2048-try2` の扱い | 無効とし、区切り 1 を 2048 からやり直す（2048 → 4096 → 8184） | 取り込み中のパケットサイズが記録されていない。9000 だったという推定で有効にすると、結果を見てから扱いを決めることに近い |
| 2027-01-01 | 実験の作り直し（負荷の条件・取り込み方・時間・合否の判定線を変更） | Gen2、1920 × 1200、8 台、30 fps、Action Scheduler で同期。2048・4096・8184 を順番を入れ替えて各 3 回、1 回 5 分。取りこぼしの量・再送・フレームの欠けで比べる。基準は `experiments/rx-ring-sync/criteria.md` | Gen2 では 50 fps × 8 台（約 7.37 Gb/s）が帯域（計算値 約 6.7〜6.9 Gb/s）を超える。30 fps の同期撮影では RX 4096 でも取りこぼしが続き（bug-012）、有無だけでは値の差を見分けられない。取りこぼしの速さはほぼ一定なので 5 分で足りる（ユーザー承認） |
| 2027-01-01 | 合否の判定線（`experiments/rx-ring-sync/criteria.md` 4 章） | まず欠けたフレームの有無で比べ、決まらなければ NIC が捨てた量で比べる。捨てた量が平均で 2 割以上減り、3 回とも少なければ「変える意味がある」 | リンクが約 6 秒切れることと引き換えにする差として置いた線。根拠となるデータはない（ユーザー承認） |

## Environment

- PC: aurora2（Ubuntu、カーネル 7.0.0-44-generic）
- NIC: StarTech TB310G2（Marvell/Aquantia AQC107）、インターフェース enp7s0、ドライバ atlantic（bug-010 の DKMS パッチ版）。受信バッファの既定 2048、最大 8184
- カメラ: The Imaging Source DFK 33GR0234（GigE）× 8、DBK 33GR0234 × 1
- 同時に撮影できるカメラの最大数: 8 台。L2SW のカメラ用ポート（1000BASE-T）が 8 個しかないため（ユーザーの回答、2026-12-16）。SynchroCap の Multi View（Tab3）の上限 8 台（[feat-006](../feat-006-8cam-multi-view/)）もこれに合わせたもの。Channel Manager の登録は 9 台で、そのうち最大 8 台を同時に使う
- GigE ドライバ: ic4-gentl-driver-gigevision 1.5.2.1108
- L2SW: NETGEAR M4250-8G2XF-PoE+（8 × 1G PoE+、2 × SFP+）。PC とカメラの間はこの 1 台のみ（ユーザーの回答）。ファームウェアは 2026-12-16 に 13.0.4.14（Bootcode 1.0.0.11）から 13.0.7.7（Bootcode 1.0.0.13）に更新（目的: CE-7940 の修正。KB 000070972 は 13.0.7.6 のもので、13.0.7.7 のリリースノートは未読）。再起動の連絡を受けた時刻 15:18:18（実際のリンク断はその前の 15:18:04）、enp7s0 のリンク断 15:18:04〜15:19:27（83 s）。ptp4l は 15:19:33 に MASTER、phc2sys は 15:19:28 に s2 へ復帰（再起動なし）。15:21:41 にカメラ 7 台すべて PtpStatus Slave
  - 2026-12-16 15:33: 8 台目として `41520557`（MAC 00:07:48:b9:8e:2d、IP 10.10.10.7）を接続。IC4 で 8 台が見え、8 台とも PtpEnable True・PtpStatus Slave。enp7s0 のリンク断なし
  - 更新前の設定（2026-12-16 `show running-config` から、既定でない設定）: ポート 0/1〜0/10 すべて `mtu 9412`・`ptp clock e2e-transparent`、全体でも `ptp clock e2e-transparent`（スイッチは PTP の E2E Transparent Clock として動作）。PIM・IGMP スヌーピングの設定行は無い
  - `show ip pim`: PIM Mode None、vlan 1 Disabled。`show igmpsnooping`: Admin Mode Enable、VLAN 1 で有効、IGMP-Plus Enabled、Fast Leave Enabled、Report Suppression Disabled（既定値のまま）。13.0.7.6 の既知の問題（PIM と IGMPv2 スヌーピングの併用）の条件には当たらない

## Related Issues

- [bug-010](../bug-010-atlantic-phc-time-jump/): 起動スクリプトのリンク断が、bug-010 の実機確認（フェーズ2）に影響した

## 調査メモ

### カメラから読み取った値（2026-12-16）

IC4 で各カメラを開き、プロパティを読んで閉じた（設定は変えていない）。見えたのは 7 台で、`41520557` と `41520558` は見えなかった。7 台とも次の値で同じだった。

| プロパティ | 値 | 範囲 |
|---|---|---|
| Width × Height | 1920 × 1200 | 最大 1920 × 1200（センサーと同じ） |
| PixelFormat | BayerGR8 | 選べるもの: Mono8, BayerGR8, BayerGR12Packed, BayerGR16, BGR8, YUV422_8, YCbCr411_8, YCbCr411_8_CbYYCrYY |
| AcquisitionFrameRate | 15.0 Hz | 1.0〜50.0 Hz（いまの解像度・ピクセル形式での範囲） |
| TriggerMode | Off | |
| DeviceLinkThroughputLimitMode | Off（送信量の制限なし） | |
| DeviceLinkThroughputLimit | 125000000 B/s（1 Gbps） | 1000000〜125000000 B/s |
| GevSCPSPacketSize | 9012 B（取り込みの前の値。取り込みのときは IC4 のドライバが 9000 にする。下の「パケットサイズ」） | 576〜16364 B |
| PayloadSize（1 フレームの大きさ） | 2304000 B（= 1920 × 1200 × 1 B） | |

分かったこと:

- 1920 × 1200、BayerGR8 のとき、AcquisitionFrameRate の設定範囲の上限は 50.0 Hz。これは設定できる値の範囲であり、50 fps で実際に撮れること・送れることを示すものではない（未確認）
- 仮に 1920 × 1200、BayerGR8、50 fps で送ると、画像データは 2304000 B × 50 = 115200000 B/s = 921.6 Mbps（パケットのヘッダを含まない計算）
- 送信量の制限は切ってある
- 他のピクセル形式（BayerGR16 など）での最大 fps は読んでいない。ピクセル形式を変えないと読めないため
- 設定できる最大 fps で、カメラが実際にその量を送り続けるかは、まだ測っていない

### パケットサイズ（2026-12-17）

- 2026-12-17 09:38、8 台の GevSCPSPacketSize が 9000 だった（2026-12-16 17:04 は 9012）。L2SW のログに、カメラのポートのリンク断や PoE の電源断は無い
- 05520129 で確かめた: 9012 を書いた後、`stream_setup` の直後に 9000 になり、取り込み中・停止後・開き直した後も 9000。ドライバのログ（`IC4_GENTL_GEV_DEBUG=1`）に、`stream_setup` のときの `Opening StreamChannel ... max_pckt_size=9000 payload_size=2304000` がある
- ドライバ `libic4-gentl-gev.cti` に、パケットサイズを決め直す処理の文字列（`StreamChannel, testing packet size of s={}, min={}, max={}`、`DeviceStreamChannelNegotiatePacketSize`）がある。9000 をどう決めるか（固定の上限か、MTU などから求めるか）は未確認
- SynchroCap の録画も同じ呼び出しを使うため、9000 で取り込んでいると考える（SynchroCap では確かめていない）。取り込みの前に 9012 を書いたのが何かは分からない

### データシートの最大フレームレート（2026-12-16）

- 出典: The Imaging Source「DFK 33GR0234 Data Sheet」（PDF、作成日 2024-11-26、4 ページ）。https://s1-dl.theimagingsource.com/api/2.5/packages/documentation/datasheet/ds_dfk33gr0234/163d9da2-cd28-5b14-8617-2e369d179dcc/ds_dfk33gr0234.en_US.pdf
- 記載: 「delivers 50 frames per second with a resolution of 1920x1200」、Quick Facts の「Frame Rate at Full Resolution: 50」
- ピクセル形式ごとのフレームレートの記載は無い。データシートは、詳しくは機種ごとの Technical Reference Manual を見るよう案内している（未読）
- 「1920x1200、BayerGR8 で最大 15 fps」というユーザーの記憶は、このデータシートでは確かめられなかった
- 関連する記録: 7 台のカメラの現在の設定はいずれも 15 fps。bug-004 では、30 fps の設定で Action Scheduler の間隔が 32 ms のとき、実際のフレーム間隔が約 64 ms（実質 15 fps）になった。feat-006 では 1920x1080・BayerGR8・30 fps の 8 台で録画している
- データシートの 50 fps が、この環境（PoE スイッチ経由、8 台同時）で実際に出るかは未確認

### Technical Reference Manual の最大フレームレート（2026-12-16）

- 出典: 「DFK 33GR0234 Technical Reference Manual」（PDF、作成日 2023-12-11、48 ページ。ユーザーの提示、販売店のサイト https://www.argocorp.com/cam/Gige/DxK23_TIS/common/pdf/trmdfk33gr0234.en_US.pdf ）。`pdftotext` でページの文字を取り出して確認した
- 17 ページ「5.1.3 Frame Rate」: 最大フレームレートはピクセル形式・解像度・読み出しモードで決まる。8-Bit Bayer Raw の最大フレームレート: 1920 × 1200 で 50、1920 × 1080 で 55、640 × 480 で 242
- 18 ページ（同じ節の続き）: 12-Bit Packed Bayer Raw 1920 × 1200 で 33、16-Bit Bayer Raw 1920 × 1200 で 25、YUV 4:2:2 1920 × 1200 で 25
- 1920 × 1200、BayerGR8 の最大は 50 fps で、カメラから読んだ AcquisitionFrameRate の上限 50.0 Hz と一致する
- 同じ 17 ページの解像度の表は最大 2592 × 1944 となっており、センサー（1920 × 1200）と合わない。マニュアルの記載の誤りとみられる（フレームレートの表とは関係しない）

### 受信の取りこぼしのカウンタ（2026-12-16、atlantic のソースで確認）

ソース: `/usr/src/atlantic-ptpfix-7.0.0-44.44/`（bug-010 の DKMS パッチ版。カウンタの処理はパッチで変えていない）

- `ethtool -S` の InDroppedDma は `stats->dpc`（`aq_nic.c:1061`）。`dpc` は NIC のレジスタ「rx dma drop packet counter」（`HW_ATL_RPB_RX_DMA_DROP_PKT_CNT_ADR` = 0x6818、`hw_atl_llh.c:143`）の値で、ドライバは定期的に読み、増分を足し上げている（`hw_atl_utils.c` の `hw_atl_utils_update_stats` の `AQ_SDELTA(dpc)`。増分が負のときは足さない）
- `ip -s link` の RX dropped も同じ `dpc`（`aq_nic.c:1090`）
- `ip -s link` の missed・fifo・overrun は、このドライバは設定しない（`aq_nic_update_ndev_stats` に無い）。常に 0 で、取りこぼしの判断には使えない
- InDroppedDma が受信バッファの空きが尽きたときに増えるというのは、レジスタ名とコードからの推定。ハードウェアの仕様書では確かめていない
- 訂正: bug-010 の experiment_log「A-1 の調査」の 4 で「missed・fifo・overrun はすべて 0」と書いたが、これらは常に 0 であり意味が無い

### SynchroCap の Action Scheduler の設定と、録画で使っている値（2026-12-16）

- `src/synchroCap/recording_controller.py`: 録画では TriggerSelector FrameStart、TriggerSource Action0、TriggerMode On にし、ActionSchedulerInterval を `round(1_000_000 / trigger_interval_fps)` µs に設定する（425〜471 行）。撮影の間隔は Action Scheduler の間隔で決まり、AcquisitionFrameRate はカメラ側の上限として別に設定される
- `~/.local/share/synchroCap/camera_settings.json`（Tab2 の保存値）: 9 台とも `frame_rate` 50.0、`trigger_interval_fps` 30.0、`exposure_auto` Off、`exposure_time` 10000.0。実際の録画は「AcquisitionFrameRate 50、Action Scheduler 30 fps、露光 10 ms 固定」で行っている
- bug-004: AcquisitionFrameRate 30（33.3 ms）に対して Action Scheduler の間隔 32 ms のとき、実際の間隔が約 64 ms（実質 15 fps）になった。対策は AcquisitionFrameRate を Action Scheduler より高くすること
- したがって、Action Scheduler で 50 fps（間隔 20000 µs）にするには AcquisitionFrameRate を 50 より高くする必要があると考えられるが、1920 × 1200・BayerGR8 での上限は 50.0（カメラから読んだ値、Technical Reference Manual 17 ページ）。間隔と上限が等しい場合に 50 fps が出るかは確かめていない
