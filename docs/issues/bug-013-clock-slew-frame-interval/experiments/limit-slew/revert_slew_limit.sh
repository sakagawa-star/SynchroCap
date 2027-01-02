#!/bin/bash
# bug-013: apply_slew_limit.sh が変えた 2 行だけを元に戻す。使い方: sudo bash revert_slew_limit.sh
# 途中で失敗しても残りを続け、2 行が元に戻って chrony が動いていれば終了コード 0、そうでなければ 1 で終わる。
set -u
[ "$EUID" -eq 0 ] || { echo "sudo で実行してください"; exit 1; }
M=/etc/chrony/chrony.conf; C=/etc/chrony/conf.d/synchrocap-server.conf
sed -i 's/^makestep 0\.001 3$/makestep 1 3/' "$M"
sed -i '/^maxslewrate 5$/d' "$C"
STARTED=1; systemctl restart chrony || { sleep 2; systemctl restart chrony; } || STARTED=0
sleep 2
if [ "$STARTED" = 1 ] && grep -qx 'makestep 1 3' "$M" && ! grep -qx 'maxslewrate 5' "$C" && systemctl is-active --quiet chrony; then
    echo "上限を外した"
else
    echo "元に戻せない。$M の makestep 1 3、$C の maxslewrate 5 の削除、systemctl status chrony を確かめること"; exit 1
fi
