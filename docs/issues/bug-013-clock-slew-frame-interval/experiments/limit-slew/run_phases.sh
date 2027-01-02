#!/bin/bash
# bug-013 の試験。録画中に NTP の測定値へ 0.6 ms のずれを足したり外したりして、時計の乱れをわざと起こす。
# 使い方: sudo bash run_phases.sh   （30〜35 分。録画は別のプログラムが始める）
# 終わるとき、NTP サーバーの設定は必ず元に戻す。直す速さの上限は、最後まで進んだときだけ残し、途中で止まったら外す。
set -eu
[ "$EUID" -eq 0 ] || { echo "sudo で実行してください"; exit 1; }
H=$(cd "$(dirname "$0")" && pwd); R=$H/results; S=/etc/chrony/sources.d/synchrocap.sources
[ ! -e "$R/phases.log" ] || { echo "$R/phases.log が既にある。中止"; exit 1; }
! grep -rqs '^maxslewrate' /etc/chrony || { echo "maxslewrate が既にある。中止"; exit 1; }
B=$(mktemp); cp -p "$S" "$B"; LIMIT=0; DONE=0
log() { echo "$(date +%s.%N) $*" | tee -a "$R/phases.log"; }
restore() {
    local bad=0
    trap - EXIT INT TERM HUP; set +e
    cat "$B" > "$S"
    if [ "$LIMIT" = 1 ] && [ "$DONE" = 0 ]; then
        if bash "$H/revert_slew_limit.sh"; then log limit_removed; else log revert_failed; bad=1; fi
    fi
    if cmp -s "$B" "$S" && chronyc reload sources >/dev/null; then rm -f "$B"; else log "sources_failed $B"; bad=1; fi
    if [ "$bad" = 0 ]; then log restored; else log restore_failed; fi
    [ "$bad" = 0 ] && [ "$DONE" = 1 ]; exit $?
}
trap restore EXIT; trap 'exit 1' INT TERM HUP
inject() { echo "server 2001:2f8:1f:156::117 iburst prefer offset $2" > "$S"; log "$1 $2"; chronyc reload sources >/dev/null; }
# chronyd の起動後、時計の更新（Ref time の変化）が 3 回済むのを待つ。最大 420 秒。
# chronyc が失敗した回、同期していない回（Leap status が Normal 以外）、Ref time が数値でない回は数えない
wait_updates() {
    local last="" out now n=0 end=$((SECONDS + 420))
    while [ "$SECONDS" -lt "$end" ]; do
        if out=$(chronyc -n -c tracking) && [[ $out =~ ^[0-9A-F]{8},[^,]+,[0-9]+,([1-9][0-9]*\.[0-9]+),.*,Normal$ ]]; then
            now=${BASH_REMATCH[1]}
            [ "$now" = "$last" ] || { last=$now; n=$((n + 1)); log "update$n $now"; }
        fi
        [ "$n" -lt 3 ] || return 0
        sleep 1
    done
    return 1
}
log waiting
for _ in $(seq 600); do [ -e "$R/recording.started" ] && break; sleep 1; done
[ -e "$R/recording.started" ] || { log "no recording"; exit 1; }
log recording
inject settle 0; sleep 60
for v in 0.0006 0 0.0006 0; do inject before "$v"; sleep 60; done
log apply; LIMIT=1; bash "$H/apply_slew_limit.sh"
wait_updates || { log "3 updates not seen"; exit 1; }
sleep 30
for v in 0.0006 0 0.0006 0 0.0006 0 0.0006 0; do inject after "$v"; sleep 150; done
log done; DONE=1
