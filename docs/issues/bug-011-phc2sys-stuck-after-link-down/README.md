# bug-011: GM のリンク断の後、phc2sys が同期に戻らなくなる

- **Status**: In Progress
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
| PTP 構成 | `ptp4l-gm.service`（`ptp4l -i enp7s0 -f /etc/ptp4l-gm.conf -m`）、`phc2sys-gm.service`（`phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`、`Restart=on-failure`、`RestartSec=5`） |
| ネットワーク | enp7s0 → L2SW（PoE）→ カメラ |

## 再現手順

1. `ptp4l-gm` と `phc2sys-gm` が動いていて、phc2sys が s2・|offset| < 1 µs で同期している状態にする
2. PC（enp7s0）とカメラをつなぐ L2SW（PoE 給電、PTPv2 の Transparent Clock 対応）の電源を入れ直す（電源を切って入れる）。L2SW は電源を入れてからポート間で通信できるようになるまで 1〜3 分程度かかり、enp7s0 のリンクは約 1 分落ちる（2026-12-09 の 3 回は 65.3〜67.5 秒。カーネルのログの `link change` の時刻の差）。ケーブルを抜く方法では試していない。`ip link set down` や `ethtool -G` は使わない（I/F が閉じて PHC が作り直され、別の経路になる）
3. リンクが戻ってから 5 分待ち、phc2sys のログを見る:

   ```bash
   journalctl -u phc2sys-gm --no-pager -o short-iso --since "-10min" | grep -E "offset|clockcheck" | tail -20
   ```

4. 再現すると、s0・`freq -900000000` のまま、毎秒 `clockcheck: clock jumped backward or running slower than expected!` が出続け、offset が毎秒約 +53 µs ずつ増える
5. 復旧: `sudo systemctl restart phc2sys-gm`（3 秒程度で s2 に戻る。2 回確認済み）

再現は確率的で、これまで 3 回のリンク断のうち 2 回で再現した。

## 観測結果（2026-12-09）

詳細とログは bug-010 の `experiments/fix-verification/experiment_log.md`（「測定区間の後に観測した事象」以降）と、同じフォルダの `linkdown_*.log`・`repro1_*`・`repro2_*` にある。

| リンク断 | 長さ | リンク断の間に s0 に落ちた時点 | 結果 |
|---|---|---|---|
| 10:07:59（L2SW 再起動） | 67.5 秒 | 約 4 秒後 | 止まった |
| 13:39:51（L2SW 再起動） | 65.3 秒 | 落ちなかった | 復帰の約 15 秒後に収束 |
| 13:46:45（L2SW 再起動） | 66.9 秒 | 28 秒後 | 止まった |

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

- リンク断の間に PHC の読み値がほぼ進まない（1 標本ごとに約 −1.024 s ずつ offset が変わる）理由と、13:47:13 に PHC の読み値が 1 標本で約 1 秒進んだ理由（FW・ハードウェアの内部）
- リンク復帰後に FW が周波数の補正を初期化する仕組み
- 修正前のドライバでも同じになるか（ソースの上ではパッチは原因に関わらない。実機では確かめていない）

## 影響

- 止まっている間、GM の PHC はシステム時計に追従しない。カメラは GM の PHC に同期するので、カメラ同士の同期は保たれる可能性が高いが、PHC とシステム時計の差は広がり続ける。SynchroCap の録画がこの差の影響を受けるかは確かめていない
- `ptp4l-gm` は MASTER のまま、`phc2sys-gm` も active のままなので、サービスの状態では気づけない
