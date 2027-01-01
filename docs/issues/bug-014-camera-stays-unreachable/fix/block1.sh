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

