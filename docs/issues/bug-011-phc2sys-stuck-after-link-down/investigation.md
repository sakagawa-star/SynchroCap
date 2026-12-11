# bug-011: 調査・修正計画

## イテレーション1 (2026-12-10)

本案件はアプリ（`src/`）のコードではなく、開発機（aurora2）の PTP グランドマスター（GM）の時刻同期（linuxptp の phc2sys と NIC ドライバ atlantic）の不具合を扱う。

本イテレーションでは、原因分析（1.1・1.2）までを書く。修正方針（1.3〜1.5）は、ユーザーの判断を受けてから書く（「1.3 修正内容」を参照）。

## 1.1 不具合の特定

### 対応する要求ID

- `docs/requirements.md` §2.1 PTP 構成:
  > - PC が PTP グランドマスター
  > - カメラが PTP Slave
  > - 録画開始は Action Scheduler（Action0）で制御する
- GM の時計（NIC の PHC）は、phc2sys によってシステム時計に合わせることで正しい時刻になる（README.md「PTP」の手順）。phc2sys が止まると、PHC はシステム時計から毎秒約 53 µs ずつ離れていき、GM の配る時刻が正しい時刻から離れ続ける

### 対応する設計セクション

- `README.md`「PTP」の手順（ptp4l を GM として起動し、`phc2sys -s CLOCK_REALTIME -c <NIC> -O 0 -w` でシステム時計 → PHC の向きに同期する）
- アプリの機能設計書（`docs/feature_design.md`）には、GM 側の時計の扱いの記述は無い。本不具合はアプリの設計の範囲外（OS・ドライバ・linuxptp の層）である

### 現在の動作

再現手順・環境・観測結果は、本案件フォルダの `README.md` を参照。要約:

1. `ptp4l-gm.service` と `phc2sys-gm.service`（`phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w`）が動き、phc2sys が s2 で同期している
2. GM の NIC（enp7s0）のリンクが約 1 分落ちる（2026-12-09 の 3 回のうち、起こし方の記録があるのは 13:39:51 の回の L2SW の再起動だけ。3 回の条件は `README.md`「観測結果」の条件の表を参照。2026-12-11 訂正: 当初は 3 回とも「L2SW の再起動」と書いていた）
3. リンクが戻った後も、phc2sys が s0 のまま戻らないことがある。2026-12-09 の 3 回のリンク断のうち 2 回（10:07:59、13:46:45）で起きた。13:39:51 の回は戻った
4. 止まっている間、phc2sys は PHC に補正を書かず、PHC とシステム時計の差は毎秒約 +53 µs ずつ広がる。`sudo systemctl restart phc2sys-gm` で約 3 秒で s2 に戻る

### 期待する動作

リンクが戻った後、phc2sys が自動で s2 に戻り、PHC がシステム時計に追従する（README.md「PTP」の手順の構成が、リンク断の後も保たれる）。

### エラーメッセージ

止まっている間、phc2sys は毎秒次の 2 行を出す（`journalctl -u phc2sys-gm`。13:47:14 の例）:

```
phc2sys[211315]: [75000.294] clockcheck: clock jumped backward or running slower than expected!
phc2sys[211315]: [75000.295] enp7s0 sys offset -27666580516 s0 freq -900000000 delay  15589
```

トレースバックは無い（プロセスは落ちず、`systemctl` では active のまま）。

## 1.2 原因分析

### 結論

phc2sys が止まるのは、**phc2sys の自己チェック（clockcheck）が、実際には PHC に効かなかった補正値（+900000000 ppb）を基準にして、毎秒失敗し続けるため**である。
この状態は、次の 4 つの性質が重なると起きる。

| # | 性質 | どこの動作か | 確認方法 |
|---|---|---|---|
| P1 | リンク断の間、phc2sys が読む PHC の値がほぼ進まない | NIC のハードウェア・FW | 実機ログ（下記） |
| P2 | clockcheck は、前回チェックした時点から PHC が 0 以上 1 秒未満しか進んでいない標本ではチェックを飛ばし、基準点も更新しない。チェックで失敗するとサーボをリセットし、リセット後は補正を書かない。clockcheck が覚えている補正値は、補正を書いたときにしか更新されない | linuxptp（phc2sys） | ソース読解（下記）と、ログでの再現 |
| P3 | ドライバは、リンクの状態が変わるたびに PHC の時刻をシステム時計に合わせ直す（周波数には触れない） | atlantic ドライバ（修正前から同じコード） | ソース読解（下記）と、実機ログ |
| P4 | リンクが戻った後、PHC の周波数の補正は 0（補正なしの速さ）になっている | NIC の FW（ドライバはリンクの変化で周波数を書かない） | 実機測定（下記） |

リンク断の間に clockcheck が一度失敗すると（P1・P2）、phc2sys は s0 に落ちて補正を書かなくなり、clockcheck の基準は +900000000 ppb（PHC を 1.9 倍の速さにする値）のまま残る。
リンクが戻ると、PHC は時刻を合わせ直されたうえで（P3）補正なしの速さで進む（P4）。
1.9 倍を期待している clockcheck から見ると PHC は遅すぎるので、毎秒失敗してサーボがリセットされ、s0 から出られない。

### 原因箇所

#### linuxptp v4.0（P2）

調べたソースは上流の v4.0 タグ（`https://github.com/richardcochran/linuxptp/archive/refs/tags/v4.0.tar.gz`、sha256 `d27d5ef296bb3d285e22e69f75ae023b4b42a2f4655130d6d390d8afcbc3d933`）。
開発機の `4.0-1ubuntu1.1` は、`/usr/share/doc/linuxptp/changelog.Debian.gz` によると、上流 4.0 に PTP 2.0 の通知の許可と `timemaster.conf` のパス修正を加えたもので、clockcheck・phc2sys のサーボ処理に関わる変更は記載されていない。

`clockcheck.c`:

```c
#define CHECK_MIN_INTERVAL 1000000000    /* 26 行 */
#define CHECK_MAX_FREQ 900000000         /* 27 行 */

int clockcheck_sample(struct clockcheck *cc, uint64_t ts)   /* 62 行 */
{
	...
	if (!cc->freq_known)
		return ret;

	interval = (int64_t)ts - cc->last_ts;
	if (interval >= 0 && interval < CHECK_MIN_INTERVAL)      /* 80 行: 0〜1 秒未満は飛ばす。last_ts は更新しない */
		return ret;

	clock_gettime(CLOCK_MONOTONIC, &now);
	mono_ts = now.tv_sec * 1000000000LL + now.tv_nsec;
	mono_interval = (int64_t)mono_ts - cc->last_mono_ts;

	if (mono_interval < CHECK_MIN_INTERVAL)                   /* 87 行 */
		return ret;

	if (cc->last_ts && cc->max_freq <= CHECK_MAX_FREQ) {      /* 90 行 */
		max_foffset = 1e9 * (interval /
				     (1.0 + cc->min_freq / 1e9) /
				     mono_interval - 1.0);
		min_foffset = 1e9 * (interval /
				     (1.0 + cc->max_freq / 1e9) /
				     mono_interval - 1.0);

		if (min_foffset > cc->freq_limit) {
			pr_warning("clockcheck: clock jumped forward or"
					" running faster than expected!");
			ret = 1;
		} else if (max_foffset < -cc->freq_limit) {
			pr_warning("clockcheck: clock jumped backward or"
					" running slower than expected!");
			ret = 1;
		}
	}

	cc->last_mono_ts = mono_ts;
	cc->last_ts = ts;
	cc->max_freq = cc->min_freq = cc->current_freq;           /* 111 行 */

	return ret;
}

void clockcheck_set_freq(struct clockcheck *cc, int freq)    /* 116 行 */
{
	if (cc->max_freq < freq)
		cc->max_freq = freq;
	if (cc->min_freq > freq)
		cc->min_freq = freq;
	cc->current_freq = freq;
	cc->freq_known = 1;
}
```

- チェックでは、前回のチェックからの PHC の進み（`interval`）を CLOCK_MONOTONIC の進み（`mono_interval`）と比べる。その間に書いた補正値の範囲（`min_freq`〜`max_freq`）のどれでも説明できないほど速いか遅いと失敗とする。許容幅 `freq_limit` は既定 200000000 ppb（`config.c` 323 行 `sanity_freq_limit`。本構成では変えていない）
- `clockcheck_reset()`（54 行）は `clockcheck_create()` からしか呼ばれない。サーボをリセットしても `current_freq` は残る

`phc2sys.c` の `update_clock()`（528 行〜）:

```c
	if (clock->sanity_check && clockcheck_sample(clock->sanity_check, ts))   /* 548 行 */
		servo_reset(clock->servo);

	ppb = servo_sample(clock->servo, offset, ts, 1.0, &state);
	clock->servo_state = state;

	switch (state) {
	case SERVO_UNLOCKED:            /* s0: 何も書かない */
		break;
	...
	case SERVO_LOCKED:
	case SERVO_LOCKED_STABLE:
		...
		if (clockadj_set_freq(clock->clkid, -ppb)) {
			goto servo_unlock;
		}
		...
		if (clock->sanity_check)
			clockcheck_set_freq(clock->sanity_check, -ppb);  /* 575 行: 書いたときだけ基準を更新 */
		break;
	}
```

- 本構成（`-s CLOCK_REALTIME -c enp7s0`）では、PHC の読み取りに「reversed sysoff」（745〜763 行）を使う。`ts` は PHC の読み値になる（`ts += offset` で、システム時計の時刻に PHC − システム時計を足すため）
- サーボのリセット後、1 標本目は必ず `SERVO_UNLOCKED`（s0）になり、補正を書かない。s0 を抜けるには、clockcheck に失敗しない標本が続く必要がある
- ログの `freq` はサーボの出力 ppb で、カーネルに書くのは `-ppb` である。ログの `freq -900000000` は、カーネルに +900000000 ppb を書いたことを意味する（2026-12-09 に `phc_ctl` と strace で確認。bug-010 の `experiments/fix-verification/experiment_log.md`）

#### atlantic ドライバ（P3）

ソースは `/usr/src/atlantic-ptpfix-7.0.0-44.44/`（bug-010 の DKMS。パッチは `hw_atl/hw_atl_b0.c` の `hw_atl_b0_mac_adj_param_calc()` の切り詰め 1 か所だけで、以下の箇所は修正前のドライバと同じ）。

`aq_nic.c` の `aq_nic_update_link_status()`:

```c
	if (self->link_status.mbps != self->aq_hw->aq_link_status.mbps) {   /* 168 行 */
		netdev_info(self->ndev, "%s: link change old %d new %d\n", ...);
		...
		if (self->aq_ptp) {
			aq_ptp_clock_init(self);                                   /* 175 行 */
			aq_ptp_tm_offset_set(self,
					     self->aq_hw->aq_link_status.mbps);
			aq_ptp_link_change(self);
		}
```

`aq_ptp.c`:

```c
void aq_ptp_clock_init(struct aq_nic_s *aq_nic)    /* 1142 行 */
{
	struct aq_ptp_s *aq_ptp = aq_nic->aq_ptp;
	struct timespec64 ts;

	ktime_get_real_ts64(&ts);
	aq_ptp_settime(&aq_ptp->ptp_info, &ts);        /* PHC の時刻をシステム時計に合わせる */
}
```

- リンクが落ちたとき（`old 10000 new 0`）と戻ったとき（`old 0 new 10000`）の両方で、PHC の時刻をシステム時計に合わせ直す。`aq_ptp_tm_offset_set()` はタイムスタンプの補正値の設定、`aq_ptp_link_change()` は外部入力の監視の開始・停止で、どちらも周波数には触れない
- PHC の読み値は、PHY（PCS）のカウンタにドライバが持つずれ（`ptp_clk_offset`）を足した値である（`hw_atl_b0.c` の `hw_atl_b0_get_ptp_ts()`、1223 行）。周波数の補正は FW への要求で行い（`hw_atl_b0_adj_clock_freq()`、1311 行）、`aq_ptp_adjfine()` は要求の結果を見ずに 0 を返す（278 行）

### 原因の説明（実機ログとの照合）

#### P1: リンク断の間の PHC の読み値

各標本の PHC の進みを、phc2sys のログから「前の標本からの CLOCK_MONOTONIC の進み + offset の変化」で求めた（offset = PHC − システム時計）。

| リンク断 | リンク断の直前の標本の PHC の進み | リンク断の間の 1 標本ごとの PHC の進み | 例外の標本 |
|---|---|---|---|
| 10:07:59 | +0.046 s（10:08:01） | −0.014 s（s2 の間）、−0.023〜−0.024 s（s0 の間） | 10:08:26 に +1.000 s（s0 の間） |
| 13:39:51 | +0.891 s（13:39:52） | −0.010〜−0.013 s。標本の間隔が約 1.024 s のときは ±0.001 s | なし |
| 13:46:45 | +0.991 s（13:46:45） | −0.011〜−0.015 s | 13:47:13 に +0.984 s |

- どの回も、offset は 1 標本ごとに約 −1.024 s 変わる。PHC の読み値は、ほぼ止まっているか、わずかに戻っている
- 原因未特定。仮説: リンク断の間は PHY が止まり、PCS のカウンタの読み値が正しく進まない。ドライバのソースからは追えない（FW・ハードウェアの内部）
- 例外の標本（リンク断の間に、PHC の読み値がその 1 標本の間だけ約 1 秒進む標本）が来る理由も、原因未特定
- 2026-12-11 訂正: 当初、10:07:59 の回の例外の標本を「なし」としていたが誤り。10:08:26 の標本で offset の変化が +53 µs（ほかの標本は約 −1.024 s）で、PHC がその 1 標本の間に約 1.000 s 進んでいた（`linkdown_phc2sys_01.log`。見つけた経緯と計算は `experiments/max-frequency/experiment_log.md`「例外の標本での clockcheck の判定の確認」、スクリプトは `analysis/exc_margin.py`）

例外の標本の現れ方（2026-12-11 追記）:

- 1 回のリンク断の中に例外の標本が 2 個あったのは、max_frequency の実験（`experiments/max-frequency/`、phc2sys の設定を `max_frequency 1000000` に変えた後）の試行 1（2026-12-10 16:42:58 のリンク断、`trial1_phc2sys.log`）と試行 2（2026-12-11 14:00:38 のリンク断、`trial2_phc2sys.log`）で、間隔はどちらも 44.029 秒だった
- 上の表の 10:07:59 の回（T_down から +26.55 秒）と 13:46:45 の回（+27.66 秒）は 1 個ずつで、その前後 44 秒の位置はリンク断の外にあたるので、44 秒の周期と矛盾しない
- 13:39:51 の回（断時間 65.3 秒）は 0 個で、44 秒の周期なら少なくとも 1 個は来るはずの長さである。ただしこの回は phc2sys に strace を付けていた（10:07:59 の回と試行 1・2 は付けていない）など、ほかの回と条件が違う（`README.md`「観測結果」の条件の表）。そのため、この回を 44 秒の周期の反例としては扱わない（`README.md`「この 3 回の記録の使い方」の (e)）。周期が一般に成り立つかは、確かめていない（試行 1・2 の 2 回で見ただけである）

#### P2: clockcheck の判定の再現

clockcheck の判定（上記の `clockcheck_sample()` と `clockcheck_set_freq()`）を、ログの値だけでそのまま計算するスクリプト `analysis/ccreplay.py` を作った。
入力は、各標本の CLOCK_MONOTONIC の時刻（ログの `[...]`）、`ts` = CLOCK_MONOTONIC + offset、状態（s1・s2 のときだけ `-freq` を書いたとして扱う）である。
ログに出た clockcheck の警告と、計算の結果を標本ごとに突き合わせた。

| ログ | ログの警告 | 計算の結果 | 食い違い |
|---|---|---|---|
| `linkdown_phc2sys_01.log`（09:20〜、10:07:59 の回を含む） | 675 回 | 675 回 | 0 |
| `repro1_phc2sys.log`（13:39:51 の回） | 0 回 | 0 回 | 0 |
| `repro2_phc2sys.log`（13:46:45 の回） | 347 回（遅すぎ 346、進みすぎ 1） | 347 回（遅すぎ 346、進みすぎ 1） | 0 |

ログはいずれも bug-010 の `experiments/fix-verification/` にある。実行方法:

```bash
python3 docs/issues/bug-011-phc2sys-stuck-after-link-down/analysis/ccreplay.py \
  docs/issues/bug-010-atlantic-phc-time-jump/experiments/fix-verification/repro2_phc2sys.log 00:00:00 23:59:59
```

止まるかどうかの分かれ目は、**リンク断の間に、前回チェックした時点からの PHC の進みが 0 以上 1 秒未満の範囲から出るか**である。リンク断の直前の標本で PHC がどこまで進んだかは、その標本の周期の中でリンク断がいつ始まったかで決まる。

- **10:07:59（止まった）**: 最後のチェックは 10:08:00。リンク断の直前の標本で +0.046 s しか進まず、その後は毎標本 −0.014 s ずつ戻ったので、4 標本後（10:08:05）に合計がマイナスになってチェックされた。PHC は約 5 秒で −0.019 s しか進んでいないので、書いた補正値の範囲（約 −6 万〜+900000000 ppb）のどれでも説明できず、「遅すぎ」で失敗した。その後 s0 の間の 10:08:26 に例外の標本が来て、PHC が約 1 秒進んだのでチェックされたが、clockcheck が覚えている値は +900000000 ppb（1.9 倍の速さを期待）なので、1 倍の進みは「遅すぎ」で失敗し（計算上の差 −4.74 億 ppb、許容幅 ±2 億 ppb）、s0 のままだった（2026-12-11 追記）
- **13:39:51（戻った）**: 直前の標本で +0.891 s 進み、その後の戻りはリンク復帰の直前まで合計 −0.845 s（合計の最小値 +0.046 s）だったので、合計は 0 以上 1 秒未満のまま、リンク断の間は一度もチェックされなかった。リンク復帰時（13:40:57）に P3 の合わせ直しで PHC が +65.755 s 進み、ここで初めてチェックされた。PHC の進みと CLOCK_MONOTONIC の進みがほぼ同じで、書いた補正値の範囲に正常な値（約 −5 万 ppb）が含まれていたので合格し、s2 のまま回復した
- **13:46:45（止まった）**: 直前の標本で +0.991 s 進み、その後毎標本約 −0.013 s ずつ戻った。13:47:12 の時点で合計は +0.667 s だった。13:47:13 に PHC が +0.984 s 進んで合計が +1.651 s になり、1 秒を超えたので、チェックされた。約 28.3 秒の間に PHC が 1.651 s しか進んでいないので、「遅すぎ」で失敗した

#### 止まったままになる理由（P2・P3・P4）

- s0 に落ちた後は補正を書かないので、チェックのたびに `min_freq = max_freq = current_freq` = +900000000（最後に書いた値）になる（`clockcheck.c` 111 行）
- リンク復帰時、P3 で PHC が数十秒進む。13:47:53 の「clock jumped forward」の 1 回がこれに当たる（13:46:45 の回の進みすぎ 1 回）
- その後、PHC は毎標本ほぼ 1 s 進む（P4 で補正なしの速さ）。clockcheck は 1.9 倍の速さを期待しているので、`max_foffset` ≈ 1e9 × (1 / 1.9 − 1) ≈ −4.7 億 ppb < −2 億 ppb で毎標本「遅すぎ」になり、サーボがリセットされる。補正は書かれず、基準も変わらない。これが永久に続く
- P4 の確認: 止まった状態（2026-12-09 12:2x）で `phc_ctl cmp` を 10 秒おきに取った（記録は bug-010 の `experiments/fix-verification/experiment_log.md` 183〜185 行）。`phc_ctl cmp` の出力は「システム時計 − PHC」である（linuxptp v4.0 の `sysoff.c` 52 行 `pctns(&pso.sys_realtime) - pctns(&pso.device)`）。出力は 10 秒で −527976 ns 変わったので、PHC − システム時計は毎秒 +52.8 µs ずつ増えた（phc2sys のログの offset = PHC − システム時計が毎秒約 +53 µs 増えるのと同じ）。phc2sys が最後に書いた +900000000 ppb が効いていれば毎秒約 0.9 s 変わる。リンク断の前の補正値（カーネルの値で約 −53150 ppb）が残っていれば、ほぼ変わらない。測定値は、補正が 0 のときの速さ（定常時の補正値 約 53150 ppb と同じ大きさ）に当たる。続けて `freq -53150` を書くと、`phc_ctl cmp` の出力の変化は毎秒 +0.39 µs（PHC − システム時計では毎秒 −0.39 µs）に縮んだ（リンク復帰後の FW は補正を受け付ける）。2026-12-11 訂正: 当初は `phc_ctl cmp` の出力を「PHC − システム時計」と書いていた（符号の取り違え。数値と結論は変わらない）
- ドライバはリンクの変化で周波数を書かない（P3 のソース）。リンク復帰後に補正が 0 になっている原因は FW 側にある。原因未特定。仮説: リンク断・リンク復帰で PHY が初期化され、FW の周波数の補正も初期値に戻る
- `systemctl restart phc2sys-gm` で戻るのは、新しいプロセスでは clockcheck が作り直され（`freq_known = 0`）、+900000000 ppb の記憶が消えるためである

#### bug-010 のパッチとの関係

ソースの上では、パッチは本不具合の原因に関わっていない。

- パッチが変えたのは、FW に送る周波数の補正値の計算で、負の `adj_fns_val` を 0 に切り詰める 1 か所だけである
- P1・P4 は FW・ハードウェアの動作、P3 は修正前と同じドライバのコード、P2 は linuxptp の判定である
- リンク断の間に書いた補正は、どの値でも PHC に効かない（P4 の測定）。s0 に落ちた後は、補正を書くこと自体が無い。補正値の計算が変わっても、止まるまでの流れは変わらない
- 修正前のドライバでの実機確認は、していない

### 根本原因 or 表面的原因

- 根本原因は、**linuxptp の clockcheck が、サーボのリセット後も、効かなかった補正値を基準に持ち続けること**（P2）と、**リンク断の間に PHC の読み値が進まず、リンク復帰後に周波数の補正が初期化される NIC の動作**（P1・P4）の組み合わせである
- どちらも本リポジトリの外（linuxptp と NIC の FW）にある。本案件で取れる対策は、phc2sys の動かし方（起動オプション・再起動）を変えて止まった状態から抜け出させるもので、根本原因そのものは直せない（表面的な対処）
- 2026-12-09 の 3 回のリンク断で、止まった回と戻った回の経過の違いは、リンク断が標本の周期のどこで始まったかと、P1 の例外の標本（10:08:26、13:47:13）がいつ来たかで、clockcheck の判定の計算どおりに説明できる。ただし 3 回は、strace の有無、リンク断の起こし方、phc2sys のプロセスの来歴がそろっていない（`README.md`「観測結果」の条件の表）。そのため、「同じ条件のリンク断でも、偶然で止まるときと止まらないときがある」とまでは言えない（2026-12-11 訂正: 当初は「止まるかどうかは、リンク断が標本の周期のどこで始まったかと、例外の標本の有無で決まる」と書いていた）

### 本案件の範囲外とするもの

- P1 の、リンク断の間に PHC の読み値が進まない理由と、例外の標本（10:08:26、13:47:13 など）が来る理由・周期（FW・ハードウェアの内部）

## 1.3 修正内容

未作成。修正方針はユーザーの判断を受けて決める。候補と、上の原因分析との関係は次のとおり。

| 案 | 内容 | 原因分析との関係 |
|---|---|---|
| A | phc2sys が s0 のまま一定時間続いたら `phc2sys-gm` を再起動する監視を足す | 止まった状態（P2 の記憶）を、再起動で消す。原因を問わずに戻せる |
| B | リンクが戻ったときに `phc2sys-gm` を再起動する（NetworkManager の dispatcher など） | 止まるきっかけは必ずリンクの変化（P1・P3・P4）なので、きっかけを捉えて記憶を消す |
| C | phc2sys に `-L 0` を付けて clockcheck を無効にする | P2 そのものを外す。bug-010 の判定（"clock jumped" の行を数える C1）が成り立たなくなる |
| D | phc2sys に `max_frequency 1000000` を設定し、サーボが書く補正の上限を ±1000000 ppb にする（設定ファイル `/etc/phc2sys-gm.conf` と、`-f` を足すドロップイン） | P2 で clockcheck が覚える補正値を小さくする。s0 に落ちても覚えている値が +1000000 ppb 以下なので、普通の速さで進む PHC を「遅すぎ」と判定しない（失敗の境目は約 +2.6 億 ppb。`experiments/max-frequency/experiment_log.md`「例外の標本での clockcheck の判定の確認」） |

案 D の状況（2026-12-11 追記）:

- 効果を確かめる実験（`experiments/max-frequency/`、判定基準 `criteria.md`）を 2026-12-10〜11 に行い、試行 2 回はどちらも同期に戻った。しかし判定基準の「決定的な試行」の定義が、案 D が働かなかった回だけを数える定義になっていたので、**判定不能（criteria の定義の誤り）で中止した**。効果の正式な判定は済んでいない（`experiment_log.md`「実験の中止」）
- 判定基準を作り直して実験をやり直す予定。作り直す基準では、リンク断の間に s0 に落ちた試行がすべて同期に戻るかで判定し、既定の設定での対照試行（strace なし、L2SW の電源を切っていた時間を測る）も入れる
- 開発機の phc2sys は、案 D の設定を入れたまま動かしている（2026-12-10 16:00:57 から。作り直す実験でも同じ設定を使うため。ユーザー承認）
- 実験の criteria と引き継ぎノートでは、案 D を「案1」と呼んでいる

## 1.4 影響範囲

未作成（1.3 の決定後に書く）。

## 1.5 確認方法

未作成（1.3 の決定後に書く）。
