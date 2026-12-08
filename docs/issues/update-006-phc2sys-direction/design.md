# update-006-phc2sys-direction 反映設計書

## 0. 前提

- 調査結果と判断の根拠は、案件の `README.md` を参照する。本設計書には、反映作業に必要な情報をすべて書く
- 行番号は反映前のファイル（コミット `5e5090f` 時点）を基準とする。`README.md` は229行、`dev/tutorials/08_multi_cam_parallel/Readme.md` は692行、`docs/TECH_STACK.md` は112行
- 置換は「変更前」の文字列を探して「変更後」に置き換える。行番号は目安で、文字列の一致を正とする。各「変更前」の文字列は、ファイル内のその位置で一意に特定できる
- コード（`src/`, `tools/`, `tests/`）と `setup_env.sh`、`requirements.txt` は変更しない
- 反映作業は Claude Code 本体が行う（数行の置換だけで、Sonnet に委任する手間に見合わないため）
- テスト: コード変更がないため、pytest も実機テストも行わない

### 書き換えの方針

- **適用範囲は「NTP で時刻同期した PC が PTP Grandmaster（GM）になる構成」に限る**。本プロジェクトの運用（開発機 aurora2）はこの構成である
  - PC が外部 GM の Slave になる構成では、ptp4l が PHC を外部 GM に合わせる。そこへシステム時計 → PHC の phc2sys を動かすと、同じ PHC を2つが制御して競合する。この構成では向きが逆（PHC → システム時計）になり、システム時計を動かす NTP は止める必要がある。チュートリアルにはこの違いを注記として書く（§3.0）。外部 GM 構成の詳しい手順は本案件では書かない
- GM 構成での phc2sys の向きを「システム時計（CLOCK_REALTIME）→ NIC の PHC」に統一する。コマンドは `phc2sys -s CLOCK_REALTIME -c <NIC> -O 0 -w`
  - `-s` は基準になる時計、`-c` は合わせられる時計
  - `-O 0` と `-w` は現行の記述と同じものを残す。開発機（aurora2）の `phc2sys-gm.service` と同じオプションになる
- 「PC が NTP で時刻同期している前提」であることを書き添える
- NIC 名の例（`enp3s0`）は変えない
- チュートリアル（`dev/tutorials/08_multi_cam_parallel/Readme.md`）は英語で書かれているので、追記も英語にする。`README.md` と `docs/TECH_STACK.md` は日本語にする

## 1. 変更対象ファイルと変更方式の一覧

| ファイル | 変更方式 |
|---|---|
| `README.md` | 手順1の phc2sys 部分（72〜76行目）を置換 1件（§2.1） |
| `dev/tutorials/08_multi_cam_parallel/Readme.md` | 置換 4件（§3.0 Goal & Prereqs、§3.1 Quick test、§3.2 systemd ユニット例、§3.3 トラブルシュート） |
| `docs/TECH_STACK.md` | phc2sys 行の用途・備考の置換と、最終更新日の更新（§4） |
| `docs/BACKLOG.md` | 完了処理のみ（§5） |
| `docs/CHANGELOG.md` | 完了処理のみ（§5） |
| `docs/issues/update-006-phc2sys-direction/README.md` | 完了処理のみ（§5） |

## 2. README.md

### 2.1 「セットアップ手順 > 1. PTP環境の構築」の phc2sys 部分（72〜76行目）

変更前:

````
PHCとシステムクロックを同期:

```bash
sudo phc2sys -s enp3s0 -c CLOCK_REALTIME -O 0 -w
```
````

変更後:

````
NIC の PHC（PTP Hardware Clock）をシステムクロックに同期（システムクロック → PHC）:

```bash
sudo phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```

> この向きは、本手順のとおり PC が PTP Grandmaster になり、PC のシステムクロックが NTP で時刻同期していることを前提とします（Ubuntu 標準の `systemd-timesyncd` で可。`timedatectl` で `NTP service: active`、`System clock synchronized: yes` を確認）。時刻は NTP → システムクロック → PHC → カメラの順に伝わり、カメラの時刻も正しい時刻に揃います。逆向き（`-s enp3s0 -c CLOCK_REALTIME`）にすると、システムクロックを NTP と phc2sys が同時に制御して競合するため使いません。
>
> NTP は、ずれが大きいときにシステムクロックを一気に飛ばして合わせることがあり、その変化はカメラの時刻にも伝わります。録画は、PC 起動直後を避け、NTP 同期が安定してから行ってください。
````

直後の行（「> 本番運用では systemd サービスとして登録することを推奨します。…」）はそのまま残す。

## 3. dev/tutorials/08_multi_cam_parallel/Readme.md

### 3.0 Goal & Prereqs の1行目（417行目）

変更前:

```
* Make the PC a **PTP Grand Master (GM)** (or a Slave to an external GM) so cameras converge to **Slave**.
```

変更後:

```
* Make the PC a **PTP Grand Master (GM)** (or a Slave to an external GM) so cameras converge to **Slave**.
  * The `phc2sys` commands below (Quick test, systemd) are for the **PC-as-GM** setup with an NTP-synchronized system clock: they sync **system clock → NIC PHC**.
  * If the PC is a **Slave to an external GM**, `ptp4l` already steers the PHC, so reverse the direction (`phc2sys -s <iface> -c CLOCK_REALTIME`) and stop NTP time sync on the PC (e.g., `sudo timedatectl set-ntp false`); otherwise NTP and `phc2sys` would both steer the system clock.
```

1行目は変えず、その直後に2行の入れ子の箇条書きを追加する。

### 3.1 Quick test の Terminal 2（452〜456行目）

変更前:

````
Terminal 2 — **sync PHC → system clock** (recommended; keep system time aligned with NIC PHC):

```bash
sudo phc2sys -s enp3s0 -c CLOCK_REALTIME -O 0 -w
```
````

変更後:

````
Terminal 2 — **sync system clock → PHC** (PC as GM; the PC's system clock is assumed to be NTP-synchronized, and the NIC PHC follows it):

```bash
sudo phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```

> Time flows NTP → system clock → NIC PHC → cameras, so camera timestamps stay aligned with real time. Do not use the reverse direction (`-s enp3s0 -c CLOCK_REALTIME`) on an NTP-synchronized PC: NTP and phc2sys would both steer the system clock and fight each other.
````

### 3.2 systemd ユニット例 `/etc/systemd/system/phc2sys.service` の ExecStart（532行目）

変更前:

```
ExecStart=/usr/sbin/phc2sys -s enp3s0 -c CLOCK_REALTIME -O 0 -w
```

変更後:

```
ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c enp3s0 -O 0 -w
```

この行だけを置き換える。ユニットの他の行（`CapabilityBoundingSet=CAP_SYS_TIME` 等）は変更しない。

あわせて、ユニット例の直前の行（520行目）を置き換え、適用条件を明記する。

変更前:

```
`/etc/systemd/system/phc2sys.service`:
```

変更後:

```
`/etc/systemd/system/phc2sys.service` (PC as GM with an NTP-synchronized system clock; for a Slave to an external GM, see **Goal & Prereqs**):
```

### 3.3 Troubleshooting の「System vs PHC drift」（570行目）

変更前:

```
* **System vs PHC drift** → Ensure **one direction** with `phc2sys` (PHC→System as shown), don’t run both directions.
```

変更後:

```
* **System vs PHC drift** → Ensure **one direction** with `phc2sys` (PC as GM: System→PHC as shown, with the system clock NTP-synchronized; Slave to an external GM: PHC→System with NTP stopped), don’t run both directions.
```

`don’t` のアポストロフィは現行どおり `’`（U+2019）のまま残す。

## 4. docs/TECH_STACK.md

### 4.1 最終更新日（3行目）

変更前:

```
最終更新: 2026-03-04
```

変更後:

```
最終更新: 2026-12-08
```

### 4.2 外部コマンド表の phc2sys 行（48行目）

変更前:

```
| phc2sys | PHC-SystemClock 同期 | システムサービス（アプリ外） | linuxptp パッケージ |
```

変更後:

```
| phc2sys | SystemClock → PHC 同期（`-s CLOCK_REALTIME -c <NIC>`） | システムサービス（アプリ外） | linuxptp パッケージ。システムクロックが NTP で同期していることが前提 |
```

## 5. 完了処理

人レビューを通過し、§2〜§4 を反映した後に行う。

1. `git diff` で、変更が §2〜§4 の内容だけであることを確認する
2. `docs/BACKLOG.md`: Open 表の update-006 行を削除し、Closed 表の先頭（update-005 行の上）に次の行を追加する（`{完了日}` は完了処理をする日の日付を `YYYY-MM-DD` で書く）

   ```
   | [update-006](issues/update-006-phc2sys-direction/) | Update | PTP 手順の phc2sys の向きを実構成（システム時計→PHC）に修正 | {完了日} |
   ```

3. `docs/CHANGELOG.md`: `## [Unreleased]` の `### Changed` の先頭（update-005 の項目の上）に次を追加する

   ```
   - [update-006](issues/update-006-phc2sys-direction/) PTP 手順の phc2sys の向きを実構成に修正（ドキュメントのみ、コード変更なし）
     - `README.md`・`dev/tutorials/08_multi_cam_parallel/Readme.md`: phc2sys を `-s <NIC> -c CLOCK_REALTIME`（PHC → システムクロック）から `-s CLOCK_REALTIME -c <NIC>`（システムクロック → PHC）に変更。PC が NTP で時刻同期した GM になる前提と、逆向きを使わない理由を追記。チュートリアルには外部 GM の Slave 構成では向きが逆になり NTP を止めることを注記
     - `docs/TECH_STACK.md`: phc2sys の用途に同期の向きと NTP 前提を明記
   ```

4. 案件の `README.md`: 「**ステータス**: Review」を「**ステータス**: Closed（{完了日}）」に更新する
5. ファイルの追加・削除はないので、`CLAUDE.md` のディレクトリ構成は更新しない
