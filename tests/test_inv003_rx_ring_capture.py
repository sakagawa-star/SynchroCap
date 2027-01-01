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


# ---------------------------------------------------------------------------
# --sync（rx-ring-sync/criteria.md 5 章）
# ---------------------------------------------------------------------------

import contextlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import signal  # noqa: E402
import types  # noqa: E402

import inv003_rx_ring_capture as cap  # noqa: E402

T0 = 1_800_000_000_000_000_000
P = 33_333_000
SERIALS = sorted(cap.EXPECTED_SERIALS)


def _frames(ks, phase=0, number_of=lambda k: k):
    return [(number_of(k), T0 + k * P + phase) for k in ks]


def _eight(ks=range(0, 9100), **per_camera):
    frames = {s: _frames(ks) for s in SERIALS}
    frames.update({k.lstrip("s"): v for k, v in per_camera.items()})
    return frames


def _analyze(frames, nic=2_000, delivered=(9000,) * 8):
    return cap.analyze_sync(frames, T0, nic, list(delivered))


def _codes(summary):
    return sorted({r[:3] for r in summary["invalid"]})


@pytest.mark.parametrize(
    "offset, k, phase",
    [
        (0, 0, 0),
        (5 * P + 10, 5, 10),
        (5 * P - 10, 5, -10),
        (5 * P + P // 2 - 1, 5, P // 2 - 1),
        (5 * P + P // 2, 6, -(P // 2)),
        (-P, -1, 0),
    ],
)
def test_slot_k_and_phase(offset, k, phase):
    assert cap.slot_k(T0 + offset, T0) == k
    assert cap.slot_phase_ns(T0 + offset, T0) == phase


def test_phase_spread_widens_then_returns():
    frames = _eight()
    frames[SERIALS[0]] = [
        (k, T0 + k * P + (3_000_000 if 100 <= k < 110 else 0)) for k in range(9100)
    ]
    summary = _analyze(frames)
    assert summary["phase_spread_max_ns"] == 3_000_000
    assert _codes(summary) == ["(i)"]


def test_phase_spread_limit_is_exclusive():
    frames = _eight()
    frames[SERIALS[0]] = _frames(range(9100), phase=1_000_000)
    assert _analyze(frames)["invalid"] == []


def test_phase_spread_ignores_k_missing_on_any_camera():
    frames = _eight()
    frames[SERIALS[0]] = _frames(k for k in range(9100) if k != 500)
    frames[SERIALS[1]] = [
        (k, T0 + k * P + (5_000_000 if k == 500 else 0)) for k in range(9100)
    ]
    summary = _analyze(frames)
    assert summary["phase_spread_max_ns"] == 0
    assert summary["sync_slots"] == 8999


@pytest.mark.parametrize("missing, confirmed", [(89, True), (90, False)])
def test_sync_confirmation_boundary(missing, confirmed):
    frames = _eight()
    frames[SERIALS[0]] = _frames(
        k for k in range(9100) if not (1000 <= k < 1000 + missing)
    )
    summary = _analyze(frames)
    assert summary["sync_slots"] == 9000 - missing
    assert summary["sync_confirmed"] is confirmed
    assert summary["F"] == missing
    assert (summary["D"] is not None) is confirmed
    assert summary["invalid"] == []


def test_one_received_29_missing_is_unconfirmed():
    frames = _eight()
    frames[SERIALS[0]] = _frames(range(60, 9060, 30))
    summary = _analyze(frames)
    assert summary["sync_confirmed"] is False
    assert summary["D"] is None
    assert summary["F"] == 8700
    assert summary["invalid"] == []


def test_no_common_k():
    frames = _eight()
    frames[SERIALS[0]] = _frames(range(60, 9060, 2))
    frames[SERIALS[1]] = _frames(range(61, 9060, 2))
    summary = _analyze(frames)
    assert summary["sync_slots"] == 0
    assert summary["phase_spread_max_ns"] is None
    assert summary["sync_confirmed"] is False
    assert summary["D"] is None
    assert summary["F"] == 9000
    assert "(i)" not in _codes(summary)


@pytest.mark.parametrize(
    "missing, total",
    [
        ([], 0),
        ([4000, 4001], 2),
        ([60, 9059], 2),
        ([59, 9060], 0),
        (range(0, 60), 0),
        (range(9060, 9100), 0),
    ],
)
def test_received_missing(missing, total):
    frames = _eight()
    gone = set(missing)
    frames[SERIALS[0]] = _frames(k for k in range(9100) if k not in gone)
    summary = _analyze(frames)
    assert summary["F"] == total
    assert summary["invalid"] == []


def test_c_normal():
    assert cap.analyze_camera(_frames(range(9100)), T0)["c_reasons"] == []


def test_c_every_other_trigger():
    frames = _frames(range(0, 9100, 2), number_of=lambda k: k // 2)
    rec = cap.analyze_camera(frames, T0)
    assert rec["c_reasons"]
    # 範囲の端の k = 9059 は後ろのフレームが無く「飛ばした数」に入らないので、欠けに 1 数える
    assert rec["skipped"] == 4499
    assert rec["missing"] == 1


@pytest.mark.parametrize("skips, invalid", [(9, False), (10, True)])
def test_c_number_spread_boundary(skips, invalid):
    ks = [k for k in range(9100) if not 100 <= k < 100 + skips]
    frames = [(n, T0 + k * P) for n, k in enumerate(ks)]
    rec = cap.analyze_camera(frames, T0)
    assert bool(rec["c_reasons"]) is invalid
    assert rec["skipped"] == skips
    assert rec["missing"] == 0


@pytest.mark.parametrize(
    "ks, invalid",
    [
        (range(0, 5000), True),  # 途中で停止
        (range(89, 9100), False),
        (range(90, 9100), True),
        (range(0, 9031), False),
        (range(0, 9030), True),
    ],
)
def test_c_edges(ks, invalid):
    assert bool(cap.analyze_camera(_frames(ks), T0)["c_reasons"]) is invalid


def test_c_receive_loss_only_is_valid():
    rec = cap.analyze_camera(_frames(range(0, 9100, 3)), T0)
    assert rec["c_reasons"] == []
    assert rec["missing"] == 6000
    assert rec["skipped"] == 0


def test_c_zero_frames_gives_null():
    frames = _eight()
    frames[SERIALS[0]] = []
    summary = _analyze(frames)
    assert summary["F"] is None
    assert summary["D"] is None
    assert summary["frames_missing_total"] is None
    assert summary["phase_spread_max_ns"] is None
    assert summary["cameras"][SERIALS[0]]["phase_min_ns"] is None
    assert _codes(summary) == ["(c)"]


def test_f_and_d_values():
    summary = _analyze(_eight(), nic=144_000)
    assert summary["F"] == 0
    assert summary["D"] == 2.0


@pytest.mark.parametrize(
    "nic, delivered",
    [
        (None, (9000,) * 8),
        (-1, (9000,) * 8),
        (10, (9000,) * 7 + (None,)),
        (10, (9000,) * 7 + (-1,)),
        (10, (0,) * 8),
    ],
)
def test_d_missing_values_are_null(nic, delivered):
    summary = _analyze(_eight(), nic=nic, delivered=delivered)
    assert summary["D"] is None
    assert summary["F"] == 0


def _stats(**override):
    stats = {name: 0 for name in cap.STREAM_STATS}
    stats.update(override)
    return stats


def test_drop_reasons():
    ok = _stats(device_transmission_error=5, device_delivered=9000)
    assert cap.drop_reasons("x", 0, ok) == []
    assert cap.drop_reasons("x", 1, ok)[0].startswith("(j)")
    for name in cap.DROP_STATS:
        assert cap.drop_reasons("x", 0, _stats(**{name: 1}))[0].startswith("(j)")
    assert cap.drop_reasons("x", 0, None)[0].startswith("(h)")


def _pcie_root(tmp_path, speed="5.0 GT/s PCIe", width="2", fatal="0"):
    for dev in cap.PCIE_DEVICES:
        d = tmp_path / dev
        d.mkdir(parents=True, exist_ok=True)
        (d / "current_link_speed").write_text(speed + "\n")
        (d / "current_link_width").write_text(width + "\n")
        (d / "aer_dev_fatal").write_text(f"Undefined 0\nTOTAL_ERR_FATAL {fatal}\n")
        (d / "aer_dev_nonfatal").write_text("TOTAL_ERR_NONFATAL 0\n")
    return cap.read_pcie(str(tmp_path))


def test_pcie_checks(tmp_path):
    good = _pcie_root(tmp_path)
    assert cap.check_pcie_link(good) == []
    assert cap.check_aer(good, good) == []
    assert len(cap.check_pcie_link(_pcie_root(tmp_path, speed="8.0 GT/s PCIe"))) == 2
    assert len(cap.check_pcie_link(_pcie_root(tmp_path, width="1"))) == 2
    assert cap.check_aer(good, _pcie_root(tmp_path, fatal="1"))[0].startswith("(AER)")
    assert cap.check_aer(good, _pcie_root(tmp_path, fatal="x"))[0].startswith("(h)")
    missing = cap.read_pcie(str(tmp_path / "none"))
    assert len(cap.check_pcie_link(missing)) == 4
    assert all(r.startswith("(h)") for r in cap.check_aer(missing, None))


@pytest.mark.parametrize(
    "argv, ok",
    [
        (["--sync", "--fps", "50", "--duration", "300"], True),
        (["--sync", "--duration", "300"], True),
        (["--sync", "--fps", "30", "--duration", "300"], False),
        (["--sync", "--fps", "50"], False),
        (["--sync", "--duration", "60"], False),
        (["--fps", "30", "--duration", "60"], True),
    ],
)
def test_sync_args(argv, ok):
    parser = build_parser()
    args = parser.parse_args(["--expect-rx", "4096"] + argv)
    if ok:
        cap.check_sync_args(parser, args)
    else:
        with pytest.raises(SystemExit):
            cap.check_sync_args(parser, args)


# --- run() を偽の imagingcontrol4 で通す（カメラ・実機には触れない） ---


class _Clock:
    def __init__(self):
        self.now = 1000.0
        self.on_sleep = None

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        if self.on_sleep:
            self.on_sleep(self.now)


class _Map:
    def __init__(self, values, log):
        self.values, self.log = values, log

    def set_value(self, name, value):
        self.log.append((name, value))
        self.values[name] = value

    def _get(self, name):
        return self.values[name]

    get_value_str = get_value_int = get_value_float = get_value_bool = _get


def _fake_ic4(state):
    class Grabber:
        def __init__(self):
            self.is_streaming = self.is_acquisition_active = False
            self.is_device_open = False
            self.log = []
            self.stream_statistics = types.SimpleNamespace(**_stats())

        def device_open(self, device):
            self.serial = device.serial
            self.is_device_open = True
            self.device_property_map = _Map(
                {
                    "PtpStatus": "Slave",
                    "GevSCPSPacketSize": 9000,
                    "DeviceLinkThroughputLimitMode": "Off",
                    "TriggerMode": "On",
                    "TriggerSelector": "FrameStart",
                    "TriggerSource": "Software",
                    "PixelFormat": "BayerRG8",
                    "Width": 640,
                    "Height": 480,
                    "ExposureAuto": "Continuous",
                    "ExposureTime": 5000.0,
                    "AcquisitionFrameRate": 30.0,
                    "TimestampLatchValue": T0 - cap.SYNC_LEAD_NS,
                },
                self.log,
            )
            counters = {name: 0 for name in cap.IC4_COUNTERS}
            counters["DropIncompleteFrames"] = state["drop_incomplete"]
            self.driver_property_map = _Map(counters, [])
            state["grabbers"].append(self)

        def device_close(self):
            self.is_device_open = False

        def stream_setup(self, sink, setup_option):
            self.sink, self.is_streaming = sink, True

        def acquisition_start(self):
            self.is_acquisition_active = True

        def acquisition_stop(self):
            self.is_acquisition_active = False
            queue = [
                types.SimpleNamespace(
                    meta_data=types.SimpleNamespace(
                        device_frame_number=k, device_timestamp_ns=T0 + k * P
                    ),
                    release=lambda: None,
                )
                for k in range(9100)
            ]
            self.sink.listener.frames_queued(
                types.SimpleNamespace(
                    try_pop_output_buffer=lambda: queue.pop(0) if queue else None
                )
            )

        def stream_stop(self):
            self.is_streaming = False

    class QueueSink:
        def __init__(self, listener, accepted_pixel_formats):
            self.listener = listener

        def alloc_and_queue_buffers(self, count):
            pass

    return types.SimpleNamespace(
        Grabber=Grabber,
        QueueSink=QueueSink,
        QueueSinkListener=object,
        PixelFormat=types.SimpleNamespace(BayerGR8=1),
        StreamSetupOption=types.SimpleNamespace(DEFER_ACQUISITION_START=1),
        Library=types.SimpleNamespace(init_context=contextlib.nullcontext),
        DeviceEnum=types.SimpleNamespace(
            devices=lambda: [types.SimpleNamespace(serial=s) for s in SERIALS]
        ),
    )


@pytest.fixture
def fake_env(monkeypatch, tmp_path):
    state = {"grabbers": [], "drop_incomplete": True, "dropped": 0}
    clock = _Clock()

    def run_cmd(cmd):
        if cmd[1] == "-g":
            return ETHTOOL_G
        state["dropped"] += 72_000
        return f"NIC statistics:\n     InDroppedDma: {state['dropped']}\n"

    def counters():
        return {
            "ethtool.InDroppedDma": int(clock.now),
            "softnet.dropped": 0,
            "udp.RcvbufErrors": 0,
            "udp.InErrors": 0,
            "carrier_changes": 2,
        }

    # 区間の終わりに IC4 の受け取った枚数を 9000 にする
    def on_sleep(now):
        if now > 1200:
            for g in state["grabbers"]:
                g.driver_property_map.values["StreamDeliveredFrameCount"] = 9000

    clock.on_sleep = on_sleep
    monkeypatch.setitem(sys.modules, "imagingcontrol4", _fake_ic4(state))
    monkeypatch.setattr(cap, "time", clock)
    monkeypatch.setattr(cap, "_run", run_cmd)
    monkeypatch.setattr(
        cap,
        "read_nic_conf",
        lambda: {
            "mtu": 9126,
            "smp_affinity_list": {"1": "0-7"},
            "gro": "on",
            "lro": "on",
            "rx_usecs": 112,
        },
    )
    monkeypatch.setattr(cap, "collect_counters", counters)
    pcie = _pcie_root(tmp_path / "pcie")
    monkeypatch.setattr(cap, "read_pcie", lambda: pcie)
    state["clock"] = clock
    return state


def _run_sync(tmp_path):
    code = cap.main(
        ["--sync", "--fps", "50", "--expect-rx", "4096", "--duration", "300",
         "--out", str(tmp_path / "out"), "--label", "t"]
    )
    return code, json.loads((tmp_path / "out/t-try1.json").read_text())


def _assert_restored(grabber):
    values = grabber.device_property_map.values
    assert values["TriggerMode"] == "On"
    assert values["TriggerSource"] == "Software"
    assert values["PixelFormat"] == "BayerRG8"
    assert values["AcquisitionFrameRate"] == 30.0
    assert not grabber.is_device_open and not grabber.is_streaming


def test_run_sync_flow(fake_env, tmp_path):
    code, result = _run_sync(tmp_path)
    assert result["invalid"] == [] and result["error"] == ""
    assert code == 0
    assert result["sync"] is True
    assert result["action_time_ns"] == T0
    assert result["interval_us"] == 33333
    assert result["F"] == 0 and result["sync_slots"] == 9000
    assert result["nic_dropped_window"]["delta"] == 72_000
    assert result["D"] == 1.0
    assert result["pcie_before"] and result["pcie_after"]
    cam = result["cameras"][0]
    assert cam["sync"]["first_k"] == 60 and cam["sync"]["last_k"] == 9059
    assert cam["expected_frames"] == pytest.approx(cam["counting_s"] / 0.033333)
    assert "listener" not in cam
    # 取り込みを止めるのは区間の終わりの 1 秒以上後
    assert fake_env["clock"].now >= 1000 + 5 + 300 + 1
    for g in fake_env["grabbers"]:
        log = g.log
        names = [n for n, _ in log]
        assert names[:3] == ["TriggerMode", "TriggerSelector", "TriggerSource"]
        start = names.index("ActionSchedulerCancel")
        assert log[start + 1] == ("TriggerMode", "On")
        restore = len(names) - 1 - names[::-1].index("ActionSchedulerCancel")
        assert log[restore - 1] == ("TriggerMode", "Off")
        assert log[-1] == ("TriggerMode", "On")
        _assert_restored(g)


def test_run_sync_drop_incomplete_false(fake_env, tmp_path):
    fake_env["drop_incomplete"] = False
    code, result = _run_sync(tmp_path)
    assert code == 1
    assert len(result["invalid"]) == 8
    assert all(r.startswith("(g)") for r in result["invalid"])
    assert all(g.log == [] for g in fake_env["grabbers"])


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_run_sync_signal_cleans_up(fake_env, tmp_path, signum):
    clock = fake_env["clock"]
    sent = []

    def interrupt(now):
        if now > 1100 and not sent:
            sent.append(True)
            os.kill(os.getpid(), signum)

    clock.on_sleep = interrupt
    before = signal.getsignal(signum)
    code, result = _run_sync(tmp_path)
    assert code == 1
    assert signal.Signals(signum).name in result["error"]
    assert any(r.startswith("(f)") for r in result["invalid"])
    assert result["F"] is None and result["D"] is None
    for g in fake_env["grabbers"]:
        _assert_restored(g)
    assert signal.getsignal(signum) is before
