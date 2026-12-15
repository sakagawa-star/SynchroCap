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
