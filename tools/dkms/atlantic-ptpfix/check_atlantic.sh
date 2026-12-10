#!/usr/bin/env bash
# bug-010: 修正版 atlantic ドライバが効いている状態かを確かめる。root 不要。
# 使い方: check_atlantic.sh（引数なし）
set -u

EXPECTED_KERNEL="7.0.0-44-generic"
HOLD_PACKAGES=(
    linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04
    linux-image-7.0.0-44-generic linux-modules-7.0.0-44-generic linux-headers-7.0.0-44-generic
    linux-hwe-7.0-headers-7.0.0-44 linux-tools-7.0.0-44-generic linux-hwe-7.0-tools-7.0.0-44
    linux-main-modules-zfs-7.0.0-44-generic linux-main-modules-v4l2loopback-7.0.0-44-generic
)

problems=()
kernel="$(uname -r)"

# 1. カーネルが期待どおりか
if [ "$kernel" != "$EXPECTED_KERNEL" ]; then
    problems+=("カーネルが $EXPECTED_KERNEL ではない（実際: $kernel）")
fi

# 2. updates/dkms に atlantic のモジュールがあるか
module_file=""
for f in "/lib/modules/$kernel/updates/dkms/atlantic.ko" "/lib/modules/$kernel/updates/dkms/atlantic.ko.zst"; do
    if [ -f "$f" ]; then
        module_file="$f"
        break
    fi
done
if [ -z "$module_file" ]; then
    problems+=("/lib/modules/$kernel/updates/dkms/ に atlantic.ko（.zst）が無い")
fi

# 3. 読み込み中の srcversion が DKMS 版と一致するか
loaded_srcversion=""
if [ -r /sys/module/atlantic/srcversion ]; then
    loaded_srcversion="$(cat /sys/module/atlantic/srcversion)"
fi
if [ -z "$loaded_srcversion" ]; then
    problems+=("/sys/module/atlantic/srcversion が読めない（atlantic が読み込まれていない）")
elif [ -z "$module_file" ]; then
    problems+=("srcversion を比較できない（DKMS 版のモジュールが無い）")
else
    dkms_srcversion="$(modinfo -F srcversion "$module_file" 2>/dev/null || true)"
    if [ "$loaded_srcversion" != "$dkms_srcversion" ]; then
        problems+=("読み込み中の atlantic の srcversion（$loaded_srcversion）が DKMS 版（${dkms_srcversion:-不明}）と一致しない")
    fi
fi

# 4. カーネル関連パッケージが hold されているか
held="$(apt-mark showhold 2>/dev/null || true)"
missing=()
for pkg in "${HOLD_PACKAGES[@]}"; do
    if ! grep -qxF "$pkg" <<<"$held"; then
        missing+=("$pkg")
    fi
done
if [ "${#missing[@]}" -gt 0 ]; then
    problems+=("hold されていないパッケージがある: ${missing[*]}")
fi

if [ "${#problems[@]}" -eq 0 ]; then
    echo "OK"
    exit 0
fi

for p in "${problems[@]}"; do
    echo "$p" >&2
    logger -t atlantic-ptpfix -p user.err -- "$p"
done

if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v notify-send >/dev/null 2>&1; then
    body="$(printf '%s\n' "${problems[@]}")"
    notify-send -u critical "atlantic-ptpfix: PTP の修正版ドライバが無効" "$body"
fi
exit 1
