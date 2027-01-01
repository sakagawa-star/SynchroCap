#!/bin/bash
# inv-003: 同期撮影の受信バッファの実験の 1 区切り（criteria.md 3 章）。
# 使い方: bash run_segment.sh <区切り 1|2|3> [始める回 1|2|3（既定 1）]
# ユーザーが通常のターミナルで起動する。sudo を使うのは ethtool -G だけ。
#
# 下の環境変数は偽のコマンドに置き換える試験のためのもの。本番では指定しない。

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd -- "$SCRIPT_DIR/../../../../.." && pwd)

NIC="enp7s0"
SYS_ROOT=${SYS_ROOT:-/sys}
PY=${PY:-/home/digital-twin/micromamba/envs/SynchroCap/bin/python}
CAPTURE=${CAPTURE:-$REPO/tools/inv003_rx_ring_capture.py}
CAMERA_STATUS=${CAMERA_STATUS:-$REPO/docs/issues/bug-014-camera-stays-unreachable/camera_status.py}
PTP_WAIT=${PTP_WAIT:-$SCRIPT_DIR/../rx-ring-size/ptp_wait.py}
RESULTS_DIR=${RESULTS_DIR:-$SCRIPT_DIR/results}
CAM_WAIT_LIMIT=${CAM_WAIT_LIMIT:-120}
CAM_WAIT_INTERVAL=${CAM_WAIT_INTERVAL:-2}
PTP_SETTLE=${PTP_SETTLE:-30}
export GENICAM_GENTL64_PATH=/usr/lib/x86_64-linux-gnu/gentl/tis
export PYTHONUNBUFFERED=1

SERIALS="05520125 05520126 05520128 05520129 41520554 41520556 41520557 09620700"
PCIE_DEVICES="0000:06:01.0 0000:07:00.0"

say() { echo "[$(date '+%F %T')] $*"; }
usage() { echo "使い方: bash run_segment.sh <区切り 1|2|3> [始める回 1|2|3]"; }

# ------------------------------------------------------------
# 読み取り
# ------------------------------------------------------------
read_rx() {
    ethtool -g "$NIC" | awk '/Current hardware settings/ {c=1} c && $1 == "RX:" {print $2; exit}'
}

app_running() { pgrep -f 'python main\.py' >/dev/null; }

# 2 か所の訂正できないエラーの累計を「fatal nonfatal fatal nonfatal」で出す。読めなければ失敗
read_aer() {
    local dev base f n out=""
    for dev in $PCIE_DEVICES; do
        base="$SYS_ROOT/bus/pci/devices/$dev"
        f=$(awk '$1 == "TOTAL_ERR_FATAL" {print $2}' "$base/aer_dev_fatal" 2>/dev/null)
        n=$(awk '$1 == "TOTAL_ERR_NONFATAL" {print $2}' "$base/aer_dev_nonfatal" 2>/dev/null)
        [[ $f =~ ^[0-9]+$ && $n =~ ^[0-9]+$ ]] || return 1
        out="$out $f $n"
    done
    echo "$out"
}

# 基準から増えたか読めなければ失敗
check_aer() {
    local now i
    local -a base cur
    if ! now=$(read_aer); then
        say "訂正できないエラー: 累計を読めない（$1）"
        return 1
    fi
    read -r -a base <<< "$AER_BASE"
    read -r -a cur <<< "$now"
    for i in "${!base[@]}"; do
        if [ "${cur[$i]}" -gt "${base[$i]}" ]; then
            say "訂正できないエラー: 基準から増えた（$1）基準: $AER_BASE / 現在: $now"
            return 1
        fi
    done
    say "訂正できないエラーの累計（$1）: $now（増加なし）"
}

# 8 台が Reachable で ping に答えるか。CAM_NG にそうでないカメラを入れる
cameras_ok() {
    local list serial ip state
    CAM_NG=""
    if [ "$(cat "$SYS_ROOT/class/net/$NIC/carrier" 2>/dev/null)" != 1 ]; then
        CAM_NG=" （$NIC のリンクが切れている）"
        return 1
    fi
    if ! list=$(timeout -k 2 10 "$PY" "$CAMERA_STATUS" 2>/dev/null); then
        CAM_NG=" （camera_status.py が失敗）"
        return 1
    fi
    for serial in $SERIALS; do
        read -r ip state <<< "$(awk -v s="$serial" '$1 == s {print $2, $4}' <<< "$list")"
        if [ "$state" != Reachable ] || ! ping -c 1 -W 1 -I "$NIC" "$ip" >/dev/null 2>&1; then
            CAM_NG="$CAM_NG $serial"
        fi
    done
    [ -z "$CAM_NG" ]
}

# 2 秒おきに見て、3 回続けて満たしたら成功。上限 CAM_WAIT_LIMIT 秒
wait_cameras() {
    local end=$((SECONDS + CAM_WAIT_LIMIT)) count=0
    say "カメラの応答を待つ（上限 $CAM_WAIT_LIMIT 秒）"
    while :; do
        if cameras_ok; then
            count=$((count + 1))
            if [ "$count" -ge 3 ]; then
                say "8 台が応答"
                return 0
            fi
        else
            count=0
        fi
        if [ "$SECONDS" -ge "$end" ]; then
            say "カメラの応答を確かめられない:$CAM_NG"
            return 1
        fi
        sleep "$CAM_WAIT_INTERVAL"
    done
}

# ------------------------------------------------------------
# 後始末
# ------------------------------------------------------------
CAP_PID=""
CAP_STARTING=0
PREV_BG=""
RX_TOUCHED=0

cleanup() {
    local rc=$? rx
    trap - EXIT
    # 後始末の間は中断を受け付けない（子のコマンドにも引き継がれる）
    trap '' INT TERM HUP

    # 1. 測定のスクリプトの終了を待つ。待つ間は RX を変えない
    if [ "$CAP_STARTING" = 1 ] && [ -z "$CAP_PID" ] && [ "${!:-}" != "$PREV_BG" ]; then
        CAP_PID=$!
        kill -TERM "$CAP_PID" 2>/dev/null
    fi
    if [ -n "$CAP_PID" ]; then
        say "測定のスクリプトの終了を待つ"
        while kill -0 "$CAP_PID" 2>/dev/null; do
            wait "$CAP_PID" 2>/dev/null
            sleep 0.1
        done
        CAP_PID=""
    fi

    if [ "$RX_TOUCHED" = 1 ]; then
        # 2. アプリが動いていれば RX は変えない
        if app_running; then
            say "python main.py が動いているので RX を変えない。アプリを終えてから手で実行する:"
            say "  sudo ethtool -G $NIC rx 4096"
            exit 1
        fi
        # 3. RX を 4096 に戻す
        rx=$(read_rx)
        if [ "$rx" != 4096 ]; then
            say "RX を 4096 に戻す（現在 ${rx:-読めない}）"
            sudo ethtool -G "$NIC" rx 4096
            rx=$(read_rx)
        fi
        say "RX の値: ${rx:-読めない}"
        if [ "$rx" != 4096 ]; then
            say "RX を 4096 に戻せない。手で実行する:"
            say "  sudo ethtool -G $NIC rx 4096"
            exit 1
        fi
        # 4. カメラの応答を待ち、エラーの累計を比べる
        wait_cameras || rc=1
        check_aer "後始末の後" || rc=1
    fi

    say "終了（終了コード $rc）"
    exit "$rc"
}

on_signal() {
    say "中断の信号を受けた"
    if [ "$CAP_STARTING" = 1 ] && [ -z "$CAP_PID" ] && [ "${!:-}" != "$PREV_BG" ]; then
        CAP_PID=$!
    fi
    [ -z "$CAP_PID" ] || kill -TERM "$CAP_PID" 2>/dev/null
    exit "$1"
}

# ------------------------------------------------------------
# 1. 始める前の確認（違えば何も変えずに終わる）
# ------------------------------------------------------------
SEG=${1:-}
START=${2:-1}
if [ $# -lt 1 ] || [ $# -gt 2 ] || ! [[ $SEG =~ ^[123]$ ]] || ! [[ $START =~ ^[123]$ ]]; then
    usage
    exit 2
fi

mkdir -p "$RESULTS_DIR" || exit 1
# 表示はログにも追記する。中断しても tee は残す
exec > >(trap '' INT TERM HUP; exec tee -a "$RESULTS_DIR/s$SEG-run.log") 2>&1

case $SEG in
    1) VALUES=(2048 4096 8184) ;;
    2) VALUES=(4096 8184 2048) ;;
    3) VALUES=(8184 2048 4096) ;;
esac
say "区切り $SEG（${VALUES[*]}）を $START 回目から始める"

fail() { say "始められない: $*（何も変えていない）"; exit 1; }

[ "$(id -u)" != 0 ] || fail "root で実行しない（sudo を付けずに bash で実行する）"
! app_running || fail "python main.py が動いている"
for svc in ptp4l-gm phc2sys-gm ic4-gentl-gev; do
    systemctl is-active --quiet "$svc" || fail "$svc が active でない"
done
for dev in $PCIE_DEVICES; do
    speed=$(cat "$SYS_ROOT/bus/pci/devices/$dev/current_link_speed" 2>/dev/null)
    width=$(cat "$SYS_ROOT/bus/pci/devices/$dev/current_link_width" 2>/dev/null)
    [ "$speed" = "5.0 GT/s PCIe" ] && [ "$width" = 2 ] ||
        fail "$dev の PCIe が ${speed:-読めない} x${width:-?}（5.0 GT/s PCIe x2 ではない）"
done

# ------------------------------------------------------------
# 2. sudo と、訂正できないエラーの基準
# ------------------------------------------------------------
sudo -v || fail "sudo -v に失敗"
AER_BASE=$(read_aer) || fail "訂正できないエラーの累計を読めない"
say "訂正できないエラーの累計の基準: $AER_BASE"

trap cleanup EXIT
trap 'on_signal 130' INT
trap 'on_signal 143' TERM
trap 'on_signal 129' HUP

# ------------------------------------------------------------
# 3. 各回
# ------------------------------------------------------------
for ((run = START; run <= 3; run++)); do
    value=${VALUES[$((run - 1))]}
    label="s$SEG-$run-$value"
    say "===== $label ====="

    # 3-1. RX
    changed=0
    if [ "$(read_rx)" != "$value" ]; then
        RX_TOUCHED=1
        changed=1
        say "RX を $value にする"
        sudo ethtool -G "$NIC" rx "$value" || { say "RX の変更に失敗"; exit 1; }
    fi
    rx=$(read_rx)
    [ "$rx" = "$value" ] || { say "RX が ${rx:-読めない}（$value ではない）"; exit 1; }
    say "RX の値: $rx"

    # 3-2. カメラを開かずに応答を待つ
    wait_cameras || exit 1
    if [ "$changed" = 1 ]; then
        check_aer "$label の RX の変更の後" || exit 1
    fi

    # 3-3. PTP
    say "PTP Slave を待つ（上限 約 10 分）"
    ptp_log=$(mktemp) || exit 1
    "$PY" "$PTP_WAIT" 2>&1 | tee "$ptp_log"
    ptp_rc=${PIPESTATUS[0]}
    if [ "$ptp_rc" != 0 ] || ! grep -q "ALL SLAVE" "$ptp_log"; then
        rm -f "$ptp_log"
        say "8 台が PtpStatus Slave にならない（終了コード $ptp_rc）"
        exit 1
    fi
    rm -f "$ptp_log"
    say "Slave を確認。$PTP_SETTLE 秒待つ"
    sleep "$PTP_SETTLE"

    # 3-4. 測定
    say "測定を始める: $label"
    PREV_BG=${!:-}
    CAP_STARTING=1
    # 端末を閉じたときの HUP で後始末なしに死なないよう、無視させて起動する（中断は TERM で伝える）
    (trap '' HUP; exec "$PY" "$CAPTURE" --sync --fps 50 --expect-rx "$value" --duration 300 \
        --out "$RESULTS_DIR" --label "$label") &
    CAP_PID=$!
    CAP_STARTING=0
    wait "$CAP_PID"
    cap_rc=$?
    CAP_PID=""
    say "測定の終了コード: $cap_rc"

    check_aer "$label の測定の後" || exit 1
    [ "$cap_rc" = 0 ] || { say "$label が失敗したので、残りの回は行わない"; exit 1; }
done

say "区切り $SEG の全部の回が終わった"
exit 0
