"""bug-010 調査用: atlantic ドライバの周波数調整計算を C の整数演算どおりに再現するモデル。

対象ソース: Ubuntu-hwe-7.0-7.0.0-44.44_24.04.1
  drivers/net/ethernet/aquantia/atlantic/hw_atl/hw_atl_b0.c
    hw_atl_b0_adj_params_get() / hw_atl_b0_mac_adj_param_calc()

C の意味論の再現:
  - div64_s64 / div64_u64 は 0 方向への切り捨て除算
  - s64 の乗算は 2 の補数で桁あふれする（カーネルは -fno-strict-overflow でビルドされる）
  - u32 への代入は下位 32 ビットへの切り詰め

使い方:
  python3 -I adj_model.py ppb [ppb ...]   指定 ppb での各値を表示
  python3 -I adj_model.py --scan LO HI    ppb 範囲 [LO, HI] を走査して統計を表示
"""

import sys

NSEC_PER_SEC = 10**9
AQ_FRAC_PER_NS = 1 << 32
AQ_HW_MAC_COUNTER_HZ = 312_500_000
AQ_HW_PHY_COUNTER_HZ = 160_000_000
_M64 = 1 << 64


def s64(x: int) -> int:
    x %= _M64
    return x - _M64 if x >= 1 << 63 else x


def u32(x: int) -> int:
    return x % (1 << 32)


def tdiv(a: int, b: int) -> int:
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def adj_params_get(freq: int, adj: int) -> tuple[int, int]:
    """hw_atl_b0_adj_params_get(): 1 クロックあたりの加算量 (ns, fns)。fns の単位は 2^-32 ns。"""
    base_ns = tdiv(s64((adj + NSEC_PER_SEC) * NSEC_PER_SEC), freq)
    nsi = base_ns // NSEC_PER_SEC
    nsi_frac = 0
    if base_ns != nsi * NSEC_PER_SEC:
        divisor = tdiv(NSEC_PER_SEC * NSEC_PER_SEC, base_ns - nsi * NSEC_PER_SEC)
        nsi_frac = tdiv(AQ_FRAC_PER_NS * NSEC_PER_SEC, divisor)
    return u32(nsi), u32(nsi_frac)


def mac_adj(ppb: int, clamp: bool = False, exact: bool = False) -> dict:
    """hw_atl_b0_adj_clock_freq() が FW に渡す値を計算する。

    clamp=True: 修正案（adj_fns_val が負なら 0 に切り詰める）を適用する。
    exact=True: diff_in_mcp_overflow を桁あふれなしで計算する（比較用の理想値）。
    """
    ns_mac, fns_mac = adj_params_get(AQ_HW_MAC_COUNTER_HZ, ppb)
    ns_phy, fns_phy = adj_params_get(AQ_HW_PHY_COUNTER_HZ, ppb)
    fns_in_sec_phy = s64(AQ_HW_PHY_COUNTER_HZ * (fns_phy + AQ_FRAC_PER_NS * ns_phy))
    fns_in_sec_mac = s64(AQ_HW_MAC_COUNTER_HZ * (fns_mac + AQ_FRAC_PER_NS * ns_mac))
    fault_phy = s64(AQ_FRAC_PER_NS * NSEC_PER_SEC - fns_in_sec_phy)
    fault_mac = s64(AQ_FRAC_PER_NS * NSEC_PER_SEC - fns_in_sec_mac)
    raw = (fault_mac - fault_phy) * 4 * AQ_FRAC_PER_NS
    overflow = raw != s64(raw)
    diff = tdiv(raw if exact else s64(raw), AQ_HW_MAC_COUNTER_HZ)
    adj_fns_val = (fns_mac + AQ_FRAC_PER_NS * ns_mac) + diff
    if clamp and adj_fns_val < 0:
        adj_fns_val = 0
    mac_ns_adj = tdiv(adj_fns_val, AQ_FRAC_PER_NS)
    mac_fns_adj = adj_fns_val - mac_ns_adj * AQ_FRAC_PER_NS
    return {
        "ppb": ppb,
        "ns_mac": ns_mac, "fns_mac": fns_mac, "ns_phy": ns_phy, "fns_phy": fns_phy,
        "diff_ns": diff / AQ_FRAC_PER_NS,
        "adj_ns": adj_fns_val / AQ_FRAC_PER_NS,
        "mac_ns_adj_signed": mac_ns_adj,
        "mac_ns_adj_u32": u32(mac_ns_adj),
        "mac_fns_adj_u32": u32(mac_fns_adj),
        "s64_overflow": overflow,
    }


def scan(lo: int, hi: int) -> None:
    n = hi - lo + 1
    neg_ns = neg_adj = ovf = 0
    neg_vals = []
    clamp_err_max = 0.0
    for p in range(lo, hi + 1):
        r = mac_adj(p)
        if r["mac_ns_adj_signed"] < 0:
            neg_ns += 1
        if r["adj_ns"] < 0:
            neg_adj += 1
            neg_vals.append(r["adj_ns"])
        if r["s64_overflow"]:
            ovf += 1
        c = mac_adj(p, clamp=True)
        assert c["mac_ns_adj_signed"] >= 0 and c["adj_ns"] >= 0
        clamp_err_max = max(clamp_err_max, c["adj_ns"] - r["adj_ns"])
    print(f"ppb {lo}..{hi} (n={n})")
    print(f"  mac_ns_adj < 0 (PHC が約 2^32 ns 飛ぶ値): {neg_ns} ({neg_ns / n:.1%})")
    print(f"  adj_fns_val < 0 (切り詰め対象): {neg_adj} ({neg_adj / n:.1%})")
    print(f"  s64 桁あふれ: {ovf} ({ovf / n:.1%})")
    if neg_vals:
        print(f"  切り詰め対象の adj 値 [ns]: {min(neg_vals):.3f} .. {max(neg_vals):.3f}")
    print(f"  切り詰めによる変化量の最大 [ns / MCP 一周]: {clamp_err_max:.3f}")
    print("  修正後: 全 ppb で mac_ns_adj >= 0 を確認")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--scan":
        scan(int(sys.argv[2]), int(sys.argv[3]))
    else:
        for a in sys.argv[1:]:
            print(mac_adj(int(a)))
