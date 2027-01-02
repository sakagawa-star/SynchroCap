#!/bin/bash
# bug-013: chrony が時計を直す速さに上限を付ける。使い方: sudo bash apply_slew_limit.sh
# 途中で失敗したら、2 つの設定ファイルを変更前に戻し、chrony を起動し直して、終了コード 1 で終わる。
# 付けた後に元へ戻す: sudo bash revert_slew_limit.sh
set -eu
[ "$EUID" -eq 0 ] || { echo "sudo で実行してください"; exit 1; }
M=/etc/chrony/chrony.conf; C=/etc/chrony/conf.d/synchrocap-server.conf
grep -qxE 'makestep (1|0\.001) 3' "$M" || { echo "$M に makestep 1 3 がない。何も変えずに終わる"; exit 1; }
T=$(mktemp -d); cp -p "$M" "$T/main"; cp -p "$C" "$T/conf"; OK=0
finish() {
    trap - EXIT INT TERM HUP
    if [ "$OK" = 0 ]; then
        cat "$T/main" > "$M"; cat "$T/conf" > "$C"
        systemctl restart chrony || echo "chrony を起動できない。systemctl status chrony を見ること"
        echo "失敗したので、設定を変更前に戻した"
    fi
    rm -rf "$T"; [ "$OK" = 1 ]
}
trap finish EXIT; trap 'exit 1' INT TERM HUP
sed -i 's/^makestep 1 3$/makestep 0.001 3/' "$M"
grep -qx 'maxslewrate 5' "$C" || echo 'maxslewrate 5' >> "$C"
grep -qx 'makestep 0.001 3' "$M"; grep -qx 'maxslewrate 5' "$C"
systemctl restart chrony
sleep 2; systemctl is-active --quiet chrony; chronyc -n tracking >/dev/null
OK=1; echo "上限を付けた"
