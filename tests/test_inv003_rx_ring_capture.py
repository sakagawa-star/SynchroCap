"""Tests for tools/inv003_rx_ring_capture.py (camera-free pure functions).

criteria.md 5.4: docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/criteria.md
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from inv003_rx_ring_capture import (  # noqa: E402
    build_parser,
    expected_frames,
    check_required,
    diff_counters,
    packet_size_reason,
    parse_ethtool_coalesce,
    parse_ethtool_features,
    parse_ethtool_ring,
    parse_ethtool_stats,
    parse_snmp_udp,
    parse_softnet_dropped,
)

# 2026-12-16 の実際の出力（enp7s0）からの抜粋
ETHTOOL_G = """Ring parameters for enp7s0:
Pre-set maximums:
RX:\t\t\t8184
RX Mini:\t\tn/a
RX Jumbo:\t\tn/a
TX:\t\t\t8184
TX push buff len:\tn/a
Current hardware settings:
RX:\t\t\t4096
RX Mini:\t\tn/a
RX Jumbo:\t\tn/a
TX:\t\t\t4096
RX Buf Len:\t\tn/a
CQE Size:\t\tn/a
TX Push:\t\toff
RX Push:\t\toff
TX push buff len:\tn/a
TCP data split:\t\tn/a
"""

ETHTOOL_C = """Coalesce parameters for enp7s0:
Adaptive RX: n/a  TX: n/a
stats-block-usecs:\tn/a
sample-interval:\tn/a
pkt-rate-low:\t\tn/a
pkt-rate-high:\t\tn/a

rx-usecs:\t112
rx-frames:\t0
rx-usecs-irq:\tn/a
rx-frames-irq:\tn/a

tx-usecs:\t510
tx-frames:\t0
tx-usecs-irq:\tn/a
tx-frames-irq:\tn/a

rx-usecs-low:\tn/a
rx-frame-low:\tn/a
"""

ETHTOOL_K = """Features for enp7s0:
rx-checksumming: on
tx-checksumming: on
\ttx-checksum-ipv4: off [fixed]
\ttx-checksum-ip-generic: on
scatter-gather: on
tcp-segmentation-offload: on
generic-segmentation-offload: on
generic-receive-offload: on
large-receive-offload: on
rx-vlan-offload: on
highdma: off [fixed]
rx-gro-hw: off [fixed]
rx-gro-list: off
macsec-hw-offload: on [fixed]
"""

ETHTOOL_S = """NIC statistics:
     InPackets: 151392858
     InUCast: 148574433
     InDroppedDma: 0
     Queue[0] InPackets: 279474
     Queue[0] AllocFails: 0
     Queue[0] SkbAllocFails: 0
     Queue[4] InPackets: 147594110
     Queue[4] InJumboPackets: 584024378
     Queue[4] AllocFails: 0
     PTP Queue[16] InPackets: 2207007
     PTP Queue[16] SkbAllocFails: 0
     MACSec InUntaggedMissPackets: 34619
"""

SOFTNET_REAL = """00019b63 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000
0001e629 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000001 00000000 00000000
08ce0839 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000002 00000000 00000000
"""

SNMP_REAL = """Ip: Forwarding DefaultTTL InReceives
Ip: 2 64 1000
Udp: InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors SndbufErrors InCsumErrors IgnoredMulti MemErrors
Udp: 153367455 55 116 8109242 116 12701 0 813699 0
UdpLite: InDatagrams NoPorts InErrors OutDatagrams RcvbufErrors SndbufErrors InCsumErrors IgnoredMulti MemErrors
UdpLite: 0 0 0 0 0 0 0 0 0
"""


class TestParseEthtoolRing:
    def test_real_output_current_settings(self):
        ring = parse_ethtool_ring(ETHTOOL_G)
        assert ring["RX"] == 4096
        assert ring["TX"] == 4096

    def test_pre_set_maximums_are_not_used(self):
        ring = parse_ethtool_ring(ETHTOOL_G)
        assert ring["RX"] != 8184

    def test_missing_current_section_raises(self):
        with pytest.raises(ValueError):
            parse_ethtool_ring("Ring parameters for enp7s0:\nPre-set maximums:\nRX: 8184\nTX: 8184\n")


class TestParseEthtoolStats:
    def test_simple_items(self):
        stats = parse_ethtool_stats(ETHTOOL_S)
        assert stats["InPackets"] == 151392858
        assert stats["InDroppedDma"] == 0

    def test_names_with_space_and_brackets(self):
        stats = parse_ethtool_stats(ETHTOOL_S)
        assert stats["Queue[4] InPackets"] == 147594110
        assert stats["Queue[4] InJumboPackets"] == 584024378
        assert stats["PTP Queue[16] SkbAllocFails"] == 0
        assert stats["MACSec InUntaggedMissPackets"] == 34619

    def test_header_line_is_skipped(self):
        assert "NIC statistics" not in parse_ethtool_stats(ETHTOOL_S)


class TestParseSoftnetDropped:
    def test_real_output_all_zero(self):
        assert parse_softnet_dropped(SOFTNET_REAL) == 0

    def test_multiple_rows_hex_second_column(self):
        text = (
            "00019b63 00000001 00000000\n"
            "0001e629 0000000a 00000000\n"
            "08ce0839 00000000 00000000\n"
            "0002cbda 00000100 00000000\n"
        )
        assert parse_softnet_dropped(text) == 1 + 10 + 0 + 256


class TestParseSnmpUdp:
    def test_header_and_value_rows_are_paired(self):
        udp = parse_snmp_udp(SNMP_REAL)
        assert udp["InDatagrams"] == 153367455
        assert udp["InErrors"] == 116
        assert udp["RcvbufErrors"] == 116
        assert udp["SndbufErrors"] == 12701
        assert udp["MemErrors"] == 0
        assert len(udp) == 9

    def test_udplite_and_ip_are_not_mixed_in(self):
        udp = parse_snmp_udp(SNMP_REAL)
        assert "Forwarding" not in udp
        assert udp["NoPorts"] == 55


class TestDiffCounters:
    def test_basic_diff(self):
        diff, missing = diff_counters({"a": 1, "b": 5}, {"a": 4, "b": 5})
        assert diff == {"a": 3, "b": 0}
        assert missing == []

    def test_items_in_only_one_side_are_listed_not_diffed(self):
        diff, missing = diff_counters({"a": 1, "only_before": 2}, {"a": 2, "only_after": 3})
        assert diff == {"a": 1}
        assert sorted(missing) == ["only_after", "only_before"]

    def test_negative_diff_is_kept(self):
        diff, missing = diff_counters({"a": 10}, {"a": 3})
        assert diff == {"a": -7}
        assert missing == []


class TestParseEthtoolFeatures:
    def test_gro_lro(self):
        f = parse_ethtool_features(ETHTOOL_K)
        assert f["generic-receive-offload"] == "on"
        assert f["large-receive-offload"] == "on"

    def test_fixed_lines(self):
        f = parse_ethtool_features(ETHTOOL_K)
        assert f["highdma"] == "off"
        assert f["tx-checksum-ipv4"] == "off"
        assert f["macsec-hw-offload"] == "on"
        assert f["rx-gro-list"] == "off"

    def test_header_is_skipped(self):
        assert "Features for enp7s0" not in parse_ethtool_features(ETHTOOL_K)


class TestParseEthtoolCoalesce:
    def test_real_output_rx_usecs(self):
        assert parse_ethtool_coalesce(ETHTOOL_C) == 112

    def test_other_rx_usecs_lines_not_confused(self):
        # rx-usecs-irq / rx-usecs-low は n/a。rx-usecs だけを拾う
        assert parse_ethtool_coalesce("rx-usecs-irq:\tn/a\nrx-usecs:\t50\nrx-usecs-low:\tn/a\n") == 50

    def test_rx_usecs_na_raises(self):
        with pytest.raises(ValueError):
            parse_ethtool_coalesce("rx-usecs:\tn/a\n")


class TestCheckRequired:
    REQUIRED = ["InDroppedDma", "Queue[0] AllocFails"]

    def test_all_present_ok(self):
        diff = {"InDroppedDma": 0, "Queue[0] AllocFails": 0}
        assert check_required(diff, [], self.REQUIRED) == []

    def test_zero_is_not_a_problem(self):
        assert check_required({"InDroppedDma": 0, "Queue[0] AllocFails": 0}, [], self.REQUIRED) == []

    def test_positive_is_not_a_problem(self):
        diff = {"InDroppedDma": 5, "Queue[0] AllocFails": 1}
        assert check_required(diff, [], self.REQUIRED) == []

    def test_missing_item(self):
        diff = {"InDroppedDma": 0}
        assert check_required(diff, ["Queue[0] AllocFails"], self.REQUIRED) == ["Queue[0] AllocFails"]

    def test_required_absent_from_diff_is_missing(self):
        assert check_required({}, [], ["InDroppedDma"]) == ["InDroppedDma"]

    def test_negative_diff(self):
        diff = {"InDroppedDma": -1, "Queue[0] AllocFails": 0}
        assert check_required(diff, [], self.REQUIRED) == ["InDroppedDma"]

    def test_non_required_problem_is_ignored(self):
        diff = {"InDroppedDma": 0, "Queue[0] AllocFails": 0, "Other": -3}
        assert check_required(diff, ["Extra"], self.REQUIRED) == []


class TestPacketSizeReason:
    def test_9000_ok(self):
        assert packet_size_reason("S1", "取り込み直後", 9000) is None

    def test_9012_is_reason(self):
        r = packet_size_reason("S1", "取り込み直後", 9012)
        assert r is not None and r.startswith("(g) S1") and "9012" in r

    def test_none_is_reason_with_error(self):
        r = packet_size_reason("S1", "区間の終わり", None, "RuntimeError: boom")
        assert r is not None and r.startswith("(g)") and "boom" in r


class TestFpsArgument:
    def test_default_is_50(self):
        assert build_parser().parse_args(["--expect-rx", "4096"]).fps == 50

    def test_fps_30(self):
        assert build_parser().parse_args(["--expect-rx", "4096", "--fps", "30"]).fps == 30

    def test_fps_40_is_error(self):
        with pytest.raises(SystemExit):
            build_parser().parse_args(["--expect-rx", "4096", "--fps", "40"])


class TestExpectedFrames:
    def test_fps_30_3600s(self):
        assert expected_frames(30, 3600) == 108000

    def test_fps_50_3600s(self):
        assert expected_frames(50, 3600) == 180000
