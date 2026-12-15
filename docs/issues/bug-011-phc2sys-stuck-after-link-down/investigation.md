# bug-011: 調査・修正計画

## イテレーション1 (2026-12-10)

本案件はアプリ（`src/`）のコードではなく、開発機（aurora2）の PTP グランドマスター（GM）の時刻同期（linuxptp の phc2sys と NIC ドライバ atlantic）の不具合を扱う。

本イテレーションでは、原因分析（1.1・1.2）と、修正方針（1.3〜1.5）を書く。1.3〜1.5 は、実験 `experiments/max-frequency-2/` の判定（2026-12-14、案 D は「有効」）とユーザーの決定（2026-12-14）を受けて書いた。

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

### 修正方針（2026-12-14 決定）

**案 D を採る**: phc2sys に設定ファイル `/etc/phc2sys-gm.conf`（`max_frequency 1000000`）を `-f` で読ませ、サーボが書く周波数の補正の上限を ±1000000 ppb にする。

案の候補（2026-12-11 時点の表。採否の記録として残す）:

| 案 | 内容 | 原因分析との関係 | 採否 |
|---|---|---|---|
| A | phc2sys が s0 のまま一定時間続いたら `phc2sys-gm` を再起動する監視を足す | 止まった状態（P2 の記憶）を、再起動で消す。原因を問わずに戻せる | 採らない（止まってから戻すまでの間、PHC がずれ続ける。監視の仕組みを新たに持つ必要がある） |
| B | リンクが戻ったときに `phc2sys-gm` を再起動する（NetworkManager の dispatcher など） | 止まるきっかけは必ずリンクの変化（P1・P3・P4）なので、きっかけを捉えて記憶を消す | 採らない（同上。phc2sys の外に仕組みを持つ必要がある） |
| C | phc2sys に `-L 0` を付けて clockcheck を無効にする | P2 そのものを外す。bug-010 の判定（"clock jumped" の行を数える C1）が成り立たなくなる | 採らない（時刻の異常の検出を失う） |
| D | phc2sys に `max_frequency 1000000` を設定し、サーボが書く補正の上限を ±1000000 ppb にする | P2 で clockcheck が覚える補正値を小さくする。s0 に落ちても覚えている値が +1000000 ppb 以下なので、普通の速さで進む PHC を「遅すぎ」と判定しない（失敗の境目は約 +2.6 億 ppb。`experiments/max-frequency/experiment_log.md`「例外の標本での clockcheck の判定の確認」） | **採る** |

採る根拠: 実験 `experiments/max-frequency-2/`（判定基準 `criteria.md`、2026-12-11 ロック、結果 `experiment_log.md`「実験の判定（2026-12-14）」）で、案 D は「有効」と判定された。

- フェーズ A（既定の設定）: L2SW の電源の入れ直しによるリンク断で、s0 落ちの試行 3 回（A1・A2・A3）がすべて止まったまま
- フェーズ B（案 D の設定）: 定常の同期（C0）が合格（30 分、1775 標本すべて s2、\|offset\| の p99 212 ns・最大 1114 ns、警告 0 回）。s0 落ちの試行 3 回（B1・B2・B3）がすべて、phc2sys の再起動なしに同期に戻った（T_up から 8.1〜9.1 秒）
- 結論の範囲は、この手順（L2SW の電源の入れ直しによる enp7s0 のリンク断）に限る（`criteria.md` 1 章「本実験の範囲」）

対象は、PC が PTP Grandmaster の構成（phc2sys の向きが システム時計 → PHC）だけとする。PC が外部の GM の Slave になる構成（phc2sys の向きが PHC → システム時計）は、本案件の対象外とする（確かめていない。ユーザー決定 2026-12-14）。

systemd での書き方は、開発機・文書とも、**ユニットファイル `phc2sys-gm.service` の `ExecStart` に `-f /etc/phc2sys-gm.conf` を直接書く形**にそろえる。実験で使ったドロップイン（`/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf` で `ExecStart` を差し替える形）は、開発機から消す（ユーザー決定 2026-12-14。開発機と文書で形を分けない）。

### 変更対象ファイル

| # | ファイル | 変更内容 | 誰が・いつ |
|---|---|---|---|
| 1 | `docs/issues/bug-011-phc2sys-stuck-after-link-down/fix/apply_fix.sh`（新規） | 開発機の設定を (a) の形にするスクリプト（下記「修正コード」の 1） | Sonnet サブエージェントが作る（ステップ6）。実行はユーザー（sudo、ステップ6） |
| 2 | 開発機 aurora2 の `/etc/systemd/system/phc2sys-gm.service`（リポジトリ外） | `ExecStart` に `-f /etc/phc2sys-gm.conf` を書き足す | ユーザーが #1 を実行して変える（ステップ6） |
| 3 | 開発機の `/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf` とそのディレクトリ（リポジトリ外） | 消す | 同上 |
| 4 | 開発機の `/root/bug-011-backup/`（リポジトリ外。実験のフェーズ A でドロップインを退避した先） | 消す（中身は #3 と同じドロップインの写し。残すと (b) の形の写しが残る） | 同上 |
| 5 | `dev/tutorials/08_multi_cam_parallel/Readme.md` | Quick test の phc2sys と、systemd のユニット例に、設定ファイルと `-f` を足す（下記「修正コード」の 2） | Sonnet サブエージェント（ステップ6） |
| 6 | `docs/TECH_STACK.md` | phc2sys の行の備考に、設定を足す（下記「修正コード」の 3） | Sonnet サブエージェント（ステップ6） |
| 7 | `README.md`（ルート） | 「1. PTP環境の構築」の phc2sys の手順に、設定ファイルと `-f` を足す（下記「修正コード」の 4） | Claude Code 本体（ステップ8。CLAUDE.md の規定で README.md の更新はサブエージェントに任せない） |
| 8 | `docs/issues/bug-011-phc2sys-stuck-after-link-down/README.md` | 再現手順 0 の、開発機の状態の説明を修正後の状態に合わせる（下記「修正コード」の 5） | Claude Code 本体（ステップ8） |

開発機の `/etc/phc2sys-gm.conf`（中身は `[global]` と `max_frequency 1000000` の 2 行。2026-12-10 15:52:50 作成）は変えない。

### 変更しないファイル

| ファイル | 理由 |
|---|---|
| `src/`、`tools/`、`tests/` | アプリは phc2sys を起動・設定しない（`grep -rn phc2sys src/ tools/` で該当なし）。GM 側の時計はアプリの範囲外（1.1「対応する設計セクション」） |
| `~/bin/start_camera_aurora2.sh`（開発機、リポジトリ外） | phc2sys に触れない（`grep phc2sys` で該当なし） |
| 開発機の `ptp4l-gm.service`・`/etc/ptp4l-gm.conf` | ptp4l は本不具合に関わらない |
| `experiments/max-frequency/`・`experiments/max-frequency-2/` の切り替えスクリプト（`switch_to_default.sh`・`switch_to_maxfreq.sh`） | ロック済みの実験の記録なので変えない。どちらもドロップインを作る・退避する前提のスクリプトで、修正の後の開発機（ドロップインなし）では使わない（`switch_to_maxfreq.sh` を実行すると (b) の形に戻ってしまう） |
| `docs/requirements.md`・`docs/feature_design.md`・`docs/architecture.md` | GM の時計の同期方法の記述が無い（1.1）。要求（§2.1 PTP 構成）は変わらない |

### 修正コード

#### 1. `fix/apply_fix.sh`（新規）

ユーザーが `sudo bash /home/digital-twin/git/SynchroCap/docs/issues/bug-011-phc2sys-stuck-after-link-down/fix/apply_fix.sh` で実行する。想定と違う状態（設定ファイルの中身、ユニットファイルの `ExecStart`、ドロップインのディレクトリと退避先の中身）なら、何も変えずに中止する。削除は想定したファイル（`rm -f`）と空になったディレクトリ（`rmdir`）に限り、ディレクトリごとの削除（`rm -rf`）はしない（codex-20 の指摘への対応）。

```bash
#!/bin/bash
# bug-011 の修正: phc2sys-gm のユニットファイルの ExecStart に -f /etc/phc2sys-gm.conf を書き、
# 実験で使ったドロップインとその退避先を消す（investigation.md 1.3）
set -euo pipefail
UNIT=/etc/systemd/system/phc2sys-gm.service
CONF=/etc/phc2sys-gm.conf
DIR=/etc/systemd/system/phc2sys-gm.service.d
DROPIN=$DIR/max-frequency.conf
BACKUP=/root/bug-011-backup
OLD='ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp7s0 -O 0 -w'
NEW='ExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w'
BACKUP_FILE=$BACKUP/max-frequency.conf
EXPECTED_CONF=$'[global]\nmax_frequency 1000000'
EXPECTED_DROPIN=$'[Service]\nExecStart=\nExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w'

# 事前確認（どれかが違えば、何も変えずに中止）
if [ ! -f "$CONF" ] || [ "$(cat "$CONF")" != "$EXPECTED_CONF" ]; then
    echo "中止: $CONF が無いか、中身が想定（[global] / max_frequency 1000000 の 2 行）と違う" >&2
    exit 1
fi
if [ "$(grep -c '^ExecStart=' "$UNIT")" != 1 ] || ! grep -qxF "$OLD" "$UNIT"; then
    echo "中止: $UNIT の ExecStart が想定（$OLD の 1 行だけ）と違う" >&2
    exit 1
fi
# ドロップインのディレクトリと退避先: max-frequency.conf 以外が無く、その中身が想定（EXPECTED_DROPIN の 3 行）と同じこと
for D in "$DIR" "$BACKUP"; do
    if [ -d "$D" ]; then
        OTHERS=$(find "$D" -mindepth 1 ! -path "$D/max-frequency.conf")
        if [ -n "$OTHERS" ]; then
            echo "中止: $D に max-frequency.conf 以外のものがある: $OTHERS" >&2
            exit 1
        fi
        if [ -e "$D/max-frequency.conf" ] && [ "$(cat "$D/max-frequency.conf")" != "$EXPECTED_DROPIN" ]; then
            echo "中止: $D/max-frequency.conf の中身が想定と違う" >&2
            exit 1
        fi
    fi
done

# 変更
sed -i "s|^${OLD}\$|${NEW}|" "$UNIT"
rm -f "$DROPIN"
if [ -d "$DIR" ]; then rmdir "$DIR"; fi
rm -f "$BACKUP_FILE"
if [ -d "$BACKUP" ]; then rmdir "$BACKUP"; fi
systemctl daemon-reload
echo "--- 反映時刻（restart の直前）"
date '+%F %T.%N'
systemctl restart phc2sys-gm
sleep 3

# 確認の出力（1.5 の T1 で使う）
echo "--- ユニットファイル"
cat "$UNIT"
echo "--- ドロップインのディレクトリ（無いこと）"
ls -la "$DIR" 2>&1 || true
echo "--- 退避先（無いこと）"
ls -la "$BACKUP" 2>&1 || true
echo "--- systemctl cat（ドロップインが読まれていないこと）"
systemctl cat phc2sys-gm --no-pager
echo "--- 設定ファイル"
cat "$CONF"
echo "--- プロセス"
systemctl show phc2sys-gm -p MainPID -p InvocationID -p ExecStart --no-pager
ps -o pid,args -p "$(systemctl show phc2sys-gm -p MainPID --value)"
```

修正の後の開発機のユニットファイル（全文）:

```ini
[Unit]
Description=PHC2SYS clock sync for PTP Grandmaster
After=ptp4l-gm.service
Requires=ptp4l-gm.service

[Service]
Type=simple
ExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

（変わるのは `ExecStart` の行だけ。ほかの行は 2026-12-14 時点のユニットファイルと同じ）

#### 2. `dev/tutorials/08_multi_cam_parallel/Readme.md`

(2-1) Quick test の Terminal 2（461〜465 行目）。

修正前:

````
Terminal 2 — **sync system clock → PHC** (PC as GM; the PC's system clock is assumed to be NTP-synchronized, and the NIC PHC follows it):

```bash
sudo phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```
````

修正後:

````
Terminal 2 — **sync system clock → PHC** (PC as GM; the PC's system clock is assumed to be NTP-synchronized, and the NIC PHC follows it). First create the phc2sys config file `/etc/phc2sys-gm.conf`:

```bash
sudo tee /etc/phc2sys-gm.conf >/dev/null <<'EOF'
[global]
max_frequency 1000000
EOF
sudo phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```

> `max_frequency 1000000` limits the frequency correction that phc2sys writes to the PHC to ±1,000,000 ppb (±1000 ppm). With the default limit (900,000,000 ppb), phc2sys can stay stuck in state `s0` after the GM NIC's link goes down and comes back, and never return to `s2` until it is restarted (observed on the development PC with an Aquantia AQC107 NIC; see `docs/issues/bug-011-phc2sys-stuck-after-link-down/`). The steady-state correction is tens of thousands of ppb, far below this limit. This setting has been verified only for the PC-as-GM setup.
````

（直後の「> Time flows NTP → system clock → ...」の注記は変えない）

(2-2) systemd の節。`/etc/systemd/system/phc2sys-gm.service` の段落（533 行目）の直前に、設定ファイルの段落を足し、ユニット例の `ExecStart`（543 行目）を変える。

修正前:

````
`/etc/systemd/system/phc2sys-gm.service` (PC as GM with an NTP-synchronized system clock; for a Slave to an external GM, see **Goal & Prereqs**):

```ini
...
ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
...
```
````

修正後:

````
`/etc/phc2sys-gm.conf` (phc2sys config; see the note under **Quick test** for why `max_frequency` is set):

```ini
[global]
max_frequency 1000000
```

`/etc/systemd/system/phc2sys-gm.service` (PC as GM with an NTP-synchronized system clock; for a Slave to an external GM, see **Goal & Prereqs**):

```ini
...
ExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp3s0 -O 0 -w
...
```
````

（`...` は変えない行。ユニット例のほかの行、`Enable:` 以降は変えない）

#### 3. `docs/TECH_STACK.md`（48 行目）

修正前:

```
| phc2sys | SystemClock → PHC 同期（`-s CLOCK_REALTIME -c <NIC>`） | システムサービス（アプリ外） | linuxptp パッケージ。システムクロックが NTP で同期していることが前提 |
```

修正後:

```
| phc2sys | SystemClock → PHC 同期（`-f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c <NIC>`） | システムサービス（アプリ外） | linuxptp パッケージ。システムクロックが NTP で同期していることが前提。設定ファイルで `max_frequency 1000000` を指定する（リンク断の後に止まったままになるのを防ぐ。bug-011） |
```

#### 4. `README.md`（ルート、「1. PTP環境の構築」、78〜82 行目）

修正前:

````
NIC の PHC（PTP Hardware Clock）をシステムクロックに同期（システムクロック → PHC）:

```bash
sudo phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```
````

修正後:

````
NIC の PHC（PTP Hardware Clock）をシステムクロックに同期（システムクロック → PHC）。先に phc2sys の設定ファイル `/etc/phc2sys-gm.conf` を作ります:

```bash
sudo tee /etc/phc2sys-gm.conf >/dev/null <<'EOF'
[global]
max_frequency 1000000
EOF
sudo phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```

> `max_frequency 1000000` は、phc2sys が PHC に書く周波数の補正を ±1000000 ppb（±1000 ppm）までに制限します。既定の上限（900000000 ppb）のままだと、GM の NIC のリンクが切れて戻った後に、phc2sys が同期状態（s2）に戻らず止まったままになることがあります（開発機の Aquantia AQC107 の NIC で発生。[bug-011](docs/issues/bug-011-phc2sys-stuck-after-link-down/)）。定常時の補正は数万 ppb で、この上限には届きません。この設定は PC が Grandmaster の構成（本手順）でだけ動作を確認しています。
````

（直後の「> この向きは、本手順のとおり ...」以降の注記は変えない）

#### 5. `docs/issues/bug-011-phc2sys-stuck-after-link-down/README.md`（再現手順 0、30 行目）

修正前（30 行目の 2 文目以降）:

```
2026-12-11 の時点の開発機は、max_frequency の実験（`investigation.md` 1.3 の案 D、`experiments/max-frequency/experiment_log.md`「実験の中止」）のため、ドロップイン `/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf` で `-f /etc/phc2sys-gm.conf`（`max_frequency 1000000`）を付けたままにしている（ユーザー承認）。この状態は不具合が起きたときと条件が違うので、元の不具合の再現にはならない
```

修正後:

```
修正（`investigation.md` 1.3。案 D）の後の開発機は、ユニットファイル `/etc/systemd/system/phc2sys-gm.service` の `ExecStart` に `-f /etc/phc2sys-gm.conf`（`max_frequency 1000000`）が入っている。この状態は不具合が起きたときと条件が違うので、元の不具合の再現にはならない。再現するには、`ExecStart` から `-f /etc/phc2sys-gm.conf` を外して `sudo systemctl daemon-reload` と `sudo systemctl restart phc2sys-gm` をする（再現の後は元に戻す）。（2026-12-10〜14 の実験の間は、ユニットファイルを変えず、ドロップイン `/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf` で `-f` を付け外ししていた。修正で消した）
```

### 修正が設計書に沿っているか

- 要求（`docs/requirements.md` §2.1 PTP 構成: PC が GM、カメラが Slave）は変わらない。phc2sys の同期の向き（システム時計 → PHC、update-006）も変わらない
- 機能設計書（`docs/feature_design.md`）には GM の時計の扱いの記述が無いので、設計書の変更は無い
- 変えるのは、環境構築の手順（README.md、チュートリアル、TECH_STACK.md）と開発機の設定だけである

## 1.4 影響範囲

### 他の機能への影響

| 対象 | 影響 | 根拠 |
|---|---|---|
| phc2sys の定常の同期 | 変わらない | 実験の C0（案 D の設定、30 分）: すべて s2、\|offset\| の p99 212 ns・最大 1114 ns、freq +52119〜+53758。既定の設定の定常（A1〜A3 の手順 1、各 5 分）: \|offset\| の最大 285〜489 ns、freq +52623〜+53457。定常の補正は約 +5.3 万 ppb で、上限 ±1000000 ppb の約 1/19 |
| phc2sys の起動直後 | 補正が ±1000000 ppb に切られる場面がある | 既定の設定では、起動の 3 標本目に freq +1661604 になった例がある（2026-12-11 17:07:48、A3 の復旧の再起動）。案 D の設定での起動（2026-12-11 17:07:55 の切り替え）では、起動の 3 標本目（17:07:58）に s2・offset +407 ns になった。起動直後の大きなずれは s1 のステップで合わせるので、上限が効くのはステップの後の数標本だけ |
| clockcheck（時刻の異常の検出） | 残る | 案 D は clockcheck を無効にしない。リンク断の間・直後の警告は引き続きログに出る（B1〜B3 でも出た） |
| bug-010 の判定（"clock jumped" の行を数える C1） | 判定の方法は使える | clockcheck が残るため。ただし bug-010 のイテレーション 3 の測り直しは、案 D の設定の下で行うことになる（bug-010 側で扱う） |
| アプリ（`src/`）、ptp4l、カメラ | 無い | アプリは pmc で状態を読むだけで、phc2sys に触れない。ptp4l の設定は変えない |

### リグレッションリスク

- NIC の PHC の発振器の誤差が ±1000 ppm（±1000000 ppb）を超える NIC では、phc2sys が定常の補正を書き切れず、同期できない。開発機の NIC（AQC107）の誤差は約 53 ppm で、上限の約 1/19。ほかの NIC での値は確かめていない（README.md の手順を別の PC に使う場合は、定常時の freq が ±1000000 から十分離れていることを確かめる）
- PC が外部の GM の Slave になる構成（phc2sys の向きが逆）では、本修正の設定を確かめていない（1.3 の対象外）。チュートリアル・README.md の注記に「PC が Grandmaster の構成でだけ確認」と書く
- 開発機で実験用の `switch_to_maxfreq.sh` を実行すると、ドロップインが作り直され (b) の形に戻る。修正の後は使わない（1.3「変更しないファイル」）
- 本修正は、リンク断の後に止まったままになることを防ぐもので、リンク断そのもの（P1・P3・P4）は直らない。リンク断の間とリンク復帰の直後は、これまでどおり PHC がずれる（B1〜B3 では、T_up の後の \|offset\| の最大 109〜162 µs、T_up から 8.1〜9.1 秒で同期に戻った）

## 1.5 確認方法

### テスト項目

| # | 項目 | 合格の条件 | 方法 |
|---|---|---|---|
| T1 | 開発機の設定が (a) の形になっている | `apply_fix.sh` の出力で、(1) ユニットファイルの `ExecStart` が 1.3「修正コード」1 の全文どおり、(2) ドロップインのディレクトリと `/root/bug-011-backup` が無い、(3) `systemctl cat phc2sys-gm` の出力にドロップインのファイル（`phc2sys-gm.service.d`）が出ない、(4) `ps` の args が `/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w` | ユーザーが `apply_fix.sh` を実行し、出力を貼る |
| T2 | 再起動の後、定常の同期に入る | `apply_fix.sh` の restart から 5 分以上たった時点の直前 5 分の phc2sys の標本が、すべて s2・\|offset\| ≤ 10000 ns・clockcheck の警告 0 回・すべて T1 の MainPID の行 | Claude Code が `journalctl -b 0 -u phc2sys-gm --no-pager -o short-precise --since "<確認の 5 分前>" --until "<確認の時刻>"` で確かめる |
| T3 | リンク断の後、再起動なしに同期に戻る | 下の手順で、`judge_trial2.py B` の出力が `process_same: True`、`observation_valid: True`、`C1: True`、`result: 復帰` | 実験 `experiments/max-frequency-2/criteria.md` 4.2 の手順 1〜6 と同じ（試行の前の確認 → ユーザーが L2SW のそばに着いた連絡 → 手順 1 → t1 + 120 秒以降に L2SW の電源を約 20 秒切る → T_up + 420 秒で手順 4 → ログを `fix/T3_phc2sys.log`・`fix/T3_kernel_link.log` に保存 → `judge_trial2.py B` で判定）。s0 落ちになるかどうかは問わない（s0 落ちの試行での効果は実験で判定済み。T3 は (a) の形の設定で同じ動作になることの確認） |

- T1〜T3 は数値の判定を伴うが、修正の確認（手動テスト）であり、合格の条件は本書で実行前に定める（結果を見てから条件を変えない）
- T3 で `result` が「復帰」でなければ不合格とし、`sudo systemctl restart phc2sys-gm` で復旧してから、investigation.md にイテレーション 2 を追記して原因を調べる

### 自動テスト

対象外。コード（`src/`、`tools/`、`tests/`）を変えないため、pytest で確かめる対象が無い。pytest の実行と `tests/results/bug-011_test_result.txt` の保存は行わない。

### 手動テスト

T1〜T3（上の表）。T1 はステップ6（ユーザーによる `apply_fix.sh` の実行）の直後、T2・T3 はステップ7（実機確認）で行う。

### 確認結果（2026-12-15）

T1〜T3 はすべて合格。

| # | 結果 | 根拠 |
|---|---|---|
| T1 | 合格 | `apply_fix.sh` の出力（ユーザーが 2026-12-15 に実行。反映時刻 15:10:05.536）: (1) ユニットファイルの `ExecStart` が `ExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w`、(2) `/etc/systemd/system/phc2sys-gm.service.d` と `/root/bug-011-backup` は「そのようなファイルやディレクトリはありません」、(3) `systemctl cat` に出るのはユニットファイルだけ、(4) MainPID 730586（InvocationID c797c83db9ea4455b9c5473c130a3b0a）の args が `/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w`。再起動後は 1 標本目（15:10:06）が s0、2 標本目（15:10:07）から s2 |
| T2 | 合格 | 確認の時刻 15:15:55、直前 5 分（15:10:55〜15:15:55）の 296 標本: すべて s2、\|offset\| の最大 286 ns、警告 0 回、すべて PID 730586 |
| T3 | 合格 | 下記 |

T3 の記録（ログ: `fix/T3_phc2sys.log`、`fix/T3_kernel_link.log`。区間 [t1, t4]）:

- 手順 1（ユーザーが L2SW のそばに着いた連絡の後）: t1 = 2026-12-15 15:34:30.533、MainPID 730586、InvocationID c797c83db9ea4455b9c5473c130a3b0a。直前 5 分の 296 標本: すべて s2、\|offset\| の最大 2105 ns、警告 0 回、すべて PID 730586
- ユーザーが 15:36:30 以降に L2SW の電源を切って入れた。切っていた時間は 22 秒（ユーザーが測った値）
- T_down = 15:37:09.944564、T_up = 15:38:37.006560
- 手順 4: t4 = 2026-12-15 15:45:46.785517、MainPID 730586、InvocationID c797c83db9ea4455b9c5473c130a3b0a

`judge_trial2.py B` の出力:

```
phase: B
process_same: True
outage_s: 87.062
max_gap_s: 1.015
links: [('15:37:09.944564', 'down'), ('15:38:37.006560', 'up')]
observation_valid: True
condition_valid: True
freq_range_in_trial: (-1000000, 207589)
C1: True
s0_drop: True
s0_drop_trial: True
F: 15:37:23.206820
F_minus_Tdown_s: 13.262
exception_samples: [('15:37:29.219486', 19.27, 1.011, 2, 102101), ('15:38:13.249598', 63.31, 1.011, 2, 154842)]
result: 復帰
stuck_window_samples: 266
S: 15:38:45.373197
S_minus_Tup_s: 8.367
max_abs_offset_after_Tup_30s_ns: 156535
warn_after_Tup_count: 1
warn_after_Tup_first5: [('15:38:37.260864', 'FWD')]
states_after_Tup_first10: [('15:38:37', 0, -3183, 154842), ('15:38:38', 2, 49599, 207589), ('15:38:39', 2, -105450, 102139), ('15:38:40', 2, -156535, 19419), ('15:38:41', 2, -123515, 5479), ('15:38:42', 2, -75681, 16258), ('15:38:43', 2, -38494, 30741), ('15:38:44', 2, -15944, 41743), ('15:38:45', 2, -4647, 48256), ('15:38:46', 2, 137, 51646)]
freq_after_S: (48256, 53234)
```

- `process_same: True`、`observation_valid: True`、`C1: True`、`result: 復帰` → 1.5 の T3 の合格の条件を満たす
- s0 落ちの試行でもあった（F は T_down + 13.262 秒）。実験のフェーズ B（B1〜B3）と同じく、T_up + 8.367 秒で s2 に戻った
