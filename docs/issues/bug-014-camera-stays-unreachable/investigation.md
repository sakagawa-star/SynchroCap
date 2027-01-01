# bug-014: 調査・修正計画

## イテレーション1 (2027-01-01)

## 1.1 不具合の特定

- **対応する要求ID**: 該当する FR の番号はない。`docs/requirements.md` の複数カメラの同時録画は、登録したカメラを開けることが前提
- **対応する設計セクション**: なし（起動スクリプト `~/bin/start_camera_aurora2.sh` はリポジトリの外で、設計書の対象外）
- **現在の動作**: PC の再起動の後、最初に起動スクリプトで SynchroCap を起動すると、05520125 だけ映らない。アプリを起動し直しても直らない
  - 再現手順: (1) PC を再起動する（RX が 2048 に戻る）。(2) `bash ~/bin/start_camera_aurora2.sh` で起動する
- **期待する動作**: つながっているカメラがすべて映る
- **エラーメッセージ**（2027-01-01 12:23 の起動）: `[DBG][CHANGED_CHANNEL][2][t=791.462] EXC IC4Exception: (<ErrorCode.DriverError: 6>, 'ic4_grabber_device_open: Failed to open device: Device is unreachable.') device=DFK 33GR0234 05520125 valid=False streaming=False`

## 1.2 原因分析

- **原因箇所**: `~/bin/start_camera_aurora2.sh` の「2. NIC リングバッファ最大化」（`ethtool -G "$NIC" rx 4096`）から「4.」のアプリの起動まで。間に待ちがない
- **原因の説明**:
  1. RX が 4096 でないとき（PC の再起動の後）、`ethtool -G` が NIC を開き直し、リンクが 5〜10 秒切れる（今回の 5 回の実測: 5.2、5.4、5.6、5.9、10.3 秒）。すでに 4096 なら切れない
  2. スクリプトはすぐアプリを起動し、アプリは Tab2 の先頭のカメラ 05520125 を、リンク断の間に開こうとして失敗する（`src/synchroCap/ui_camera_settings.py` の `on_channel_changed`）
  3. 常駐プログラム `ic4-gentl-gev.service`（メーカーの製品、1.5.2.1108）が 05520125 を `Unreachable` と記録し、リンクが戻ってカメラが応答しても戻さない。アプリと別に動き続けるので、アプリの起動し直しでは直らない
- **根拠**: `experiments/trigger/experiment_log.md`（リンク断の間に開くと 2 回中 2 回残り、リンク断だけでは 2 回中 0 回）、`README.md`「切り分けの結果」（常駐プログラムの再起動だけで直る）
- **根本原因 or 表面的原因**: 記録が戻らないのはメーカーの常駐プログラムの動作で、こちらでは直せない。本計画は、きっかけ（リンク断の間に開くこと）をなくし、残った場合は直す。起動時のこの経路に対しては原因への対策で、常駐プログラムに対しては回避策である

## 1.3 修正内容

**検討した案**:

| 案 | 内容 | 判断 |
|---|---|---|
| A | 起動スクリプトで、カメラの応答を待ってからアプリを起動し、「届かない」が残っていれば常駐プログラムを再起動する | **採用**。すでに残っている場合も起動し直しで直る |
| B | 決まった秒数だけ待つ | 採らない。リンク断の長さは 5〜10 秒とばらつき、残った状態は直らない |
| C | RX 4096 をやめる（リンクが切れない） | 採らない。値の要否は inv-003 で扱う。ほかの理由で残った状態も直らない |
| D | PC の起動時に RX を設定する | 採らない。起動時の時刻同期と重なる影響を別に確かめる必要があり、残った状態も直らない |
| E | アプリを直す（開くのに失敗したら再試行する） | 採らない。常駐プログラムが `Unreachable` のままなので、再試行しても開けない |

**変更対象**

| # | 対象 | 変更 | 実行者 |
|---|---|---|---|
| 1 | `~/bin/start_camera_aurora2.sh`（リポジトリ外） | 下のとおり。変える前に `~/bin/start_camera_aurora2.sh.bak-bug-014` に写しを取る | Sonnet サブエージェント（ステップ6） |

- 「2. NIC リングバッファ最大化」の見出し（上の罫線を含む）の直前に `fix/block1.sh` を、「4. micromamba 環境を…」の見出しの直前に `fix/block2.sh` を、そのまま入れる
- 見出しの番号を振り直す: 「2. NIC リングバッファ最大化」→ 3、「3. 設定結果の確認」→ 4、「4. micromamba 環境を…」→ 6。ほかの行は変えない

`fix/block1.sh`（RX を変える前に、見えているカメラを控える）:

```bash
# ============================================================
# 2. カメラの一覧を控える（bug-014）
# ============================================================
# 次の RX の変更で NIC のリンクが切れる。その間にアプリがカメラを開こうとすると、常駐プログラム
# ic4-gentl-gev がそのカメラを「届かない（Unreachable）」と覚えたままになり、映らなくなる。
# ここで見えているカメラを控え、「5.」で、リンクが戻って応答するのを待ってから起動する。
CAM_PY="/home/digital-twin/micromamba/envs/SynchroCap/bin/python"

# カメラを開かずに「シリアル IP 状態」を 1 台 1 行で出す。途中で失敗したら、何も出さずに失敗を返す
camera_list() {
    local out
    out=$(GENICAM_GENTL64_PATH=/usr/lib/x86_64-linux-gnu/gentl/tis timeout -k 2 10 "$CAM_PY" - 2>/dev/null <<'PY'
import imagingcontrol4 as ic4
with ic4.Library.init_context():
    for i in ic4.DeviceEnum.interfaces():
        if not i.devices:
            continue
        m = i.property_map
        sel = m.find_integer("DeviceSelector")
        for k, d in enumerate(i.devices):
            sel.value = k
            print(d.serial, m.get_value_str("GevDeviceIPAddress"), m.get_value_str("DeviceReachableStatus"))
PY
    ) || return 1
    echo "$out"
}

# 控えたカメラがそろうのを待つ（上限 $1 秒）。0: そろった、1: 時間切れ、2: ping に答えるのに「届かない」が残っている
# CAM_NG にそろっていないカメラ、CAM_STUCK に「届かない」が残っているカメラを入れる
wait_cameras() {
    local end=$((SECONDS + $1)) list serial ip state
    while :; do
        CAM_NG=""; CAM_STUCK=""
        if [ "$(cat "/sys/class/net/$NIC/carrier" 2>/dev/null)" = 1 ]; then
            if ! list=$(camera_list); then
                CAM_NG=" （一覧を取得できない）"; list=""
            fi
            [ -n "$CAM_EXPECTED" ] || CAM_EXPECTED=$(awk '{print $1}' <<< "$list")
            for serial in $CAM_EXPECTED; do
                read -r ip state <<< "$(awk -v s="$serial" '$1 == s {print $2, $3}' <<< "$list")"
                if [ -n "$ip" ] && ping -c 1 -W 1 -I "$NIC" "$ip" >/dev/null 2>&1; then
                    [ "$state" != Reachable ] || continue
                    [ "$state" != Unreachable ] || CAM_STUCK="$CAM_STUCK $serial"
                fi
                CAM_NG="$CAM_NG $serial"
            done
            [ -n "$CAM_EXPECTED$CAM_NG" ] || CAM_NG=" （1 台も見つからない）"
            [ -n "$CAM_NG" ] || return 0
            [ -z "$CAM_STUCK" ] || return 2
        else
            CAM_NG=" （$NIC のリンクが切れている）"
        fi
        [ "$SECONDS" -lt "$end" ] || return 1
        sleep 1
    done
}

CAM_EXPECTED=""
if CAM_LIST=$(camera_list); then CAM_EXPECTED=$(awk '{print $1}' <<< "$CAM_LIST"); else warn "カメラの一覧を取得できない"; fi
info "見えているカメラ: $(wc -w <<< "$CAM_EXPECTED") 台"
```

`fix/block2.sh`（起動の直前に、控えたカメラがそろうのを待つ）:

```bash
# ============================================================
# 5. カメラの応答を待つ（bug-014）
# ============================================================
info "カメラの応答を待ちます（最大 30 秒）..."
CAM_RC=0; wait_cameras 30 || CAM_RC=$?
if [ "$CAM_RC" = 2 ]; then
    warn "  「届かない」のまま残っているカメラ:$CAM_STUCK"
    if pgrep -f 'python main\.py' >/dev/null; then
        warn "  別の SynchroCap が動いているので、常駐プログラムは再起動しません"
    else
        info "  常駐プログラム ic4-gentl-gev を再起動します（最大 約 90 秒）..."
        sudo systemctl restart ic4-gentl-gev.service || warn "  再起動に失敗"
        CAM_RC=0; wait_cameras 30 || CAM_RC=$?
    fi
fi
if [ "$CAM_RC" = 0 ]; then
    info "  カメラ $(wc -w <<< "$CAM_EXPECTED") 台が応答"
else
    warn "  応答を確かめられないカメラ:$CAM_NG。このまま起動します"
fi
```

**作り方の理由**:

- そろった条件は「リンクあり、かつ、控えた全台が ping に答え、かつ、`Reachable`」。リンク断の間も `Reachable` と表示され続けるので（`experiment_log.md`）、状態だけでは判断しない
- 待つ相手は、登録（`channels.json`）ではなく、RX を変える直前に見えていたカメラとする。登録にはつながっていない 41520558 があり、全台を待つと毎回時間切れになる
- 控えが 0 台のとき（PC の起動の直後など）は、最初に見つかった一覧を待つ相手にする
- 上限 30 秒: 実測の最大は、リンク断 10.3 秒と、戻りからそろうまで 6.1 秒の計 16.4 秒。その約 1.8 倍。そろえばすぐ進む
- 一覧の取得に失敗したとき（SDK の例外、10 秒の期限切れ）は、途中までの出力を捨てる。RX を変える前なら控えを 0 台として警告し、待つ間なら次の 1 秒後に取り直す
- 待っても応答しないカメラがあれば、警告を出してそのまま起動する。1 台の故障で、ほかのカメラまで使えなくしないため
- 別の SynchroCap が動いているときは、常駐プログラムを再起動しない（そちらの映像が止まるため）

**変更しないもの**: `src/`（案 E の理由）、RX の値（inv-003）、`ic4-gentl-gev.service` の設定、bug-012 のリンクの速さの表示

## 1.4 影響範囲

- **起動にかかる時間**: ふだんは約 0.3 秒増える（実機で測った値）。PC の再起動の後の最初の起動は、リンクが戻ってカメラがそろうまで待つ（実測から 6〜17 秒）。応答しないカメラがあると 30 秒。「届かない」を直すときは、常駐プログラムの停止に最大 約 90 秒かかることがある
- **時刻同期**: 変わらない。リンク断での phc2sys の再起動は今と同じ
- **防げないもの**: アプリが動いている間のリンク断（L2SW の再起動など）の間にカメラを開こうとした場合。アプリを閉じて起動スクリプトで起動し直せば、block2 が直す
- **スクリプトの停止**: スクリプトは `set -e` で動く。足した部分の失敗で止まらないことを、10 通り（実機、残り、別のアプリが動作中、直らない、遅れて出る、欠けたまま、起動直後、リンク断、控えのときに 7 台を出した後で失敗、待つ間に 7 台を出した後で 1 回失敗）の部品の試験で確かめた

**元に戻す方法**: `cp -p ~/bin/start_camera_aurora2.sh.bak-bug-014 ~/bin/start_camera_aurora2.sh`

## 1.5 確認方法

自動テストはしない（リポジトリの外のスクリプトで、`tests/` の対象の外）。実装の後に `bash -n` と、写しとの差分が計画のとおりであることを Sonnet が確かめる。

| # | 内容 | 合格の条件 | 実行者 |
|---|---|---|---|
| T1 | 不具合の再現条件での起動。SynchroCap を閉じ、`sudo ethtool -G enp7s0 rx 2048` を実行し、10 秒以上待ってから `bash ~/bin/start_camera_aurora2.sh` | 「カメラ 8 台が応答」が出た後にアプリが起動し、05520125 を含む 8 台が Multi View に映る。カーネルの記録で、リンクが戻った後にアプリが起動している | 操作はユーザー、記録の確認は Claude Code |
| T2 | 「届かない」が残った状態からの回復。SynchroCap を閉じ、`sudo bash docs/issues/bug-014-camera-stays-unreachable/fix/make_stuck.sh`（渡すときは絶対パス）で状態を作り、起動スクリプトで起動 | 「できた」が出た後の起動で、「「届かない」のまま残っているカメラ: 05520125」→ 常駐プログラムの再起動 →「カメラ 8 台が応答」となり、8 台が映る | 同上 |
| T3 | ふだんの起動（RX はすでに 4096）。閉じて、もう一度起動 | 待たずに「カメラ 8 台が応答」が出て、8 台が映る | 同上 |

どれかが不合格なら、元に戻す方法で戻し、計画を見直す。

**実施の記録**:

- #1（2027-01-01）: `~/bin/start_camera_aurora2.sh` に `block1.sh`・`block2.sh` を差し込んだ（変更後の sha256 `4ca9f43c…4ad4d`）。写しとの差分は計画のとおり。足した部分だけを実機で動かし、「カメラ 8 台が応答」、終了コード 0、0.30 秒
- T1（2027-01-01 13:49、ユーザーが実行）: **合格**。リンク断 13:49:10.45〜13:49:16.13（5.68 秒）、アプリの最初のスレッドの開始は 13:49:19.02 で、リンクが戻った 2.9 秒後。8 台の映像が映り（ユーザーの報告）、8 台とも `Reachable`。常駐プログラムの再起動はなし（13:21:13 のまま）。「カメラ 8 台が応答」の表示そのものは見ていない（貼り付けなし。T2・T3 で確かめる）
- T2（2027-01-01 13:50〜、ユーザーが実行）: **合格**。`make_stuck.sh` が「できた」を表示（リンク断 13:50:45〜13:50:50、リンクが戻って 20〜30 秒の間 `Unreachable`）。起動スクリプトが 13:55:34 に RX を 4096 に変え、リンクが 13:55:40 に戻った後、13:55:45 に常駐プログラムを自動で再起動（sudo と systemd の記録）。8 台の映像が映った（ユーザーの報告）
- T3（2027-01-01 13:56、ユーザーが実行）: **合格**。リンク断も常駐プログラムの再起動もなく、8 台の映像が映った（ユーザーの報告）
- 起動の表示（「カメラ 8 台が応答」など）は、貼り付けがなく直接は見ていない。T1・T2 の判断は上の時刻の記録による
- T1〜T3 の合格で、本案件を完了とする
