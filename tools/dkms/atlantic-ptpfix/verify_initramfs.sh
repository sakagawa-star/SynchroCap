#!/usr/bin/env bash
# bug-010: 再起動してよい状態かを確かめる。読み取り専用（何も変更しない）。
# 使い方: verify_initramfs.sh precheck | applied | removed
#   precheck: 変更を始める前（前提の確認）
#   applied : 修正を入れた後
#   removed : 元に戻した後
# /boot/grub/grub.cfg を読むため、本番の確認は sudo で実行する。
# 試験用の環境変数 VERIFY_IMG: 設定すると A4・A5・R3・R4 で調べるイメージを IMG の代わりにこれにする
# （試験モード。再起動の判定には使えない。全項目 OK でも終了コードは 2）。
# このファイルを source したときは main を実行しない（自動テストが関数を呼ぶため）。
set -u
export LC_ALL=C

KVER="7.0.0-44-generic"
IMG="/boot/initrd.img-7.0.0-44-generic"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK_SRC="$SCRIPT_DIR/initramfs-hook"
HOOK_DST="/etc/initramfs-tools/hooks/atlantic-ptpfix"
RECOVERY_KVER="6.17.0-35-generic"
NIC_PCI="0000:07:00.0"
NVME_PCI="0000:04:00.0"
DKMS_REG="/var/lib/dkms/atlantic-ptpfix/7.0.0-44.44"
GRUB_CFG="/boot/grub/grub.cfg"
ATLANTIC_RE='/kernel/drivers/net/ethernet/aquantia/atlantic/atlantic\.ko[^/]*$'

TMP=""
NG_COUNT=0
TARGET_IMG="$IMG"

ok() { echo "OK: $1"; }
ng() { echo "NG: $1: $2"; NG_COUNT=$((NG_COUNT + 1)); }

# 結果の報告（件数 0 なら ok、そうでなければ ng）。引数: 項目名, 理由（空なら OK）
report() {
    if [ -z "$2" ]; then ok "$1"; else ng "$1" "$2"; fi
}

# ---------------------------------------------------------------- イメージ関連

# 参照用イメージを作る（フック無し）。引数: 版 V。成功すると標準出力にイメージのパスを出す。
# 失敗すると理由を標準出力に出して終了コード 1。
make_ref_image() {
    local v="$1" conf img
    if [ ! -f "/lib/modules/$v/modules.dep" ]; then
        echo "/lib/modules/$v/modules.dep が無い"
        return 1
    fi
    conf="$TMP/etc-initramfs-tools-$v"
    img="$TMP/ref-$v.img"
    rm -rf "$conf"
    if ! cp -a /etc/initramfs-tools "$conf"; then
        echo "/etc/initramfs-tools を複製できない"
        return 1
    fi
    rm -f "$conf/hooks/atlantic-ptpfix"
    if ! mkinitramfs -d "$conf" -o "$img" "$v" >/dev/null 2>"$TMP/mkinitramfs-$v.err"; then
        echo "参照用イメージの作成（mkinitramfs）に失敗した: $(head -c 300 "$TMP/mkinitramfs-$v.err" | tr '\n' ' ')"
        return 1
    fi
    if [ ! -s "$img" ]; then
        echo "参照用イメージが空"
        return 1
    fi
    echo "$img"
}

# イメージの一覧を取る。引数: イメージ, 出力ファイル。終了コード 0 のときだけ成功。
list_image() {
    lsinitramfs "$1" >"$2" 2>"$2.err"
}

# イメージを展開して起動時の姿を作る。引数: イメージ, 名前, 版。
# $TMP/<名前> に展開し、区画を名前順に重ねたものを $TMP/<名前>.merged に作る。
# 失敗すると理由を標準出力に出して終了コード 1。
extract_image() {
    local img="$1" name="$2" v="$3" d
    rm -rf "$TMP/$name" "$TMP/$name.merged"
    mkdir -p "$TMP/$name" "$TMP/$name.merged"
    if ! unmkinitramfs "$img" "$TMP/$name" >/dev/null 2>"$TMP/$name.unmk.err"; then
        echo "$img の展開（unmkinitramfs）に失敗した"
        return 1
    fi
    if [ ! -f "$TMP/$name/main/usr/lib/modules/$v/modules.dep" ]; then
        echo "展開した main に usr/lib/modules/$v/modules.dep が無い"
        return 1
    fi
    for d in "$TMP/$name"/*/; do
        [ -d "$d" ] || continue
        if ! cp -a "$d". "$TMP/$name.merged/"; then
            echo "区画 $d を重ねられない"
            return 1
        fi
    done
}

# 起動に必要なものの確認。引数: 一覧ファイル, 起動時の姿のディレクトリ, 版 V。
# 問題があれば理由を標準出力に出して終了コード 1、無ければ終了コード 0。
check_boot_needs() {
    local list="$1" merged="$2" v="$3"
    local host_dep="/lib/modules/$v/modules.dep" w lines rootn
    local nvme_line nvme_path deps p d dpath f r other
    w="$(mktemp -d)" || { echo "一時ディレクトリを作れない"; return 1; }

    # 1. init
    if ! grep -qxF 'init' "$list"; then
        echo "一覧に init が無い"; rm -rf "$w"; return 1
    fi

    # 2. ホストの modules.dep から期待する nvme 依存
    if [ ! -f "$host_dep" ]; then
        echo "/lib/modules/$v/modules.dep が無い"; rm -rf "$w"; return 1
    fi
    lines="$(grep -c '^kernel/drivers/nvme/host/nvme\.ko' "$host_dep")"
    if [ "$lines" != "1" ]; then
        echo "ホストの modules.dep の nvme.ko の行が 1 行でない（$lines 行）"; rm -rf "$w"; return 1
    fi
    nvme_line="$(grep '^kernel/drivers/nvme/host/nvme\.ko' "$host_dep")"
    nvme_path="${nvme_line%%:*}"
    deps="${nvme_line#*:}"
    {
        echo "$nvme_path"
        for d in $deps; do echo "$d"; done
    } | sort -u >"$w/expected"

    # 3. 一覧に usr/lib/modules/V/<パス> がある
    while IFS= read -r p; do
        if ! grep -qxF "usr/lib/modules/$v/$p" "$list"; then
            echo "一覧に usr/lib/modules/$v/$p が無い"; rm -rf "$w"; return 1
        fi
    done <"$w/expected"

    # 4. 索引ファイル
    for f in modules.dep.bin modules.alias.bin; do
        if [ ! -s "$merged/usr/lib/modules/$v/$f" ]; then
            echo "起動時の姿の usr/lib/modules/$v/$f が無い、または空"; rm -rf "$w"; return 1
        fi
    done

    # 5. イメージ内の設定で nvme が解決される
    rootn="$(readlink -f "$merged")"
    for d in usr/lib/modprobe.d etc/modprobe.d; do
        dpath="$(readlink -f "$merged/$d")"
        case "$dpath" in
        "$rootn"/*) ;;
        *) echo "イメージ内の modprobe 設定のリンクを解決できない（$d が外を指す、または無い）"; rm -rf "$w"; return 1 ;;
        esac
        if [ ! -d "$dpath" ]; then
            echo "イメージ内の modprobe 設定のリンクを解決できない（$d がディレクトリでない）"; rm -rf "$w"; return 1
        fi
    done
    for other in run/modprobe.d usr/local/lib/modprobe.d lib/modprobe.d; do
        if [ -e "$merged/$other" ] || [ -L "$merged/$other" ]; then
            if [ "$other" = "lib/modprobe.d" ] \
                && [ "$(readlink -f "$merged/$other")" = "$(readlink -f "$merged/usr/lib/modprobe.d")" ]; then
                continue
            fi
            echo "想定外の設定場所 $other がある"; rm -rf "$w"; return 1
        fi
    done
    mkdir -p "$w/conf"
    for d in usr/lib/modprobe.d etc/modprobe.d; do
        dpath="$(readlink -f "$merged/$d")"
        for f in "$dpath"/*.conf; do
            if [ ! -e "$f" ] && [ ! -L "$f" ]; then
                continue
            fi
            r="$(readlink -f "$f")"
            case "$r" in
            "$rootn"/*) ;;
            *) echo "イメージ内の modprobe 設定のリンクを解決できない（$f）"; rm -rf "$w"; return 1 ;;
            esac
            if [ ! -f "$r" ]; then
                echo "イメージ内の modprobe 設定のリンクを解決できない（$f の参照先が通常ファイルでない）"; rm -rf "$w"; return 1
            fi
        done
    done
    for d in usr/lib/modprobe.d etc/modprobe.d; do
        dpath="$(readlink -f "$merged/$d")"
        for f in "$dpath"/*.conf; do
            if [ ! -e "$f" ] && [ ! -L "$f" ]; then
                continue
            fi
            if ! cp -L "$f" "$w/conf/$(basename "$f")"; then
                echo "設定 $f をコピーできない"; rm -rf "$w"; return 1
            fi
        done
    done
    if [ -n "$(find "$w/conf" -type l)" ]; then
        echo "コピー後の設定にリンクが残っている"; rm -rf "$w"; return 1
    fi
    if [ ! -r "/sys/bus/pci/devices/$NVME_PCI/modalias" ]; then
        echo "/sys/bus/pci/devices/$NVME_PCI/modalias が読めない"; rm -rf "$w"; return 1
    fi
    modprobe -C "$w/conf" -d "$merged" --set-version "$v" --show-depends \
        "$(cat "/sys/bus/pci/devices/$NVME_PCI/modalias")" >"$w/mp.out" 2>"$w/mp.err"
    r=$?
    if [ "$r" -ne 0 ]; then
        echo "modprobe --show-depends が終了コード $r（$(head -c 200 "$w/mp.err" | tr '\n' ' ')）"; rm -rf "$w"; return 1
    fi
    if [ -s "$w/mp.err" ]; then
        echo "modprobe --show-depends の標準エラーが空でない（$(head -c 200 "$w/mp.err" | tr '\n' ' ')）"; rm -rf "$w"; return 1
    fi
    awk '$1 == "insmod" { print $2 }' "$w/mp.out" \
        | sed -e "s#^$merged/lib/modules/$v/##" -e "s#^$rootn/lib/modules/$v/##" \
        | sort -u >"$w/resolved"
    if ! cmp -s "$w/expected" "$w/resolved"; then
        echo "nvme の解決結果がホストの modules.dep の期待と一致しない（解決: $(tr '\n' ' ' <"$w/resolved")）"
        rm -rf "$w"; return 1
    fi
    while IFS= read -r p; do
        if [ ! -e "$merged/usr/lib/modules/$v/$p" ]; then
            echo "解決されたファイル $p が起動時の姿に無い"; rm -rf "$w"; return 1
        fi
    done <"$w/resolved"
    rm -rf "$w"
    return 0
}

# ---------------------------------------------------------------- grub.cfg 関連

# grub.cfg を読めなければ標準出力に理由を出して終了コード 1
grub_readable() {
    if [ ! -r "$GRUB_CFG" ]; then
        echo "$GRUB_CFG を読めない。root で実行すること"
        return 1
    fi
    return 0
}

# 復旧用カーネルのメニュー項目（タイトルに V を含み recovery mode を含まない）のブロックに、
# linux と initrd の行が正しくあるかを調べる。引数: V。0: ある、1: 無い
grub_has_recovery_entry() {
    local v="$1"
    awk -v v="$v" '
    function words(s,   n) { gsub(/^[ \t]+/, "", s); n = split(s, W, /[ \t]+/); return n }
    {
        line = $0
        if (!inblk) {
            t = line; sub(/^[ \t]+/, "", t)
            if (t ~ /^menuentry[ \t]/) {
                title = t
                if (index(title, v) > 0 && index(title, "recovery mode") == 0) {
                    inblk = 1; depth = 0; hl = 0; hi = 0
                } else {
                    next
                }
            } else {
                next
            }
        }
        n = words(line)
        if (W[1] == "linux" && W[2] == "/boot/vmlinuz-" v) hl = 1
        if (W[1] == "initrd" && W[2] == "/boot/initrd.img-" v) hi = 1
        o = gsub(/\{/, "{", line); c = gsub(/\}/, "}", line)
        depth += o - c
        if (depth <= 0) {
            if (hl && hi) found = 1
            inblk = 0
        }
    }
    END { exit(found ? 0 : 1) }
    ' "$GRUB_CFG"
}

# 最初の menuentry のブロック内の最初の linux の行の 2 番目の語を出す
grub_first_entry_kernel() {
    awk '
    {
        line = $0
        t = line; sub(/^[ \t]+/, "", t)
        if (!inblk) {
            if (t ~ /^menuentry[ \t]/) { inblk = 1; depth = 0 } else { next }
        }
        n = split(t, W, /[ \t]+/)
        if (!got && W[1] == "linux") { print W[2]; got = 1 }
        o = gsub(/\{/, "{", line); c = gsub(/\}/, "}", line)
        depth += o - c
        if (depth <= 0) { exit }
    }
    ' "$GRUB_CFG"
}

# 語のリスト（引数）に、ネットワークを使う起動引数が無いかを調べる。問題があれば理由を出して 1
check_cmdline_words() {
    local w
    for w in "$@"; do
        case "$w" in
        ip=* | nfsroot=* | root=/dev/nfs)
            echo "ネットワークを使う起動引数 $w がある"; return 1 ;;
        boot=*)
            if [ "$w" != "boot=local" ]; then
                echo "起動引数 $w がある（boot=local 以外）"; return 1
            fi ;;
        esac
    done
    return 0
}

# ---------------------------------------------------------------- 各項目

item_q1() {
    local r=""
    [ -f "/lib/modules/$KVER/modules.dep" ] || r="/lib/modules/$KVER/modules.dep が無い"
    [ -f "/boot/vmlinuz-$KVER" ] || r="$r /boot/vmlinuz-$KVER が無い"
    report "Q1 版" "$r"
}

item_q2() {
    local src disk dev
    src="$(findmnt -n -o SOURCE / 2>/dev/null || true)"
    case "$src" in
    /dev/nvme*) ;;
    *) ng "Q2 ルートディスク" "ルートが /dev/nvme* ではない（$src）"; return ;;
    esac
    disk="$(lsblk -no PKNAME "$src" 2>/dev/null | head -n 1)"
    if [ -z "$disk" ]; then
        ng "Q2 ルートディスク" "$src の親ディスクを求められない"; return
    fi
    dev="$(readlink -f "/sys/block/$disk/device/device" 2>/dev/null || true)"
    case "$dev" in
    */"$NVME_PCI") ok "Q2 ルートディスク" ;;
    *) ng "Q2 ルートディスク" "$disk の PCI が $NVME_PCI ではない（$dev）" ;;
    esac
}

item_q3() {
    local r="" reason cmdline cfgwords set_lines bad first conf
    local -a words
    # (4) grub.cfg を読めるか
    if ! reason="$(grub_readable)"; then
        ng "Q3 起動時にネットワークを使わない" "$reason"; return
    fi
    # (1) 引数
    # shellcheck disable=SC2206
    words=($(cat /proc/cmdline))
    if ! reason="$(check_cmdline_words "${words[@]}")"; then
        r="/proc/cmdline: $reason"
    fi
    if [ -z "$r" ]; then
        cfgwords="$(awk -v k="/boot/vmlinuz-$KVER" '
            { t = $0; sub(/^[ \t]+/, "", t); n = split(t, W, /[ \t]+/)
              if (W[1] == "linux" && W[2] == k) { for (i = 3; i <= n; i++) print W[i] } }' "$GRUB_CFG")"
        # shellcheck disable=SC2206
        words=($cfgwords)
        if [ "${#words[@]}" -gt 0 ] && ! reason="$(check_cmdline_words "${words[@]}")"; then
            r="grub.cfg: $reason"
        fi
    fi
    # (2) 次回に選ばれる項目
    if [ -z "$r" ]; then
        set_lines="$(grep -E '^[[:space:]]*set default=' "$GRUB_CFG" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
        if [ -z "$set_lines" ]; then
            r="grub.cfg に set default= の行が無い"
        else
            bad="$(printf '%s\n' "$set_lines" | grep -vxF -e 'set default="${next_entry}"' -e 'set default="0"' || true)"
            if [ -n "$bad" ]; then
                r="grub.cfg の set default= が想定外（$bad）"
            fi
        fi
    fi
    if [ -z "$r" ]; then
        if ! conf="$(grub-editenv list 2>/dev/null)"; then
            r="grub-editenv list が失敗した"
        elif [ -n "$conf" ]; then
            r="grub の環境ブロックが空でない（$conf）"
        fi
    fi
    if [ -z "$r" ]; then
        first="$(grub_first_entry_kernel)"
        if [ "$first" != "/boot/vmlinuz-$KVER" ]; then
            r="grub.cfg の最初のメニュー項目が /boot/vmlinuz-$KVER ではない（$first）"
        fi
    fi
    # (3) initramfs の設定
    if [ -z "$r" ]; then
        conf="$(grep -h '^[[:space:]]*BOOT=' /etc/initramfs-tools/initramfs.conf /etc/initramfs-tools/conf.d/* 2>/dev/null \
            | sed -e 's/^[[:space:]]*BOOT=//' -e 's/["'"'"']//g' -e 's/[[:space:]]*$//' | grep -vxF 'local' || true)"
        if [ -n "$conf" ]; then
            r="initramfs の設定に BOOT=local 以外がある（$conf）"
        fi
    fi
    report "Q3 起動時にネットワークを使わない" "$r"
}

item_q4() {
    local alias="/sys/bus/pci/devices/$NIC_PCI/modalias" out
    if [ ! -r "$alias" ]; then
        ng "Q4 NIC" "$alias が読めない"; return
    fi
    if ! out="$(modprobe --set-version "$KVER" --show-depends "$(cat "$alias")" 2>&1)"; then
        ng "Q4 NIC" "modprobe --show-depends が失敗した"; return
    fi
    if grep -q 'atlantic\.ko' <<<"$out"; then
        ok "Q4 NIC"
    else
        ng "Q4 NIC" "modprobe の出力に atlantic.ko が無い"
    fi
}

# 復旧用カーネルの確認（Q5 と A6 で共通）。引数: 項目名
item_recovery() {
    local name="$1" r="" reason ref
    local rimg="/boot/initrd.img-$RECOVERY_KVER"
    if [ ! -f "/boot/vmlinuz-$RECOVERY_KVER" ]; then
        ng "$name" "/boot/vmlinuz-$RECOVERY_KVER が無い"; return
    fi
    if [ ! -f "$rimg" ]; then
        ng "$name" "$rimg が無い"; return
    fi
    if ! reason="$(grub_readable)"; then
        ng "$name" "$reason"; return
    fi
    if ! grub_has_recovery_entry "$RECOVERY_KVER"; then
        ng "$name" "grub.cfg に $RECOVERY_KVER のメニュー項目（linux と initrd の行）が無い"; return
    fi
    if ! ref="$(make_ref_image "$RECOVERY_KVER")"; then
        ng "$name" "$ref"; return
    fi
    if ! list_image "$ref" "$TMP/rec-ref.lst"; then
        ng "$name" "参照用イメージの一覧を最後まで取れない"; return
    fi
    if ! list_image "$rimg" "$TMP/rec.lst"; then
        ng "$name" "$rimg の一覧を最後まで取れない"; return
    fi
    sort -u "$TMP/rec-ref.lst" >"$TMP/rec-ref.srt"
    sort -u "$TMP/rec.lst" >"$TMP/rec.srt"
    if ! cmp -s "$TMP/rec-ref.srt" "$TMP/rec.srt"; then
        ng "$name" "$rimg の一覧が参照用イメージと一致しない"; return
    fi
    if ! grep -qE "$ATLANTIC_RE" "$TMP/rec.lst"; then
        ng "$name" "$rimg に atlantic が無い"; return
    fi
    if ! reason="$(extract_image "$rimg" rec "$RECOVERY_KVER")"; then
        ng "$name" "$reason"; return
    fi
    if ! reason="$(check_boot_needs "$TMP/rec.lst" "$TMP/rec.merged" "$RECOVERY_KVER")"; then
        ng "$name" "起動に必要なものの確認: $reason"; return
    fi
    report "$name" "$r"
}

item_a1() {
    if [ -e "/lib/modules/$KVER/updates/dkms/atlantic.ko" ] || [ -e "/lib/modules/$KVER/updates/dkms/atlantic.ko.zst" ]; then
        ok "A1 DKMS 版"
    else
        ng "A1 DKMS 版" "/lib/modules/$KVER/updates/dkms/ に atlantic.ko（.zst）が無い"
    fi
}

item_a2() {
    local alias="/sys/bus/pci/devices/$NIC_PCI/modalias" out
    if [ ! -r "$alias" ]; then
        ng "A2 実機の PCI ID からの選択" "$alias が読めない"; return
    fi
    if ! out="$(modprobe --set-version "$KVER" --show-depends "$(cat "$alias")" 2>&1)"; then
        ng "A2 実機の PCI ID からの選択" "modprobe --show-depends が失敗した"; return
    fi
    if grep -q '/updates/dkms/atlantic\.ko' <<<"$out"; then
        ok "A2 実機の PCI ID からの選択"
    else
        ng "A2 実機の PCI ID からの選択" "出力に /updates/dkms/atlantic.ko が無い（$(tr '\n' ' ' <<<"$out")）"
    fi
}

item_a3() {
    local r=""
    if [ ! -f "$HOOK_DST" ]; then
        r="$HOOK_DST が無い"
    elif [ ! -x "$HOOK_DST" ]; then
        r="$HOOK_DST に実行権限が無い"
    elif ! cmp -s "$HOOK_SRC" "$HOOK_DST"; then
        r="$HOOK_DST の内容が $HOOK_SRC と違う"
    fi
    report "A3 フック" "$r"
}

# 参照用イメージ（V=KVER）との比較。引数: 項目名, 種別（applied: atlantic の 1 行だけ欠ける / removed: 完全一致）
compare_with_ref() {
    local name="$1" kind="$2" ref only_ref only_img n
    if ! ref="$(make_ref_image "$KVER")"; then
        ng "$name" "$ref"; return
    fi
    if ! list_image "$ref" "$TMP/ref.lst"; then
        ng "$name" "参照用イメージの一覧を最後まで取れない"; return
    fi
    if ! list_image "$TARGET_IMG" "$TMP/img.lst"; then
        ng "$name" "$TARGET_IMG の一覧を最後まで取れない"; return
    fi
    sort -u "$TMP/ref.lst" >"$TMP/ref.srt"
    sort -u "$TMP/img.lst" >"$TMP/img.srt"
    only_ref="$(comm -23 "$TMP/ref.srt" "$TMP/img.srt")"
    only_img="$(comm -13 "$TMP/ref.srt" "$TMP/img.srt")"
    if [ "$kind" = "removed" ]; then
        if [ -n "$only_ref" ] || [ -n "$only_img" ]; then
            ng "$name" "参照用イメージと一致しない（欠け: $(tr '\n' ' ' <<<"$only_ref") 余り: $(tr '\n' ' ' <<<"$only_img")）"
        else
            ok "$name"
        fi
        return
    fi
    if [ -n "$only_img" ]; then
        ng "$name" "参照用イメージに無い行がある（$(head -n 3 <<<"$only_img" | tr '\n' ' ')）"; return
    fi
    n="$(printf '%s' "$only_ref" | grep -c '^')"
    if [ "$n" != "1" ] || ! grep -qE "$ATLANTIC_RE" <<<"$only_ref"; then
        ng "$name" "欠けているのが atlantic の 1 行だけではない（$(head -n 5 <<<"$only_ref" | tr '\n' ' ')）"; return
    fi
    ok "$name"
}

# initramfs の modules.dep と起動に必要なもの。引数: 項目名, 種別（applied: atlantic 0 行 / removed: 1 行以上）
item_modules_dep() {
    local name="$1" kind="$2" reason cnt
    if ! reason="$(extract_image "$TARGET_IMG" img "$KVER")"; then
        ng "$name" "$reason"; return
    fi
    cnt="$(grep -c atlantic "$TMP/img/main/usr/lib/modules/$KVER/modules.dep" || true)"
    if [ "$kind" = "applied" ] && [ "$cnt" != "0" ]; then
        ng "$name" "initramfs の modules.dep に atlantic の行がある（$cnt 行）"; return
    fi
    if [ "$kind" = "removed" ] && [ "$cnt" -lt 1 ]; then
        ng "$name" "initramfs の modules.dep に atlantic の行が無い"; return
    fi
    if [ ! -s "$TMP/img.lst" ] && ! list_image "$TARGET_IMG" "$TMP/img.lst"; then
        ng "$name" "$TARGET_IMG の一覧を最後まで取れない"; return
    fi
    if ! reason="$(check_boot_needs "$TMP/img.lst" "$TMP/img.merged" "$KVER")"; then
        ng "$name" "起動に必要なものの確認: $reason"; return
    fi
    ok "$name"
}

item_r1() {
    local r=""
    if [ -e "$DKMS_REG" ] || [ -L "$DKMS_REG" ]; then
        r="$DKMS_REG がある"
    fi
    if compgen -G "/lib/modules/$KVER/updates/dkms/atlantic.ko*" >/dev/null; then
        r="$r /lib/modules/$KVER/updates/dkms/ に atlantic.ko* がある"
    fi
    report "R1 DKMS の登録と配置済みモジュールが無い" "$r"
}

item_r2() {
    if [ -e "$HOOK_DST" ] || [ -L "$HOOK_DST" ]; then
        ng "R2 フックが無い" "$HOOK_DST がある"
    else
        ok "R2 フックが無い"
    fi
}

# ---------------------------------------------------------------- main

usage() {
    echo "使い方: $0 precheck | applied | removed" >&2
}

finish() {
    local ok_msg="$1"
    if [ -n "${VERIFY_IMG:-}" ]; then
        if [ "$NG_COUNT" -eq 0 ]; then
            echo "試験モード: 全項目 OK（再起動の判定には使えない）"
            return 2
        fi
        echo "NG: 再起動しないこと"
        return 1
    fi
    if [ "$NG_COUNT" -eq 0 ]; then
        echo "$ok_msg"
        return 0
    fi
    echo "NG: 再起動しないこと"
    return 1
}

main() {
    local mode="${1:-}"
    case "$mode" in
    precheck | applied | removed) ;;
    *) usage; return 1 ;;
    esac
    TMP="$(mktemp -d)" || { echo "一時ディレクトリを作れない" >&2; return 1; }
    trap 'rm -rf "$TMP"' EXIT
    TARGET_IMG="${VERIFY_IMG:-$IMG}"
    if [ -n "${VERIFY_IMG:-}" ]; then
        echo "注意: VERIFY_IMG=$VERIFY_IMG を調べている（試験用。再起動の判定には使えない）"
    fi
    case "$mode" in
    precheck)
        item_q1; item_q2; item_q3; item_q4
        item_recovery "Q5 復旧用カーネル"
        finish "OK: 前提を満たす"
        ;;
    applied)
        item_a1; item_a2; item_a3
        compare_with_ref "A4 参照用イメージとの比較" applied
        item_modules_dep "A5 initramfs の modules.dep と起動に必要なもの" applied
        item_recovery "A6 復旧用カーネル"
        finish "OK: 再起動してよい"
        ;;
    removed)
        item_r1; item_r2
        compare_with_ref "R3 参照用イメージとの比較" removed
        item_modules_dep "R4 initramfs の modules.dep と起動に必要なもの" removed
        finish "OK: 再起動してよい"
        ;;
    esac
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
    exit $?
fi
