#!/bin/bash
# bug-011 実験（max-frequency-2）: phc2sys-gm を案 D の設定（max_frequency 1000000）にする（criteria.md 3 章）
# ドロップイン max-frequency.conf を ../max-frequency/criteria.md 2 章と同じ中身で作り、daemon-reload と restart をする。
set -euo pipefail
CONF=/etc/phc2sys-gm.conf
DIR=/etc/systemd/system/phc2sys-gm.service.d
DROPIN=$DIR/max-frequency.conf
EXPECTED=$'[global]\nmax_frequency 1000000'
if [ ! -f "$CONF" ] || [ "$(cat "$CONF")" != "$EXPECTED" ]; then
    echo "中止: $CONF が無いか、中身が想定（[global] / max_frequency 1000000 の 2 行）と違う" >&2
    exit 1
fi
mkdir -p "$DIR"
cat > "$DROPIN" <<'DROPIN_EOF'
[Service]
ExecStart=
ExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w
DROPIN_EOF
echo "--- ドロップインの中身"
cat "$DROPIN"
systemctl daemon-reload
echo "--- 反映時刻（restart の直前）"
date '+%F %T.%N'
systemctl restart phc2sys-gm
sleep 3
echo "--- 設定の反映の確認（C1）"
cat "$CONF"
systemctl show phc2sys-gm -p MainPID -p InvocationID -p ExecStart --no-pager
ps -o pid,args -p "$(systemctl show phc2sys-gm -p MainPID --value)"
