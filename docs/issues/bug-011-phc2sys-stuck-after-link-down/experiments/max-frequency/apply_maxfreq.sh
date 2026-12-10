#!/bin/bash
# bug-011 実験: phc2sys-gm に -f /etc/phc2sys-gm.conf を足すドロップインを作り、反映する
# （criteria.md「2. 変える設定」「設定の反映の確認」）
set -e
cat > /etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/sbin/phc2sys -f /etc/phc2sys-gm.conf -s CLOCK_REALTIME -c enp7s0 -O 0 -w
EOF
echo "--- ドロップインの中身"
cat /etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf
systemctl daemon-reload
echo "--- 反映時刻（restart の直前）"
date '+%F %T.%N'
systemctl restart phc2sys-gm
sleep 3
echo "--- 設定の反映の確認（C1）"
cat /etc/phc2sys-gm.conf
systemctl show phc2sys-gm -p MainPID -p InvocationID -p ExecStart --no-pager
ps -o pid,args -p "$(systemctl show phc2sys-gm -p MainPID --value)"
