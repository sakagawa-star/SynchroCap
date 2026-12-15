# bug-011: GM のリンク断の後、phc2sys が同期に戻らなくなる

- **Status**: Closed
- **Type**: Bug
- **作成日**: 2026-12-09
- **関連要求**: `docs/requirements.md` §2.1 PTP 構成（PC が PTP グランドマスター）
- **関連案件**: bug-010（発見の経緯。bug-010 の実機確認の途中で見つかった）

## 概要

開発機（aurora2）で PTP グランドマスター（GM）に使っている NIC（enp7s0）のリンク（キャリア）が約 1 分落ちると、
リンクが戻った後も `phc2sys-gm` が同期（s2）に戻らず、s0 のまま止まることがある。
止まっている間は PHC がシステム時計に追従せず、PHC とシステム時計の差が毎秒約 +53 µs（1 時間で約 0.19 秒）ずつ広がり続ける。
`ptp4l-gm` は落ちず、リンク復帰の約 7 秒後に MASTER に戻るため、`pmc` やサービスの状態では異常に気づけない。

### 環境

| 項目 | 値 |
|------|-----|
| PC | Alienware 16X Aurora（ノートPC）、aurora2 |
| NIC | StarTech TB310G2（Thunderbolt 接続 10GbE、AQC107）、enp7s0、FW 3.1.121 |
| ドライバ | atlantic の修正版（bug-010 の DKMS `atlantic-ptpfix`、srcversion `1F0782E00FFA52111CF4E39`） |
| カーネル | 7.0.0-44-generic |
| linuxptp | 4.0-1ubuntu1.1 |
| PTP 構成 | `ptp4l-gm.service`（`ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`）、`phc2sys-gm.service`（`phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`、`Restart=on-failure`、`RestartSec=5`）。不具合が起きた 2026-12-09 の時点の構成（phc2sys は既定の設定）。2026-12-10 16:00:57 以降の開発機は、max_frequency の実験のため設定を変えたままである（下の「再現手順」の注意を参照） |
| ネットワーク | enp7s0 → L2SW（PoE）→ カメラ |

## 再現手順

0. phc2sys が既定の設定（`max_frequency` の設定ファイルなし）で動いていることを確かめる: `systemctl show phc2sys-gm -p ExecStart --no-pager` の出力に `-f /etc/phc2sys-gm.conf` が含まれていないこと。修正（`investigation.md` 1.3。案 D）の後の開発機は、ユニットファイル `/etc/systemd/system/phc2sys-gm.service` の `ExecStart` に `-f /etc/phc2sys-gm.conf`（`max_frequency 1000000`）が入っている。この状態は不具合が起きたときと条件が違うので、元の不具合の再現にはならない。再現するには、`ExecStart` から `-f /etc/phc2sys-gm.conf` を外して `sudo systemctl daemon-reload` と `sudo systemctl restart phc2sys-gm` をする（再現の後は元に戻す）。（2026-12-10〜14 の実験の間は、ユニットファイルを変えず、ドロップイン `/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf` で `-f` を付け外ししていた。修正で消した）
1. `ptp4l-gm` と `phc2sys-gm` が動いていて、phc2sys が s2・|offset| < 1 µs で同期している状態にする
2. PC（enp7s0）とカメラをつなぐ L2SW（PoE 給電、PTPv2 の Transparent Clock 対応）の電源を入れ直す（電源を切って入れる）。L2SW は電源を入れてからポート間で通信できるようになるまで 1〜3 分程度かかり、enp7s0 のリンクは約 1 分落ちる（2026-12-09 の 3 回は 65.3〜67.5 秒。カーネルのログの `link change` の時刻の差）。ケーブルを抜く方法では試していない。`ip link set down` や `ethtool -G` は使わない（I/F が閉じて PHC が作り直され、別の経路になる）
3. リンクが戻ってから 5 分待ち、phc2sys のログを見る:

   ```bash
   journalctl -u phc2sys-gm --no-pager -o short-iso --since "-10min" | grep -E "offset|clockcheck" | tail -20
   ```

4. 再現すると、s0・`freq -900000000` のまま、毎秒 `clockcheck: clock jumped backward or running slower than expected!` が出続け、offset が毎秒約 +53 µs ずつ増える
5. 復旧: `sudo systemctl restart phc2sys-gm`（3 秒程度で s2 に戻る。2 回確認済み）

2026-12-09 の 3 回のリンク断のうち 2 回で再現した。ただし 3 回は条件がそろっていない（下の「観測結果」の条件の表）。同じ条件で繰り返したときに再現する割合は確かめていない（2026-12-11 訂正: 当初は「再現は確率的」と書いていた）。

## 観測結果（2026-12-09）

詳細とログは bug-010 の `experiments/fix-verification/experiment_log.md`（「測定区間の後に観測した事象」以降）と、同じフォルダの `linkdown_*.log`・`repro1_*`・`repro2_*` にある。

| リンク断（2026-12-09、T_down） | 長さ | リンク断の間に s0 に落ちた時点 | 結果 | phc2sys のログ |
|---|---|---|---|---|
| 10:07:59 | 67.5 秒 | 5.5 秒後（10:08:05） | 止まった | `linkdown_phc2sys_01.log` |
| 13:39:51 | 65.3 秒 | 落ちなかった | 復帰の約 15 秒後に収束 | `repro1_phc2sys.log` |
| 13:46:45 | 66.9 秒 | 28 秒後（13:47:13） | 止まった | `repro2_phc2sys.log` |

3 回の条件（2026-12-11 追記。出典は bug-010 の `experiments/fix-verification/experiment_log.md` と、このブートの journal の sudo の記録・ptp4l-gm と phc2sys-gm のログ）:

| 条件 | 10:07:59 の回 | 13:39:51 の回 | 13:46:45 の回 |
|---|---|---|---|
| phc2sys の起動コマンドと設定 | `/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`（`-f` なし）。設定はすべて linuxptp v4.0 の組み込みの値で、本件に関わるのは `max_frequency` 900000000 ppb（`config.c` 291 行）、`sanity_freq_limit` 200000000 ppb（323 行）、`step_threshold` 0.0（330 行）。根拠: ユニットファイル `/etc/systemd/system/phc2sys-gm.service`（ExecStart は上のコマンド、最終変更 2026-02-13 21:59）。`-f` を足すドロップイン `/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf` の作成は 2026-12-10 16:00:57、`/etc/phc2sys-gm.conf` の作成は 2026-12-10 15:52:50 で、どちらも 3 回より後。当時のプロセスの起動引数（`ps`）は記録していないので、ファイルの時刻からの推定 | 左と同じコマンド・設定（根拠も同じ） | 左と同じコマンド・設定（根拠も同じ） |
| ブート | ブート ID `0c1a29b2f7454ee084896ce7a696d3e4`（2026-12-08 16:57:18 起動。`journalctl --list-boots`） | 左と同じブート | 左と同じブート |
| ドライバ | atlantic の修正版（bug-010 の DKMS `atlantic-ptpfix`、srcversion `1F0782E00FFA52111CF4E39`）。このブートでのドライバの読み込みは 2026-12-08 16:57:20 の 1 回だけで、読み込み直しはない（カーネルログ）。srcversion は 2026-12-11 に `/sys/module/atlantic/srcversion` で確認した値 | 左と同じドライバ | 左と同じドライバ |
| ptp4l | `ptp4l-gm.service` の PID 2513（`/usr/sbin/ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`）。このブートで `ptp4l-gm` の起動は 2026-12-08 16:57:26 の 1 回だけ。各回の時刻の ptp4l のログはすべて `ptp4l[2513]`。`/etc/ptp4l-gm.conf` の最終変更は 2026-02-18 | 左と同じプロセス | 左と同じプロセス |
| phc2sys のプロセス | PID 201151。2026-12-09 09:27:28 の `ethtool -G`（SynchroCap の起動スクリプト `~/bin/start_camera_aurora2.sh` が実行。PHC が作り直される）で一度終了し、09:27:34 に systemd が再起動したもの | PID 211315。2026-12-09 12:36:11 に `systemctl restart` で起動 | PID 211315（13:39:51 の回のリンク断から戻った約 6 分後。リンク復帰は 13:40:57） |
| リンク断の起こし方 | 記録なし（bug-010 の実験ログに「ユーザーの L2SW 再起動の時刻と合う（時刻は照合していない）」とだけある） | ユーザーが L2SW を再起動（13:40 頃と報告） | 記録なし（bug-010 の実験ログに「方法は未記録」） |
| L2SW の電源を切っていた時間 | 測っていない | 測っていない | 測っていない |
| phc2sys への strace の接続（`-e trace=clock_adjtime`） | なし | あり（13:39:37 から） | あり（13:46:35 から。リンク断の 10 秒前） |
| SynchroCap・カメラの稼働 | 未確認（09:27:28 と 09:29:01 に起動スクリプトの実行記録あり） | 未確認 | 未確認 |
| それまでの NIC の PCIe エラー（`PCIe Bus Error: severity=Correctable`、カーネルログ） | このブートでまだ出ていない | 2026-12-09 11:50:47、11:52:03、12:52:53 の 3 回が、この回より前に出ている | 13:39:51 の回と同じ（13:39:51〜13:46:45 の間には出ていない） |

PCIe のエラーがリンク断の結果に影響したかどうかは確かめていない。

この 3 回の記録の使い方（2026-12-11 追記）:

- この 3 回を取り上げるのは、このブートの中で「phc2sys が既定の設定で同期しているときに、enp7s0 のリンクが切れた」記録がこの 3 回しかないためである。代表的な回だから、または条件をそろえて取った回だから、ではない
  - このブートの enp7s0 のリンク断は 6 回（カーネルログの `link change`）。既定の設定のときが 4 回で、そのうち 2026-12-09 09:27:28 の 1 回は `ethtool -G` で PHC が作り直された別の経路なので外した。残りがこの 3 回。あとの 2 回は設定を変えた後の max_frequency の実験の試行 1・2
  - このブートより前のブートは調べていない
- 使ってよい用途: (a) 既定の設定で不具合が実際に起きた証拠（2 回止まったことはログで確かめられる）、(b) clockcheck の判定の計算（`analysis/ccreplay.py`）の検証（計算は標本の値だけで決まるので、条件がそろっていなくてもログとの一致で確かめられる。警告 1,022 回で一致）
- 使わない用途: (c) 止まる割合の見積もり、(d) 設定を変えた後の試行と比べる基準、(e) 例外の標本の周期の反例。どれも、上の表のとおり条件がそろっておらず回数も少ないので、根拠にならない。(c)・(d) に当たるものは、作り直す実験の対照試行（既定の設定、strace なし、L2SW の電源を切っていた時間を測る）で取る

2026-12-11 訂正: 当初、表の 3 回すべてに「L2SW 再起動」と書いていたが、記録で裏付けられるのは 13:39:51 の回だけである。また、10:07:59 の回の s0 に落ちた時点を「約 4 秒後」と書いていたが、最初の clockcheck の失敗は 10:08:05.484 で、リンク断（10:07:59.942）の 5.5 秒後である。

分かっていること:

- リンク断の間、phc2sys が読む PHC の値はほぼ止まる（offset が標本ごとに約 −1.024 s 変わる）。リンクが戻ると offset は数十 µs 以内に戻る（ドライバがリンクの変化のたびに PHC の時刻をシステム時計に合わせ直すため。2026-12-10 にソースで確認。`investigation.md` の P3）
- phc2sys のサーボはリンク断の間に上限まで振り切れ、ログで `freq -900000000`、カーネルには +900000000 ppb を書く（phc2sys のログの freq とカーネルの値は符号が逆。`phc_ctl` と strace で確認）
- 止まるかどうかの分かれ目は、**リンク断の間に clockcheck が失敗して s0 に落ちるか**:
  - 落ちなかった回: phc2sys は毎秒補正を書き続け（strace で確認）、リンク復帰後はその補正が効いて回復した
  - 落ちた回: その時点から補正の書き込みが 0 回になった（strace で確認）。リンク断の間に書いた補正は PHC に反映されない。リンク復帰後の PHC は補正なしの速さで進むので、clockcheck は記憶している +900000000 ppb と合わずに毎秒失敗し、サーボは毎秒リセットされて s0 から出られない
- linuxptp v4.0 のソース（上流）: clockcheck の失敗で `servo_reset()`。リセット後の 1 標本目は必ず s0 で、s0 では `clockadj_set_freq()` を呼ばない。clockcheck の期待値は `clockadj_set_freq()` 成功時にしか更新されない（2026-12-10 に上流 v4.0 のソースを読んで確認。ディストリの変更に clockcheck に関わるものは無い。`investigation.md` 1.2）
- リンク復帰後の FW・ドライバは補正を受け付ける（止まった状態で `phc_ctl freq -53150` を書くと、PHC のずれの広がりがほぼ止まった）
- bug-010 のパッチ（負の `adj_fns_val` の切り詰め）は、計算モデルの上では ±900000000 ppb で働かない。ただし、修正前のドライバで同じ動きになるかは実機で確かめていない

- clockcheck がどの標本で失敗するかは、clockcheck の判定をログの値で計算し直すことで、3 回のリンク断の警告 1,022 回すべてと一致した（2026-12-10。`analysis/ccreplay.py`、`investigation.md` 1.2）
- リンク復帰後、PHC の周波数の補正は 0 に戻っている（止まった状態の PHC のずれが補正なしの速さと同じ）。ドライバはリンクの変化で周波数を書かないので、FW 側で初期化されている

分かっていないこと:

- リンク断の間に PHC の読み値がほぼ進まない（1 標本ごとに約 −1.024 s ずつ offset が変わる）理由と、ときどき PHC の読み値が 1 標本で約 1 秒進む標本（例外の標本。2026-12-09 の 10:08:26、13:47:13。1 回のリンク断で 2 個出た回は間隔 44.029 秒）が来る理由（FW・ハードウェアの内部）。13:39:51 の回に例外の標本が 1 個も来なかった理由（`investigation.md` 1.2 の P1）
- リンク復帰後に FW が周波数の補正を初期化する仕組み
- 修正前のドライバでも同じになるか（ソースの上ではパッチは原因に関わらない。実機では確かめていない）

## 影響

- 止まっている間、GM の PHC はシステム時計に追従しない。カメラは GM の PHC に同期するので、カメラ同士の同期は保たれる可能性が高いが、PHC とシステム時計の差は広がり続ける。SynchroCap の録画がこの差の影響を受けるかは確かめていない
- `ptp4l-gm` は MASTER のまま、`phc2sys-gm` も active のままなので、サービスの状態では気づけない
