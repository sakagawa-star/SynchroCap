#!/bin/bash
# bug-011 実験（max-frequency-2）: phc2sys-gm を既定の設定にする（criteria.md 3 章）
# ドロップイン max-frequency.conf を退避先に移し、daemon-reload と restart をする。
# /etc/phc2sys-gm.conf は残す（-f が無ければ読まれない）。
set -euo pipefail
DROPIN=/etc/systemd/system/phc2sys-gm.service.d/max-frequency.conf
BACKUP_DIR=/root/bug-011-backup
if [ ! -f "$DROPIN" ]; then
    echo "中止: $DROPIN が無い（すでに既定の設定の可能性）" >&2
    exit 1
fi
mkdir -p "$BACKUP_DIR"
mv "$DROPIN" "$BACKUP_DIR/max-frequency.conf"
echo "--- 退避した: $BACKUP_DIR/max-frequency.conf"
systemctl daemon-reload
echo "--- 反映時刻（restart の直前）"
date '+%F %T.%N'
systemctl restart phc2sys-gm
sleep 3
echo "--- 設定の反映の確認（C1）"
ls -la /etc/systemd/system/phc2sys-gm.service.d/ || true
systemctl show phc2sys-gm -p MainPID -p InvocationID -p ExecStart --no-pager
ps -o pid,args -p "$(systemctl show phc2sys-gm -p MainPID --value)"
