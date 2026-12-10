#!/usr/bin/env bash
# bug-010 イテレーション2: initramfs-hook・verify_initramfs.sh の自動テスト（investigation.md §1.5「自動テスト」）。
# root 不要。システム（/etc, /boot, /lib/modules, /var/lib/dkms）を変更しない。
# 一時ファイルは mktemp -d（TMPDIR を設定すればその下）に作り、終了時に消す。
# 使い方: tools/dkms/atlantic-ptpfix/test_verify_initramfs.sh
# 注意: A6・Q3 は /boot/grub/grub.cfg が root でないと読めないため、root なし実行では NG になるのが期待どおり。
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
HOOK="$HERE/initramfs-hook"
VERIFY="$HERE/verify_initramfs.sh"
STATS="$REPO/docs/issues/bug-010-atlantic-phc-time-jump/analysis/phc2sys_stats.py"
BASELINE="$REPO/docs/issues/bug-010-atlantic-phc-time-jump/analysis/baseline_phc2sys.log.gz"
K1="7.0.0-44-generic"
K2="6.17.0-35-generic"
MODDEP="/lib/modules/$K1/modules.dep"

WORK="$(mktemp -d)" || exit 1
trap 'rm -rf "$WORK"' EXIT

PASS=0
FAIL=0
t() { # t <名前> <終了コード 0 なら合格>
    if [ "$2" -eq 0 ]; then
        echo "PASS: $1"; PASS=$((PASS + 1))
    else
        echo "FAIL: $1"; FAIL=$((FAIL + 1))
    fi
}
has() { grep -q -- "$2" <<<"$1"; } # has <出力> <部分文字列>

# ---- 1. 構文・実行権限
sh -n "$HOOK"; t "sh -n initramfs-hook" $?
bash -n "$VERIFY"; t "bash -n verify_initramfs.sh" $?
bash -n "$0"; t "bash -n このテスト" $?
[ -x "$HOOK" ] && [ -x "$VERIFY" ]; t "実行権限" $?
if command -v shellcheck >/dev/null 2>&1; then
    shellcheck "$HOOK" "$VERIFY"; t "shellcheck" $?
else
    echo "SKIP: shellcheck が入っていない"
fi

# ---- 2. mkinitramfs でのフックの試作
# build_img <版> <出力> [追加フックの本文]
build_img() {
    local v="$1" out="$2" extra="${3:-}" conf
    conf="$WORK/conf-$(basename "$out")"
    rm -rf "$conf"
    cp -a /etc/initramfs-tools "$conf" || return 1
    install -m 0755 "$HOOK" "$conf/hooks/atlantic-ptpfix" || return 1
    if [ -n "$extra" ]; then
        printf '#!/bin/sh\ncase "$1" in\nprereqs) echo; exit 0 ;;\nesac\n%s\n' "$extra" >"$conf/hooks/zz-extra"
        chmod 0755 "$conf/hooks/zz-extra"
    fi
    mkinitramfs -d "$conf" -o "$out" "$v" >/dev/null 2>"$out.err"
}
mkdir -p "$WORK/img"
build_img "$K1" "$WORK/img/hook-$K1.img"; t "mkinitramfs（フックあり）$K1 の終了コード 0" $?
build_img "$K2" "$WORK/img/hook-$K2.img"; t "mkinitramfs（フックあり）$K2 の終了コード 0" $?
lsinitramfs "$WORK/img/hook-$K1.img" >"$WORK/hook-$K1.lst"; t "lsinitramfs 試作 $K1 の終了コード 0" $?
lsinitramfs "$WORK/img/hook-$K2.img" >"$WORK/hook-$K2.lst"; t "lsinitramfs 試作 $K2 の終了コード 0" $?
lsinitramfs "/boot/initrd.img-$K1" >"$WORK/boot-$K1.lst"; t "lsinitramfs /boot $K1 の終了コード 0" $?
lsinitramfs "/boot/initrd.img-$K2" >"$WORK/boot-$K2.lst"; t "lsinitramfs /boot $K2 の終了コード 0" $?
grep '\.ko' "$WORK/boot-$K1.lst" | sort -u >"$WORK/a.ko"
grep '\.ko' "$WORK/hook-$K1.lst" | sort -u >"$WORK/b.ko"
gone="$(comm -23 "$WORK/a.ko" "$WORK/b.ko")"
added="$(comm -13 "$WORK/a.ko" "$WORK/b.ko")"
[ "$(printf '%s\n' "$gone" | grep -c '/aquantia/atlantic/atlantic\.ko')" = "1" ] && [ "$(printf '%s\n' "$gone" | grep -c .)" = "1" ]
t "$K1: .ko の行で消えたのが atlantic の 1 行だけ" $?
[ -z "$added" ]; t "$K1: .ko の行で増えた行が無い" $?
grep '\.ko' "$WORK/boot-$K2.lst" | sort -u >"$WORK/c.ko"
grep '\.ko' "$WORK/hook-$K2.lst" | sort -u >"$WORK/d.ko"
cmp -s "$WORK/c.ko" "$WORK/d.ko" && grep -q 'atlantic\.ko' "$WORK/d.ko"
t "$K2: .ko の行が同じ（atlantic を含む）" $?

# ---- 3. verify_initramfs.sh を今の開発機で root なし実行
# shellcheck source=/dev/null
before="$(stat -c '%Y' "$MODDEP") $(sha256sum "$MODDEP")"
out_a="$("$VERIFY" applied 2>&1)"; rc_a=$?
out_r="$("$VERIFY" removed 2>&1)"; rc_r=$?
after="$(stat -c '%Y' "$MODDEP") $(sha256sum "$MODDEP")"
echo "$out_a"; echo "applied rc=$rc_a"; echo "$out_r"; echo "removed rc=$rc_r"
[ "$rc_a" = 1 ]; t "applied: 終了コード 1" $?
has "$out_a" "^OK: A1" && has "$out_a" "^OK: A2" \
    && has "$out_a" "^NG: A3" && has "$out_a" "^NG: A4" && has "$out_a" "^NG: A5" && has "$out_a" "^NG: A6"
t "applied: A1・A2 が OK、A3・A4・A5・A6 が NG" $?
has "$out_a" "^NG: A6.*root で実行すること"; t "applied: A6 は grub.cfg を読めない理由（root なし）" $?
[ "$rc_r" = 1 ]; t "removed: 終了コード 1" $?
has "$out_r" "^NG: R1" && has "$out_r" "^OK: R2" && has "$out_r" "^OK: R3" && has "$out_r" "^OK: R4"
t "removed: R1 が NG、R2・R3・R4 が OK" $?
[ "$before" = "$after" ]; t "実行の前後で modules.dep の更新時刻と sha256sum が変わらない" $?

# ---- 4. 試験モード（VERIFY_IMG）
mkdir -p "$WORK/img"
build_img "$K1" "$WORK/img/t-hook.img"; t "試験用イメージ: フックのみ" $?
build_img "$K1" "$WORK/img/t-nvme.img" "find \"\${DESTDIR}\" -name 'nvme.ko*' -delete"; t "試験用イメージ: nvme.ko も消す" $?
build_img "$K1" "$WORK/img/t-auth.img" "find \"\${DESTDIR}\" -name 'nvme-auth.ko*' -delete"; t "試験用イメージ: nvme-auth.ko も消す" $?
out="$(VERIFY_IMG="$WORK/img/t-hook.img" "$VERIFY" applied 2>&1)"; rc=$?
echo "$out"
has "$out" "^注意: VERIFY_IMG=$WORK/img/t-hook.img を調べている"; t "試験モード: 注意の行が最初にある" $?
[[ "$(head -n 1 <<<"$out")" == 注意:* ]]; t "試験モード: 注意の行が先頭" $?
has "$out" "^OK: A4" && has "$out" "^OK: A5"; t "フックのみ: A4・A5 が OK" $?
! has "$out" "OK: 再起動してよい"; t "フックのみ: 'OK: 再起動してよい' が出ない" $?
[ "$rc" = 1 ]; t "フックのみ: 終了コード 1（A3・A6 が非 root で NG のため）" $?
out="$(VERIFY_IMG="$WORK/img/t-nvme.img" "$VERIFY" applied 2>&1)"; rc=$?
has "$out" "^NG: A4" && has "$out" "^NG: A5" && [ "$rc" = 1 ]; t "nvme.ko も消す: A4・A5 が NG、終了コード 1" $?
out="$(VERIFY_IMG="$WORK/img/t-auth.img" "$VERIFY" applied 2>&1)"; rc=$?
has "$out" "^NG: A4" && has "$out" "^NG: A5" && [ "$rc" = 1 ]; t "nvme-auth.ko も消す: A4・A5 が NG、終了コード 1" $?
has "$out" "^NG: A5.*nvme-auth"; t "nvme-auth: A5 の理由に nvme-auth がある" $?

# 全項目 OK のときの終了コード 2（非 root では A3・A6 が NG のため、イメージ以外の項目を OK に差し替えて確かめる）
out="$(
    # shellcheck source=/dev/null
    source "$VERIFY"
    item_a3() { ok "A3 フック（差し替え）"; }
    item_recovery() { ok "$1（差し替え）"; }
    VERIFY_IMG="$WORK/img/t-hook.img" main applied
    echo "rc=$?"
)"
echo "$out"
has "$out" "^試験モード: 全項目 OK" && has "$out" "^rc=2" && ! has "$out" "OK: 再起動してよい"
t "試験モード（イメージ以外を OK に差し替え）: 試験モードの行と終了コード 2" $?
out="$(
    # shellcheck source=/dev/null
    source "$VERIFY"
    item_a3() { ok "A3 フック（差し替え）"; }
    item_recovery() { ok "$1（差し替え）"; }
    VERIFY_IMG="$WORK/img/t-nvme.img" main applied
    echo "rc=$?"
)"
has "$out" "^NG: 再起動しないこと" && has "$out" "^rc=1"; t "試験モード（nvme 欠落）: 終了コード 1" $?

# ---- 5. 起動に必要なものの確認（関数）
# shellcheck source=/dev/null
source "$VERIFY"
TMP="$WORK/v"; mkdir -p "$TMP"
prep() { # prep <イメージ> <名前> <版>
    list_image "$1" "$WORK/$2.lst" && extract_image "$1" "$2" "$3" >/dev/null && chmod -R u+w "$TMP/$2.merged"
}
prep "/boot/initrd.img-$K1" cur1 "$K1"; t "現イメージ $K1 の展開" $?
prep "/boot/initrd.img-$K2" cur2 "$K2"; t "現イメージ $K2 の展開" $?
reason="$(check_boot_needs "$WORK/cur1.lst" "$TMP/cur1.merged" "$K1")"; t "現イメージ $K1 は OK" $?
[ -z "$reason" ] || echo "  理由: $reason"
reason="$(check_boot_needs "$WORK/cur2.lst" "$TMP/cur2.merged" "$K2")"; t "現イメージ $K2 は OK" $?
[ -z "$reason" ] || echo "  理由: $reason"

# variant <名前> <版> <変更を行う関数>: 起動時の姿を複製して変更し、NG になることを確かめる（理由の部分文字列は $4）
variant() {
    local name="$1" v="$2" fn="$3" want="${4:-}" cur reason rc
    cur=cur1; [ "$v" = "$K2" ] && cur=cur2
    rm -rf "$WORK/var"; cp -a "$TMP/$cur.merged" "$WORK/var" || { t "$name（複製）" 1; return; }
    chmod -R u+w "$WORK/var"
    "$fn" "$WORK/var"
    reason="$(check_boot_needs "$WORK/$cur.lst" "$WORK/var" "$v")"; rc=$?
    echo "  [$name] rc=$rc 理由: $reason"
    [ "$rc" -ne 0 ]; t "$name: NG" $?
    if [ -n "$want" ]; then has "$reason" "$want"; t "$name: 理由に '$want'" $?; fi
}
v_alias() { rm -f "$1/usr/lib/modules/$K1/modules.alias.bin"; }
v_depbin() { rm -f "$1/usr/lib/modules/$K1/modules.dep.bin"; }
v_auth() { rm -f "$1"/usr/lib/modules/"$K1"/kernel/drivers/nvme/common/nvme-auth.ko*; }
v_black() { echo "blacklist nvme" >"$1/etc/modprobe.d/zz-test.conf"; }
v_noOSS() { echo "blacklist nvme" >>"$1/usr/lib/linux-sound-base/noOSS.modprobe.conf"; }
v_abs() { ln -s /nonexistent/x.conf "$1/etc/modprobe.d/zz-abs.conf"; }
mkdir -p "$WORK/outside" "$WORK/outside-empty"
echo "blacklist nvme" >"$WORK/outside/zz.conf"
v_outfile() { ln -s "$WORK/outside/zz.conf" "$1/etc/modprobe.d/zz-out.conf"; }
v_dirlink() { rm -rf "$1/etc/modprobe.d"; ln -s "$WORK/outside" "$1/etc/modprobe.d"; }
v_dirlink_empty() { rm -rf "$1/etc/modprobe.d"; ln -s "$WORK/outside-empty" "$1/etc/modprobe.d"; }
v_nodir() { rm -rf "$1/etc/modprobe.d"; }
v_run() { mkdir -p "$1/run/modprobe.d"; }
variant "modules.alias.bin を消す" "$K1" v_alias
variant "modules.dep.bin を消す" "$K1" v_depbin
variant "nvme-auth.ko だけを消す（一覧・索引は元のまま）" "$K1" v_auth
variant "etc/modprobe.d に blacklist nvme を加える" "$K1" v_black
variant "noOSS.modprobe.conf に blacklist nvme を加える" "$K1" v_noOSS
variant "絶対パスの切れたリンク /nonexistent/x.conf" "$K1" v_abs "リンクを解決できない"
variant "外の実在ファイルを指すリンク" "$K1" v_outfile "リンクを解決できない"
variant "etc/modprobe.d を外の実在ディレクトリへのリンクにする" "$K1" v_dirlink "リンクを解決できない"
variant "etc/modprobe.d を外の空ディレクトリへのリンクにする" "$K1" v_dirlink_empty "リンクを解決できない"
variant "etc/modprobe.d を削除する" "$K1" v_nodir
variant "run/modprobe.d を作る" "$K1" v_run "想定外の設定場所"
# 6.17 側でも nvme-auth だけを消した姿で NG になること
v2_auth() { rm -f "$1"/usr/lib/modules/"$K2"/kernel/drivers/nvme/common/nvme-auth.ko*; }
variant "$K2: nvme-auth.ko だけを消す" "$K2" v2_auth

# ---- 6. A6 の依存確認が検査するイメージ自身の modules.dep に頼らないこと
build_img "$K2" "$WORK/img/t2-auth.img" "find \"\${DESTDIR}\" -name 'nvme-auth.ko*' -delete"; t "試験用イメージ: $K2 から nvme-auth.ko を消す" $?
prep "$WORK/img/t2-auth.img" t2auth "$K2"; t "試験用イメージ $K2（nvme-auth 無し）の展開" $?
reason="$(check_boot_needs "$WORK/t2auth.lst" "$TMP/t2auth.merged" "$K2")"; rc=$?
echo "  理由: $reason"
[ "$rc" -ne 0 ]; t "$K2（nvme-auth 無しのイメージ）: 起動に必要なものの確認が NG" $?

# ---- 7. 参照用イメージを作る前の modules.dep の確認
reason="$(make_ref_image "0.0.0-test")"; rc=$?
[ "$rc" -eq 1 ] && has "$reason" "modules.dep が無い" && [ ! -e "$TMP/mkinitramfs-0.0.0-test.err" ] && [ ! -e "$TMP/ref-0.0.0-test.img" ]
t "存在しない版: mkinitramfs を呼ばずに NG（理由: $reason）" $?

# ---- 8. grub.cfg の解析（合成した grub.cfg での補助テスト。root が要る実機の確認の代わりではない）
cat >"$WORK/grub.cfg" <<EOF
set default="\${next_entry}"
if [ "\${next_entry}" ] ; then
   set default="\${next_entry}"
else
   set default="0"
fi
menuentry 'Ubuntu' --class ubuntu \$menuentry_id_option 'gnulinux-simple-x' {
	linux	/boot/vmlinuz-$K1 root=UUID=x ro quiet splash
	initrd	/boot/initrd.img-$K1
}
submenu 'Advanced options for Ubuntu' \$menuentry_id_option 'gnulinux-advanced-x' {
	menuentry 'Ubuntu, with Linux $K2' --class ubuntu {
		linux	/boot/vmlinuz-$K2 root=UUID=x ro quiet splash
		initrd	/boot/initrd.img-$K2
	}
	menuentry 'Ubuntu, with Linux $K2 (recovery mode)' --class ubuntu {
		linux	/boot/vmlinuz-$K2 root=UUID=x ro recovery nomodeset
		initrd	/boot/initrd.img-$K2
	}
}
EOF
GRUB_CFG="$WORK/grub.cfg"
grub_has_recovery_entry "$K2"; t "合成 grub.cfg: 復旧用の項目を検出" $?
[ "$(grub_first_entry_kernel)" = "/boot/vmlinuz-$K1" ]; t "合成 grub.cfg: 最初の項目のカーネル" $?
sed -i "/^\t\tinitrd\t\/boot\/initrd.img-$K2\$/d" "$GRUB_CFG"
! grub_has_recovery_entry "$K2"; t "合成 grub.cfg: initrd の行が無ければ NG" $?
GRUB_CFG="/boot/grub/grub.cfg"

# ---- 9. phc2sys_stats.py
PYS=(python3 -I "$STATS")
gen() { python3 -I - "$@"; }
mkdir -p "$WORK/logs"
gen "$WORK/logs" <<'PY'
import sys
d = sys.argv[1]
def line(t, off, st, pid=100, freq=1000):
    return f"2026-12-08T10:00:00+09:00 aurora2 phc2sys[{pid}]: [{t:.3f}] enp7s0 sys offset {off} s{st} freq {freq} delay 15000"
start = "2026-12-08T09:59:00+09:00 aurora2 systemd[1]: Started phc2sys-gm.service - PHC2SYS."
# 標本 3 行の間に約 6 時間の空白
open(f"{d}/gap.log", "w").write("\n".join([start, line(100, 50, 2), line(101, 50, 2), line(21701, 50, 2)]) + "\n")
# 6 時間・21601 標本で s2 が 1 標本だけ
rows = [start] + [line(t, 50, 2 if t == 1000 else 0) for t in range(0, 21601)]
open(f"{d}/s2one.log", "w").write("\n".join(rows) + "\n")
# 空のログ
open(f"{d}/empty.log", "w").write("")
# ジャンプの行が 1 行だけ
open(f"{d}/jumponly.log", "w").write("2026-12-08T10:00:00+09:00 aurora2 phc2sys[100]: [118.024] clockcheck: clock jumped forward or running faster than expected!\n")
# |offset| = 4294967319 を含む 2 標本
open(f"{d}/big.log", "w").write("\n".join([start, line(10, 50, 2), line(11, 4294967319, 0)]) + "\n")
PY
out="$("${PYS[@]}" "$BASELINE" --min-span 0 2>&1)"; rc=$?
echo "$out"
has "$out" "ジャンプ回数 (forward): 39" && has "$out" "|offset| >= 1 s の標本数: 78" && has "$out" "C1 違反を観測: あり" \
    && has "$out" "^連続性: OK" && has "$out" "定常標本の充足: NG（.*= 0.797" && has "$out" "判定可能性: 不可" && [ "$rc" = 2 ]
t "ベースライン（--min-span 0）" $?
out="$("${PYS[@]}" "$WORK/logs/gap.log" 2>&1)"; rc=$?
echo "$out"
has "$out" "(c) 標本間隔の最大 <= 5.0 秒: NG（21600" && has "$out" "(d) 標本数 / 期間 >= 0.95: NG（0.000" && has "$out" "^連続性: NG" && has "$out" "判定可能性: 不可" && [ "$rc" = 2 ]
t "6 時間の空白: 連続性 NG（(c) 21600 秒、(d) 0.000）、不可、終了コード 2" $?
out="$("${PYS[@]}" "$WORK/logs/s2one.log" 2>&1)"; rc=$?
echo "$out"
has "$out" "^連続性: OK" && has "$out" "定常標本の充足: NG（.*= 0.000" && has "$out" "判定可能性: 不可" && [ "$rc" = 2 ]
t "s2 が 1 標本だけ: 連続性 OK、定常標本の充足 NG（0.000）、不可、終了コード 2" $?
out="$("${PYS[@]}" "$WORK/logs/empty.log" 2>&1)"; rc=$?
echo "$out"
has "$out" "phc2sys の標本が無い" && has "$out" "判定可能性: 不可" && [ "$rc" = 2 ]
t "空のログ: 標本が無い、不可、終了コード 2（例外で止まらない）" $?
out="$("${PYS[@]}" "$WORK/logs/jumponly.log" 2>&1)"; rc=$?
echo "$out"
has "$out" "ジャンプ回数 (forward): 1" && has "$out" "C1 違反を観測: あり" && has "$out" "phc2sys の標本が無い" && [ "$rc" = 2 ]
t "ジャンプ 1 行: 回数 1、C1 違反あり、標本が無い、終了コード 2" $?
out="$("${PYS[@]}" "$WORK/logs/big.log" 2>&1)"; rc=$?
echo "$out"
has "$out" "|offset| >= 1 s の標本数: 1" && has "$out" "C1 違反を観測: あり"
t "|offset| = 4294967319 の標本: 1 件、C1 違反あり" $?

echo
echo "合計: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
