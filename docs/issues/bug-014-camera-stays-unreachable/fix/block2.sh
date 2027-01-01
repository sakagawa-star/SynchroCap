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

