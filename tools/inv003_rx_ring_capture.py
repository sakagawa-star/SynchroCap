#!/usr/bin/env python3
"""inv-003: enp7s0 の受信バッファ（rx ring）の実験用の取り込みスクリプト。

仕様: docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/criteria.md 5 章。
8 台のカメラを 1920x1200・BayerGR8・`--fps`（既定 50）のフリーランで --duration 秒取り込み、
フレームは保存せず捨てる。取り込みの前後に NIC・カーネルのカウンタを読み、
結果を {--out}/{--label}-try{N}.json に保存する。

このスクリプトは「取りこぼしあり」の判定をしない（criteria 6 章に従い人が行う）。
無効の条件 (c) も判定しない（cameras の値から人が判定する）。
sudo は使わない。受信バッファの値は変えない。

`--sync` を付けたときは、8 台を Action Scheduler の同じ時刻で撮らせる。仕様:
docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-sync/criteria.md 5 章。
この場合は無効の条件 (c)(i)(j) もスクリプトが判定し、F・D を結果に書く。
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 固定する条件（criteria.md 2 章「実験の環境と固定する条件」）
# ---------------------------------------------------------------------------

IFACE = "enp7s0"

# criteria 2 章「環境」: カメラ 8 台のシリアル番号
EXPECTED_SERIALS = frozenset(
    [
        "05520125",
        "05520126",
        "05520128",
        "05520129",
        "41520554",
        "41520556",
        "41520557",
        "09620700",
    ]
)

# criteria 2 章「固定する条件」/ 5.2 の 1・2・3（本文書で置いた条件。8 章）
EXPECTED_TX = 4096
EXPECTED_MTU = 9126
EXPECTED_SMP_AFFINITY = "0-7"
EXPECTED_GRO = "on"
EXPECTED_LRO = "on"
EXPECTED_RX_USECS = 112
EXPECTED_PACKET_SIZE = 9000  # GevSCPSPacketSize（取り込み中。criteria 2 章）
EXPECTED_THROUGHPUT_LIMIT_MODE = "Off"  # DeviceLinkThroughputLimitMode
EXPECTED_PTP_STATUS = "Slave"

# criteria 2 章「固定する条件」/ 5.2 の 4: カメラに設定する値（設定の順）
DEFAULT_FPS = 50
ALLOWED_FPS = (30, 50)


def camera_settings(fps: int) -> List[Tuple[str, Any]]:
    return [
        ("TriggerMode", "Off"),
        ("PixelFormat", "BayerGR8"),
        ("Width", 1920),
        ("Height", 1200),
        ("ExposureAuto", "Off"),
        ("ExposureTime", 10000.0),
        ("AcquisitionFrameRate", float(fps)),
    ]


def expected_frames(fps: int, counting_s: float) -> float:
    """期待フレーム数 = fps × 計数秒数。"""
    return fps * counting_s


PROPERTY_KINDS = {
    "TriggerMode": "str",
    "PixelFormat": "str",
    "Width": "int",
    "Height": "int",
    "ExposureAuto": "str",
    "ExposureTime": "float",
    "AcquisitionFrameRate": "float",
}

# 5.2 の 5・6: 区間の始まり・読み取りで読む IC4 のカウンタ
IC4_COUNTERS = [
    "StreamDeliveredFrameCount",
    "StreamPacketLossFrameCount",
    "StreamResendRequestedPackets",
    "StreamLostFrameCount",
]

# recording_controller.py の QUEUE_BUFFER_COUNT と同じ
QUEUE_BUFFER_COUNT = 500
PROGRESS_INTERVAL_S = 60.0

# 5.2 の 7: 判定に必要なカウンタ（名前は collect_counters が作る平坦なキー）
REQUIRED_FIXED = [
    "ethtool.InDroppedDma",
    "carrier_changes",
    "softnet.dropped",
    "udp.RcvbufErrors",
    "udp.InErrors",
]
QUEUE_COUNTER_RE = re.compile(r"^ethtool\..*\b(AllocFails|SkbAllocFails)$")


# ---------------------------------------------------------------------------
# 純粋関数（カメラなしで動く。criteria 5.4）
# ---------------------------------------------------------------------------


def parse_ethtool_ring(text: str) -> Dict[str, int]:
    """`ethtool -g` の出力から Current hardware settings の RX・TX を返す。"""
    current = False
    result: Dict[str, int] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Current hardware settings"):
            current = True
            continue
        if not current:
            continue
        m = re.match(r"^(RX|TX):\s*(\d+)\s*$", stripped)
        if m:
            result[m.group(1)] = int(m.group(2))
    if "RX" not in result or "TX" not in result:
        raise ValueError("Current hardware settings の RX/TX を読めない")
    return result


def parse_ethtool_stats(text: str) -> Dict[str, int]:
    """`ethtool -S` の出力から 項目名 -> int の辞書を返す（項目名に空白・[ ] を含みうる）。"""
    result: Dict[str, int] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(.+?):\s*(-?\d+)\s*$", line)
        if m:
            result[m.group(1)] = int(m.group(2))
    return result


def parse_softnet_dropped(text: str) -> int:
    """`/proc/net/softnet_stat` の全 CPU の 2 列目（16 進）の合計を返す。"""
    total = 0
    for line in text.splitlines():
        cols = line.split()
        if len(cols) < 2:
            continue
        total += int(cols[1], 16)
    return total


def parse_snmp_udp(text: str) -> Dict[str, int]:
    """`/proc/net/snmp` の Udp の見出し行と値の行から 項目名 -> int の辞書を返す。"""
    header: Optional[List[str]] = None
    for line in text.splitlines():
        if not line.startswith("Udp:"):
            continue
        cols = line.split()[1:]
        if header is None:
            header = cols
            continue
        if len(cols) != len(header):
            raise ValueError("Udp の見出し行と値の行の列数が違う")
        return {k: int(v) for k, v in zip(header, cols)}
    raise ValueError("Udp の行を読めない")


def diff_counters(
    before: Dict[str, int], after: Dict[str, int]
) -> Tuple[Dict[str, int], List[str]]:
    """項目ごとの差（after - before）と、片方にしか無い項目の名前の一覧を返す。"""
    diff = {k: after[k] - before[k] for k in before if k in after}
    missing = sorted((set(before) ^ set(after)))
    return diff, missing


def parse_ethtool_features(text: str) -> Dict[str, str]:
    """`ethtool -k` の出力から 項目名 -> on/off の辞書を返す（[fixed] は無視）。"""
    result: Dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z0-9_\-]+):\s*(on|off)\b", line)
        if m:
            result[m.group(1)] = m.group(2)
    return result


def parse_ethtool_coalesce(text: str) -> int:
    """`ethtool -c` の出力から rx-usecs（int）を返す。"""
    for line in text.splitlines():
        m = re.match(r"^rx-usecs:\s*(\d+)\s*$", line.strip())
        if m:
            return int(m.group(1))
    raise ValueError("rx-usecs を読めない")


def check_required(
    diff: Dict[str, int], missing: List[str], required: List[str]
) -> List[str]:
    """必須の項目が欠けているか、差が負なら、その項目名の一覧を返す（0 は問題なし）。"""
    problems: List[str] = []
    missing_set = set(missing)
    for name in required:
        if name in missing_set or name not in diff or diff[name] < 0:
            problems.append(name)
    return problems


# ---------------------------------------------------------------------------
# --sync の固定する条件と純粋関数（rx-ring-sync/criteria.md 2〜5 章）
# ---------------------------------------------------------------------------

SYNC_FPS = 50
SYNC_DURATION_S = 300
SYNC_INTERVAL_US = 33333
SYNC_PERIOD_NS = SYNC_INTERVAL_US * 1000
SYNC_LEAD_NS = 3_000_000_000  # TimestampLatch の値からの ActionSchedulerTime
SYNC_SETUP_LIMIT_S = 2.0  # 8 台への設定の上限
SYNC_WINDOW_START_S = 5.0  # TimestampLatch の実行から計数区間の始まりまで
SYNC_STOP_DELAY_S = 1.0  # 区間の終わりの読み取りから取り込みを止めるまで
EVAL_K_FIRST = 60
EVAL_K_LAST = 9059
EVAL_K_COUNT = EVAL_K_LAST - EVAL_K_FIRST + 1
NUMBER_SPREAD_LIMIT = 9  # (c) 「番号 - k」の最大 - 最小がこれを超えたら無効
EDGE_FIRST_K_LIMIT = 90  # (c) 最初の k がこれ以上なら無効
EDGE_LAST_K_LIMIT = 9029  # (c) 最後の k がこれ以下なら無効
PHASE_SPREAD_LIMIT_NS = 1_000_000  # (i)
SYNC_CONFIRM_MIN_SLOTS = 8911

PCIE_DEVICES = ("0000:06:01.0", "0000:07:00.0")
EXPECTED_LINK_SPEED = "5.0 GT/s PCIe"
EXPECTED_LINK_WIDTH = 2
PCI_SYSFS = "/sys/bus/pci/devices"
AER_KEYS = (
    ("aer_dev_fatal", "TOTAL_ERR_FATAL"),
    ("aer_dev_nonfatal", "TOTAL_ERR_NONFATAL"),
)

# (j) 取り込みの終わりの stream_statistics で 1 以上なら無効にする項目
DROP_STATS = (
    "device_underrun",
    "device_transform_underrun",
    "transform_underrun",
    "sink_underrun",
    "sink_ignored",
)
STREAM_STATS = (
    "device_delivered",
    "device_transmission_error",
    "device_transform_underrun",
    "device_underrun",
    "transform_delivered",
    "transform_underrun",
    "sink_delivered",
    "sink_underrun",
    "sink_ignored",
)


def sync_camera_settings() -> List[Tuple[str, Any]]:
    """--sync で控えて戻す対象（設定の順）。TriggerMode はスケジュールの取消の後に On にする。"""
    settings = camera_settings(SYNC_FPS)
    return (
        settings[:1]
        + [("TriggerSelector", "FrameStart"), ("TriggerSource", "Action0")]
        + settings[1:]
    )


def slot_k(timestamp_ns: int, action_time_ns: int) -> int:
    """撮影の番号 k（四捨五入）。"""
    return (timestamp_ns - action_time_ns + SYNC_PERIOD_NS // 2) // SYNC_PERIOD_NS


def slot_phase_ns(timestamp_ns: int, action_time_ns: int) -> int:
    """位相 = カメラの時刻 - (ActionSchedulerTime + k * 周期)。"""
    k = slot_k(timestamp_ns, action_time_ns)
    return timestamp_ns - (action_time_ns + k * SYNC_PERIOD_NS)


def frames_by_k(
    frames: List[Tuple[int, int]], action_time_ns: int
) -> List[Tuple[int, int, int]]:
    """(番号, 時刻) の一覧から、評価の範囲の (k, 番号, 時刻) を時刻の順で返す。"""
    result = []
    for number, ts in sorted(frames, key=lambda f: f[1]):
        k = slot_k(ts, action_time_ns)
        if EVAL_K_FIRST <= k <= EVAL_K_LAST:
            result.append((k, number, ts))
    return result


def analyze_camera(
    frames: List[Tuple[int, int]], action_time_ns: int
) -> Dict[str, Any]:
    """カメラ 1 台の評価の範囲の集計（受信の欠け、飛ばした数、位相、(c) の理由）。"""
    rows = frames_by_k(frames, action_time_ns)
    if not rows:
        return {
            "first_k": None,
            "first_number": None,
            "first_timestamp_ns": None,
            "last_k": None,
            "last_number": None,
            "last_timestamp_ns": None,
            "frames": 0,
            "unique_k": 0,
            "missing": None,
            "skipped": None,
            "phase_min_ns": None,
            "phase_max_ns": None,
            "c_reasons": ["評価の範囲のフレームを 1 枚も受け取っていない"],
        }
    first, last = rows[0], rows[-1]
    offsets = [number - k for k, number, _ in rows]
    unique_k = len({k for k, _, _ in rows})
    skipped = max(0, (first[1] - first[0]) - (last[1] - last[0]))
    phases = [slot_phase_ns(ts, action_time_ns) for _, _, ts in rows]
    reasons: List[str] = []
    spread = max(offsets) - min(offsets)
    if spread > NUMBER_SPREAD_LIMIT:
        reasons.append(
            f"「フレーム番号 - k」の最大 - 最小 {spread} > {NUMBER_SPREAD_LIMIT}"
        )
    if first[0] >= EDGE_FIRST_K_LIMIT:
        reasons.append(f"最初の k {first[0]} >= {EDGE_FIRST_K_LIMIT}")
    if last[0] <= EDGE_LAST_K_LIMIT:
        reasons.append(f"最後の k {last[0]} <= {EDGE_LAST_K_LIMIT}")
    return {
        "first_k": first[0],
        "first_number": first[1],
        "first_timestamp_ns": first[2],
        "last_k": last[0],
        "last_number": last[1],
        "last_timestamp_ns": last[2],
        "frames": len(rows),
        "unique_k": unique_k,
        "missing": max(0, EVAL_K_COUNT - unique_k - skipped),
        "skipped": skipped,
        "phase_min_ns": min(phases),
        "phase_max_ns": max(phases),
        "c_reasons": reasons,
    }


def phase_spread(
    frames: Dict[str, List[Tuple[int, int]]], action_time_ns: int
) -> Tuple[Optional[int], int]:
    """(撮影の時刻の幅の最大, 8 台すべてを受け取った k の数)。

    8 台すべてを受け取った k が無ければ、幅は None。欠けた位相は補わない。
    """
    per_camera = [
        {k: slot_phase_ns(ts, action_time_ns) for k, _, ts in frames_by_k(f, action_time_ns)}
        for f in frames.values()
    ]
    if not per_camera:
        return None, 0
    common = set(per_camera[0])
    for phases in per_camera[1:]:
        common &= set(phases)
    if not common:
        return None, 0
    widest = max(
        max(p[k] for p in per_camera) - min(p[k] for p in per_camera) for k in common
    )
    return widest, len(common)


def drop_rate(
    nic_dropped: Optional[int], delivered: List[Optional[int]]
) -> Optional[float]:
    """D = InDroppedDma の増分 / StreamDeliveredFrameCount の増分の合計。欠けた値は None。"""
    if nic_dropped is None or nic_dropped < 0:
        return None
    if not delivered or any(d is None or d < 0 for d in delivered):
        return None
    total = sum(delivered)
    if total <= 0:
        return None
    return nic_dropped / total


def analyze_sync(
    frames: Dict[str, List[Tuple[int, int]]],
    action_time_ns: int,
    nic_dropped: Optional[int],
    delivered: List[Optional[int]],
) -> Dict[str, Any]:
    """8 台の集計。F・D・幅と、(c)(i) の無効の理由を返す。"""
    cameras = {s: analyze_camera(f, action_time_ns) for s, f in frames.items()}
    invalid = [
        f"(c) {serial} {reason}"
        for serial, cam in cameras.items()
        for reason in cam["c_reasons"]
    ]
    spread, slots = phase_spread(frames, action_time_ns)
    if spread is not None and spread > PHASE_SPREAD_LIMIT_NS:
        invalid.append(f"(i) 撮影の時刻の幅 {spread} ns > {PHASE_SPREAD_LIMIT_NS} ns")
    confirmed = slots >= SYNC_CONFIRM_MIN_SLOTS
    missing_total: Optional[int] = None
    d_value: Optional[float] = None
    if cameras and all(c["frames"] > 0 for c in cameras.values()):
        missing_total = sum(c["missing"] for c in cameras.values())
        if confirmed:
            d_value = drop_rate(nic_dropped, delivered)
    return {
        "cameras": cameras,
        "phase_spread_max_ns": spread,
        "sync_slots": slots,
        "sync_confirmed": confirmed,
        "frames_missing_total": missing_total,
        "F": missing_total,
        "D": d_value,
        "invalid": invalid,
    }


def drop_reasons(
    serial: str, lost_delta: Optional[int], stats: Optional[Dict[str, int]]
) -> List[str]:
    """(j) と、stream_statistics が読めないときの (h)。"""
    reasons: List[str] = []
    if lost_delta is not None and lost_delta >= 1:
        reasons.append(f"(j) {serial} StreamLostFrameCount の増分 {lost_delta}")
    if stats is None:
        reasons.append(f"(h) {serial} stream_statistics を読めない")
        return reasons
    for name in DROP_STATS:
        if stats[name] >= 1:
            reasons.append(f"(j) {serial} stream_statistics {name} {stats[name]}")
    return reasons


def parse_aer_total(text: str, key: str) -> Optional[int]:
    """aer_dev_* の中身から TOTAL_ERR_* の値を返す。無ければ None。"""
    for line in text.splitlines():
        cols = line.split()
        if len(cols) == 2 and cols[0] == key and cols[1].isdigit():
            return int(cols[1])
    return None


def read_pcie(root: str = PCI_SYSFS) -> Dict[str, Dict[str, Any]]:
    """2 か所の PCIe の速さ・幅・エラーの累計を読む（読めない項目は None）。"""
    result: Dict[str, Dict[str, Any]] = {}
    for dev in PCIE_DEVICES:
        info: Dict[str, Any] = {}
        try:
            info["speed"] = _read_text(f"{root}/{dev}/current_link_speed").strip()
        except OSError:
            info["speed"] = None
        try:
            info["width"] = int(_read_text(f"{root}/{dev}/current_link_width").strip())
        except (OSError, ValueError):
            info["width"] = None
        for filename, key in AER_KEYS:
            try:
                info[key] = parse_aer_total(_read_text(f"{root}/{dev}/{filename}"), key)
            except OSError:
                info[key] = None
        result[dev] = info
    return result


def check_pcie_link(pcie: Dict[str, Dict[str, Any]]) -> List[str]:
    """速さ・幅が 2 章と違えば (g) の理由を返す。"""
    reasons: List[str] = []
    for dev, info in pcie.items():
        if info["speed"] != EXPECTED_LINK_SPEED:
            reasons.append(
                f"(g) {dev} current_link_speed {info['speed']} != {EXPECTED_LINK_SPEED}"
            )
        if info["width"] != EXPECTED_LINK_WIDTH:
            reasons.append(
                f"(g) {dev} current_link_width {info['width']} != {EXPECTED_LINK_WIDTH}"
            )
    return reasons


def check_aer(
    before: Dict[str, Dict[str, Any]], after: Optional[Dict[str, Dict[str, Any]]]
) -> List[str]:
    """訂正できないエラーが増えていれば (AER)、読めなければ (h)。after=None は前だけ見る。"""
    reasons: List[str] = []
    for dev in before:
        for _, key in AER_KEYS:
            b = before[dev][key]
            if after is None:
                if b is None:
                    reasons.append(f"(h) {dev} {key} を読めない")
                continue
            a = after[dev][key]
            if a is None:
                reasons.append(f"(h) {dev} {key} を読めない")
            elif b is not None and a > b:
                reasons.append(f"(AER) {dev} {key} が増えた: {b} -> {a}")
    return reasons


# ---------------------------------------------------------------------------
# PC 側の読み取り
# ---------------------------------------------------------------------------


def _run(cmd: List[str]) -> str:
    return subprocess.run(
        cmd, check=True, capture_output=True, text=True, timeout=30
    ).stdout


def _read_text(path: str) -> str:
    return Path(path).read_text()


def read_irq_affinity() -> Dict[str, str]:
    """`/proc/interrupts` で enp7s0 を含む行の IRQ 番号ごとの smp_affinity_list。"""
    result: Dict[str, str] = {}
    for line in _read_text("/proc/interrupts").splitlines():
        if IFACE not in line:
            continue
        m = re.match(r"^\s*(\d+):", line)
        if not m:
            continue
        irq = m.group(1)
        result[irq] = _read_text(f"/proc/irq/{irq}/smp_affinity_list").strip()
    return result


def read_nic_conf() -> Dict[str, Any]:
    features = parse_ethtool_features(_run(["ethtool", "-k", IFACE]))
    return {
        "mtu": int(_read_text(f"/sys/class/net/{IFACE}/mtu").strip()),
        "smp_affinity_list": read_irq_affinity(),
        "gro": features.get("generic-receive-offload"),
        "lro": features.get("large-receive-offload"),
        "rx_usecs": parse_ethtool_coalesce(_run(["ethtool", "-c", IFACE])),
    }


def check_nic_conf(conf: Dict[str, Any]) -> List[str]:
    """5.2 の 3: 2 章の値との不一致を (g) の理由として返す。"""
    reasons: List[str] = []
    if conf["mtu"] != EXPECTED_MTU:
        reasons.append(f"(g) MTU {conf['mtu']} != {EXPECTED_MTU}")
    if not conf["smp_affinity_list"]:
        reasons.append(f"(g) /proc/interrupts に {IFACE} の IRQ が無い")
    for irq, aff in conf["smp_affinity_list"].items():
        if aff != EXPECTED_SMP_AFFINITY:
            reasons.append(
                f"(g) IRQ {irq} smp_affinity_list {aff} != {EXPECTED_SMP_AFFINITY}"
            )
    if conf["gro"] != EXPECTED_GRO:
        reasons.append(f"(g) generic-receive-offload {conf['gro']} != {EXPECTED_GRO}")
    if conf["lro"] != EXPECTED_LRO:
        reasons.append(f"(g) large-receive-offload {conf['lro']} != {EXPECTED_LRO}")
    if conf["rx_usecs"] != EXPECTED_RX_USECS:
        reasons.append(f"(g) rx-usecs {conf['rx_usecs']} != {EXPECTED_RX_USECS}")
    return reasons


def collect_counters() -> Dict[str, int]:
    """取り込みの前後で読む PC のカウンタ（平坦なキー）。

    ethtool.{項目名}、softnet.dropped、udp.{項目名}、carrier_changes
    """
    counters: Dict[str, int] = {}
    for k, v in parse_ethtool_stats(_run(["ethtool", "-S", IFACE])).items():
        counters[f"ethtool.{k}"] = v
    counters["softnet.dropped"] = parse_softnet_dropped(
        _read_text("/proc/net/softnet_stat")
    )
    for k, v in parse_snmp_udp(_read_text("/proc/net/snmp")).items():
        counters[f"udp.{k}"] = v
    counters["carrier_changes"] = int(
        _read_text(f"/sys/class/net/{IFACE}/carrier_changes").strip()
    )
    return counters


def required_counter_names(before: Dict[str, int], after: Dict[str, int]) -> List[str]:
    """判定に必要なカウンタの名前（各キューの AllocFails・SkbAllocFails は前後の和集合）。"""
    names = list(REQUIRED_FIXED)
    for k in sorted(set(before) | set(after)):
        if QUEUE_COUNTER_RE.match(k) and k not in names:
            names.append(k)
    return names


# ---------------------------------------------------------------------------
# カメラ側（imagingcontrol4 は関数の中で import する）
# ---------------------------------------------------------------------------


class _Abort(Exception):
    """始めずに終わる（無効の理由は result["invalid"] に書き済み）。"""


class _Interrupted(BaseException):
    """--sync で SIGINT・SIGTERM を受けた。"""


def _now() -> Tuple[float, str]:
    return time.monotonic(), datetime.now().astimezone().isoformat()


def _make_listener():
    """届いたフレームをコールバックで取り出してすぐ捨てる QueueSinkListener。"""
    import imagingcontrol4 as ic4

    class _DiscardListener(ic4.QueueSinkListener):
        def sink_connected(self, sink, image_type, min_buffers_required) -> bool:
            return True

        def sink_disconnected(self, sink) -> None:
            pass

        def frames_queued(self, sink) -> None:
            while True:
                buf = sink.try_pop_output_buffer()
                if buf is None:
                    break
                del buf  # バッファを解放して sink の空きキューに戻す

    return _DiscardListener()


def _make_sync_listener():
    """番号と時刻だけを控えて、映像は捨てる QueueSinkListener。"""
    import imagingcontrol4 as ic4

    class _MetaListener(ic4.QueueSinkListener):
        def __init__(self) -> None:
            self.frames: List[Tuple[int, int]] = []
            self.errors: List[str] = []

        def sink_connected(self, sink, image_type, min_buffers_required) -> bool:
            return True

        def sink_disconnected(self, sink) -> None:
            pass

        def frames_queued(self, sink) -> None:
            while True:
                buf = sink.try_pop_output_buffer()
                if buf is None:
                    break
                try:
                    meta = buf.meta_data
                    self.frames.append(
                        (meta.device_frame_number, meta.device_timestamp_ns)
                    )
                except Exception as e:  # noqa: BLE001
                    self.errors.append(f"{type(e).__name__}: {e}")
                finally:
                    buf.release()

    return _MetaListener()


def _read_prop(pm, name: str, kind: str):
    if kind == "int":
        return pm.get_value_int(name)
    if kind == "float":
        return pm.get_value_float(name)
    return pm.get_value_str(name)


def read_packet_size(cam: Dict[str, Any]) -> Tuple[Optional[int], Optional[str]]:
    """GevSCPSPacketSize を読む。読めなければ (None, 例外内容)。"""
    try:
        return cam["grabber"].device_property_map.get_value_int("GevSCPSPacketSize"), None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"


def packet_size_reason(
    serial: str, when: str, value: Optional[int], error: Optional[str] = None
) -> Optional[str]:
    """取り込み中のパケットサイズが 9000 でなければ理由 (g) の文字列、よければ None。"""
    if value is None:
        return f"(g) {serial} {when}の GevSCPSPacketSize を読めなかった: {error}"
    if value != EXPECTED_PACKET_SIZE:
        return (
            f"(g) {serial} {when}の GevSCPSPacketSize {value} != {EXPECTED_PACKET_SIZE}"
        )
    return None


def read_ic4_counters(cam: Dict[str, Any]) -> Dict[str, Optional[int]]:
    """カメラ 1 台の 4 つの IC4 カウンタを読む（読めない項目は None。0 で補わない）。

    StreamStatistics 系のプロパティは Grabber.driver_property_map（GenTL の
    Device モジュール。properties_Device.md の「Device GenICam document」）にある。
    """
    pm = cam["grabber"].driver_property_map
    values: Dict[str, Optional[int]] = {}
    for name in IC4_COUNTERS:
        try:
            values[name] = pm.get_value_int(name)
        except Exception as e:  # noqa: BLE001
            values[name] = None
            cam["errors"].append(f"read {name}: {e}")
    return values


def stop_camera(cam: Dict[str, Any]) -> None:
    """取り込みとストリームを止める。失敗は cam["stop_failed"] に記録して続ける。"""
    g = cam["grabber"]
    try:
        if g.is_acquisition_active:
            g.acquisition_stop()
    except Exception as e:  # noqa: BLE001
        cam["stop_failed"].append(f"acquisition_stop: {e}")
    try:
        if g.is_streaming:
            g.stream_stop()
    except Exception as e:  # noqa: BLE001
        cam["stop_failed"].append(f"stream_stop: {e}")


def restore_and_close(cam: Dict[str, Any]) -> None:
    """控えた値に逆順で戻し、カメラを閉じる。戻せなかったものは cam["unrestored"] に記録。"""
    g = cam["grabber"]
    try:
        is_open = g.is_device_open
    except Exception:  # noqa: BLE001
        is_open = False
    if is_open:
        pm = g.device_property_map
        # --sync: まず TriggerMode Off と ActionSchedulerCancel（criteria 5 章の 2）
        if cam.get("sync_mode") and cam["touched"]:
            for name, value in (("TriggerMode", "Off"), ("ActionSchedulerCancel", True)):
                try:
                    pm.set_value(name, value)
                except Exception as e:  # noqa: BLE001
                    cam["unrestored"].append(
                        {"property": name, "original": None, "error": str(e)}
                    )
        for name in reversed(cam["touched"]):
            try:
                pm.set_value(name, cam["original"][name])
            except Exception as e:  # noqa: BLE001
                cam["unrestored"].append(
                    {"property": name, "original": cam["original"][name], "error": str(e)}
                )
        try:
            g.device_close()
        except Exception as e:  # noqa: BLE001
            cam["errors"].append(f"device_close: {e}")
    cam["restored"] = True


# ---------------------------------------------------------------------------
# 結果の保存（5.1: 排他的な作成。既存のファイルは上書きしない）
# ---------------------------------------------------------------------------


def save_result(result: Dict[str, Any], out_dir: str, label: str) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        path = out / f"{label}-try{n}.json"
        try:
            fh = open(path, "x", encoding="utf-8")
        except FileExistsError:
            n += 1
            continue
        with fh:
            result["try"] = n
            json.dump(result, fh, ensure_ascii=False, indent=2, default=str)
            fh.write("\n")
        return path


def _skew(values: List[float]) -> Optional[float]:
    return (max(values) - min(values)) if values else None


# ---------------------------------------------------------------------------
# --sync の取り込み（rx-ring-sync/criteria.md 5 章）
# ---------------------------------------------------------------------------


def configure_sync(cam: Dict[str, Any]) -> None:
    """控えて、設定する。スケジュールを取り消してから TriggerMode On にする。"""
    pm = cam["grabber"].device_property_map
    settings = sync_camera_settings()
    for name, _ in settings:
        cam["original"][name] = _read_prop(pm, name, PROPERTY_KINDS.get(name, "str"))
    for name, value in settings:
        cam["touched"].append(name)
        pm.set_value(name, value)
        cam["applied"][name] = value
    pm.set_value("ActionSchedulerCancel", True)
    pm.set_value("TriggerMode", "On")
    cam["applied"]["TriggerMode"] = "On"


def _read_in_dropped_dma() -> Optional[int]:
    try:
        stats = parse_ethtool_stats(_run(["ethtool", "-S", IFACE]))
    except (OSError, subprocess.SubprocessError):
        return None
    return stats.get("InDroppedDma")


def _sleep_until(deadline: float, cams: List[Dict[str, Any]], t0: float) -> None:
    """deadline（time.monotonic()）まで待つ。60 秒ごとに進み具合を出す。"""
    next_progress = time.monotonic() + PROGRESS_INTERVAL_S
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 1.0))
        if time.monotonic() >= next_progress and deadline - time.monotonic() > 0:
            next_progress += PROGRESS_INTERVAL_S
            line = []
            for cam in cams:
                try:
                    n = cam["grabber"].driver_property_map.get_value_int(
                        "StreamDeliveredFrameCount"
                    )
                except Exception:  # noqa: BLE001
                    n = "?"
                line.append(f"{cam['serial']}={n}")
            print(
                f"[{time.monotonic() - t0:7.0f}s] StreamDeliveredFrameCount "
                + " ".join(line),
                flush=True,
            )


def _check_packet_size(
    cams: List[Dict[str, Any]], key: str, when: str, invalid: List[str]
) -> None:
    for cam in cams:
        cam[key], err = read_packet_size(cam)
        reason = packet_size_reason(cam["serial"], when, cam[key], err)
        if reason:
            invalid.append(reason)


def _read_window(cams: List[Dict[str, Any]], prefix: str, values_key: str) -> Optional[int]:
    """InDroppedDma、続けて 8 台の IC4 のカウンタを読む。InDroppedDma を返す。"""
    dropped = _read_in_dropped_dma()
    for cam in cams:
        values = read_ic4_counters(cam)
        cam[f"{prefix}_mono"], cam[f"{prefix}_wall"] = _now()
        cam[values_key] = values
    return dropped


def measure_sync(
    args: argparse.Namespace,
    result: Dict[str, Any],
    cams: List[Dict[str, Any]],
) -> None:
    """ストリームの開始から、取り込みを止めるまで。"""
    import imagingcontrol4 as ic4

    invalid: List[str] = result["invalid"]
    for cam in cams:
        cam["listener"] = _make_sync_listener()
        cam["sink"] = ic4.QueueSink(
            cam["listener"], accepted_pixel_formats=[ic4.PixelFormat.BayerGR8]
        )
        g = cam["grabber"]
        g.stream_setup(
            cam["sink"], setup_option=ic4.StreamSetupOption.DEFER_ACQUISITION_START
        )
        cam["sink"].alloc_and_queue_buffers(QUEUE_BUFFER_COUNT)
        g.acquisition_start()
        cam["start_mono"], cam["start_wall"] = _now()
    result["t0"] = cams[-1]["start_wall"]

    pm = cams[0]["grabber"].device_property_map
    latch_mono = time.monotonic()
    pm.set_value("TimestampLatch", True)
    action_time = pm.get_value_int("TimestampLatchValue") + SYNC_LEAD_NS
    for cam in cams:
        cpm = cam["grabber"].device_property_map
        cpm.set_value("ActionSchedulerTime", action_time)
        cpm.set_value("ActionSchedulerInterval", SYNC_INTERVAL_US)
        cpm.set_value("ActionSchedulerCommit", True)
    elapsed = time.monotonic() - latch_mono
    if elapsed > SYNC_SETUP_LIMIT_S:
        raise RuntimeError(
            f"8 台へのスケジュールの設定が {elapsed:.3f} 秒かかった（上限 {SYNC_SETUP_LIMIT_S} 秒）"
        )
    result["action_time_ns"] = action_time

    _sleep_until(latch_mono + SYNC_WINDOW_START_S, cams, latch_mono)
    window_start = time.monotonic()
    dropped_start = _read_window(cams, "window_start", "counters_window_start")
    result["nic_dropped_window"] = {"start": dropped_start, "end": None, "delta": None}
    _check_packet_size(cams, "packet_size_window_start", "取り込み直後", invalid)

    _sleep_until(window_start + args.duration, cams, latch_mono)
    dropped_end = _read_window(cams, "read", "counters_read")
    read_done = time.monotonic()
    delta = None
    if dropped_start is not None and dropped_end is not None:
        delta = dropped_end - dropped_start
    result["nic_dropped_window"].update(end=dropped_end, delta=delta)
    if delta is None or delta < 0:
        invalid.append(f"(h) 計数区間の InDroppedDma が読めないか差が負: {delta}")
    _check_packet_size(cams, "packet_size_window_end", "区間の終わり", invalid)

    _sleep_until(read_done + SYNC_STOP_DELAY_S, cams, latch_mono)
    for cam in cams:
        try:
            st = cam["grabber"].stream_statistics
            cam["stream_statistics"] = {n: getattr(st, n) for n in STREAM_STATS}
        except Exception as e:  # noqa: BLE001
            cam["stream_statistics"] = None
            cam["errors"].append(f"stream_statistics: {e}")


def apply_sync_analysis(result: Dict[str, Any], cams: List[Dict[str, Any]]) -> None:
    """取り込みを止めた後に (c)(i)(j) を判定し、F・D などを result に書く。"""
    invalid: List[str] = result["invalid"]
    for cam in cams:
        invalid.extend(
            drop_reasons(
                cam["serial"],
                cam["counters_delta"]["StreamLostFrameCount"],
                cam["stream_statistics"],
            )
        )
        if cam["listener"].errors:
            invalid.append(
                f"(h) {cam['serial']} フレームの番号と時刻を読めない: "
                f"{len(cam['listener'].errors)} 件 {cam['listener'].errors[0]}"
            )
    summary = analyze_sync(
        {c["serial"]: list(c["listener"].frames) for c in cams},
        result["action_time_ns"],
        result["nic_dropped_window"]["delta"],
        [c["counters_delta"]["StreamDeliveredFrameCount"] for c in cams],
    )
    for cam in cams:
        rec = summary["cameras"][cam["serial"]]
        cam["sync"] = {k: v for k, v in rec.items() if k != "c_reasons"}
    for key in (
        "phase_spread_max_ns",
        "sync_slots",
        "sync_confirmed",
        "frames_missing_total",
        "F",
        "D",
    ):
        result[key] = summary[key]
    invalid.extend(summary["invalid"])


# ---------------------------------------------------------------------------
# 本体（5.2 の流れ）
# ---------------------------------------------------------------------------


def run(args: argparse.Namespace) -> int:
    result: Dict[str, Any] = {
        "label": args.label,
        "try": None,
        "expect_rx": args.expect_rx,
        "duration_s": args.duration,
        "fps": args.fps,
        "t0": None,
        "start_skew_s": None,
        "window_start_skew_s": None,
        "read_skew_s": None,
        "ring": None,
        "nic_conf": None,
        "cameras": [],
        "counters_before": None,
        "counters_after": None,
        "counters_diff": None,
        "counters_missing": [],
        "invalid": [],
        "error": "",
    }
    invalid: List[str] = result["invalid"]
    if args.sync:
        result.update(
            sync=True,
            action_time_ns=None,
            interval_us=SYNC_INTERVAL_US,
            pcie_before=None,
            pcie_after=None,
            nic_dropped_window=None,
            phase_spread_max_ns=None,
            sync_slots=None,
            sync_confirmed=None,
            frames_missing_total=None,
            F=None,
            D=None,
        )
    cams: List[Dict[str, Any]] = []
    measure_started = False
    measured = False
    signal_state = {"cleanup": False, "received": False}
    old_handlers: Dict[int, Any] = {}

    def _on_signal(signum, frame) -> None:
        # 2 回目以降と後始末の間は無視して、後始末を最後まで行う
        if signal_state["cleanup"] or signal_state["received"]:
            return
        signal_state["received"] = True
        raise _Interrupted(signal.Signals(signum).name)

    stack = contextlib.ExitStack()
    counters_before: Optional[Dict[str, int]] = None
    counters_after: Optional[Dict[str, int]] = None
    try:
        if args.sync:
            for signum in (signal.SIGINT, signal.SIGTERM):
                old_handlers[signum] = signal.signal(signum, _on_signal)
        # (1) ethtool -g
        ring = parse_ethtool_ring(_run(["ethtool", "-g", IFACE]))
        result["ring"] = ring
        step1: List[str] = []
        if ring["RX"] != args.expect_rx:
            step1.append(f"(d) RX {ring['RX']} != --expect-rx {args.expect_rx}")
        if ring["TX"] != EXPECTED_TX:
            step1.append(f"(g) TX {ring['TX']} != {EXPECTED_TX}")
        if step1:
            invalid.extend(step1)
            raise _Abort()

        # (2) カメラの列挙・PTP Slave 確認
        import imagingcontrol4 as ic4

        stack.enter_context(ic4.Library.init_context())
        devices = list(ic4.DeviceEnum.devices())
        found = {d.serial: d for d in devices}
        if set(found) != set(EXPECTED_SERIALS):
            invalid.append(
                "(e) カメラのシリアル番号が 2 章の 8 台と不一致: "
                f"found={sorted(found)} expected={sorted(EXPECTED_SERIALS)}"
            )
            raise _Abort()
        step2: List[str] = []
        for serial in sorted(EXPECTED_SERIALS):
            grabber = ic4.Grabber()
            cam: Dict[str, Any] = {
                "serial": serial,
                "grabber": grabber,
                "sink": None,
                "listener": None,
                "original": {},
                "touched": [],
                "applied": {},
                "unrestored": [],
                "stop_failed": [],
                "errors": [],
                "restored": False,
            }
            cams.append(cam)
            grabber.device_open(found[serial])
            pm = grabber.device_property_map
            cam["ptp_status"] = pm.get_value_str("PtpStatus")
            cam["packet_size_start"] = pm.get_value_int("GevSCPSPacketSize")
            cam["throughput_limit_mode"] = pm.get_value_str(
                "DeviceLinkThroughputLimitMode"
            )
            if cam["ptp_status"] != EXPECTED_PTP_STATUS:
                step2.append(f"(b) {serial} PtpStatus {cam['ptp_status']} != Slave")
            if cam["throughput_limit_mode"] != EXPECTED_THROUGHPUT_LIMIT_MODE:
                step2.append(
                    f"(g) {serial} DeviceLinkThroughputLimitMode "
                    f"{cam['throughput_limit_mode']} != {EXPECTED_THROUGHPUT_LIMIT_MODE}"
                )
            if args.sync:
                cam["sync_mode"] = True
                try:
                    cam["drop_incomplete_frames"] = (
                        grabber.driver_property_map.get_value_bool(
                            "DropIncompleteFrames"
                        )
                    )
                except Exception as e:  # noqa: BLE001
                    cam["drop_incomplete_frames"] = None
                    cam["errors"].append(f"read DropIncompleteFrames: {e}")
                if cam["drop_incomplete_frames"] is not True:
                    step2.append(
                        f"(g) {serial} DropIncompleteFrames "
                        f"{cam['drop_incomplete_frames']} != True"
                    )
        if step2:
            invalid.extend(step2)
            raise _Abort()

        # (3) PC の固定条件と、取り込みの前のカウンタ
        nic_conf = read_nic_conf()
        result["nic_conf"] = nic_conf
        step3 = check_nic_conf(nic_conf)
        if args.sync:
            result["pcie_before"] = read_pcie()
            step3.extend(check_pcie_link(result["pcie_before"]))
            invalid.extend(check_aer(result["pcie_before"], None))
        if step3:
            invalid.extend(step3)
            raise _Abort()
        counters_before = collect_counters()
        result["counters_before"] = counters_before

        if args.sync:
            # (4)(5)(6) --sync
            for cam in cams:
                configure_sync(cam)
            measure_started = True
            measure_sync(args, result, cams)
        else:
            # (4) 控えて、設定する
            for cam in cams:
                pm = cam["grabber"].device_property_map
                settings = camera_settings(args.fps)
                for name, _ in settings:
                    cam["original"][name] = _read_prop(pm, name, PROPERTY_KINDS[name])
                for name, value in settings:
                    cam["touched"].append(name)
                    pm.set_value(name, value)
                    cam["applied"][name] = value

            # (5) 8 台を 1 台ずつ開始する
            for cam in cams:
                cam["listener"] = _make_listener()
                cam["sink"] = ic4.QueueSink(
                    cam["listener"], accepted_pixel_formats=[ic4.PixelFormat.BayerGR8]
                )
                g = cam["grabber"]
                g.stream_setup(
                    cam["sink"], setup_option=ic4.StreamSetupOption.DEFER_ACQUISITION_START
                )
                cam["sink"].alloc_and_queue_buffers(QUEUE_BUFFER_COUNT)
                g.acquisition_start()
                cam["start_mono"], cam["start_wall"] = _now()
            t0_mono = cams[-1]["start_mono"]
            result["t0"] = cams[-1]["start_wall"]
            for cam in cams:
                values = read_ic4_counters(cam)
                cam["window_start_mono"], cam["window_start_wall"] = _now()
                cam["counters_window_start"] = values
            for cam in cams:
                cam["packet_size_window_start"], err = read_packet_size(cam)
                reason = packet_size_reason(
                    cam["serial"], "取り込み直後", cam["packet_size_window_start"], err
                )
                if reason:
                    invalid.append(reason)
            deadline = t0_mono + args.duration
            next_progress = time.monotonic() + PROGRESS_INTERVAL_S
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(remaining, 1.0))
                if time.monotonic() >= next_progress and deadline - time.monotonic() > 0:
                    next_progress += PROGRESS_INTERVAL_S
                    line = []
                    for cam in cams:
                        try:
                            n = cam["grabber"].driver_property_map.get_value_int(
                                "StreamDeliveredFrameCount"
                            )
                        except Exception:  # noqa: BLE001
                            n = "?"
                        line.append(f"{cam['serial']}={n}")
                    print(
                        f"[{time.monotonic() - t0_mono:7.0f}s] StreamDeliveredFrameCount "
                        + " ".join(line),
                        flush=True,
                    )

            # (6) 読んでから止める
            for cam in cams:
                values = read_ic4_counters(cam)
                cam["read_mono"], cam["read_wall"] = _now()
                cam["counters_read"] = values
            for cam in cams:
                cam["packet_size_window_end"], err = read_packet_size(cam)
                reason = packet_size_reason(
                    cam["serial"], "区間の終わり", cam["packet_size_window_end"], err
                )
                if reason:
                    invalid.append(reason)
        for cam in cams:
            stop_camera(cam)
        for cam in cams:
            try:
                if cam["grabber"].is_acquisition_active:
                    cam["stop_failed"].append("取り込みが止まっていない")
            except Exception as e:  # noqa: BLE001
                cam["stop_failed"].append(f"is_acquisition_active: {e}")

        # カメラごとの計数秒数・期待フレーム数・区間の増分
        for cam in cams:
            cs = cam["counters_window_start"]
            cr = cam["counters_read"]
            cam["counting_s"] = cam["read_mono"] - cam["window_start_mono"]
            if args.sync:
                cam["expected_frames"] = cam["counting_s"] / (SYNC_INTERVAL_US / 1e6)
            else:
                cam["expected_frames"] = expected_frames(args.fps, cam["counting_s"])
            cam["counters_delta"] = {
                n: (cr[n] - cs[n]) if (cr[n] is not None and cs[n] is not None) else None
                for n in IC4_COUNTERS
            }
        measured = True

        # (7) 取り込みの後のカウンタ
        counters_after = collect_counters()
        result["counters_after"] = counters_after
    except _Abort:
        pass
    except BaseException as e:  # noqa: BLE001
        result["error"] = f"{type(e).__name__}: {e}"
        invalid.append(f"(f) 途中で異常終了: {type(e).__name__}: {e}")
    finally:
        signal_state["cleanup"] = True
        # 後始末: (1) 開始したカメラすべての取り込み・ストリームを止める
        for cam in cams:
            try:
                stop_camera(cam)
            except Exception as e:  # noqa: BLE001
                cam["stop_failed"].append(f"stop_camera: {e}")
        # (2) 設定を戻して閉じる（8）
        for cam in cams:
            try:
                restore_and_close(cam)
            except Exception as e:  # noqa: BLE001
                cam["errors"].append(f"restore_and_close: {e}")
        if args.sync:
            try:
                if measure_started:
                    result["pcie_after"] = read_pcie()
                    invalid.extend(check_pcie_link(result["pcie_after"]))
                    invalid.extend(
                        check_aer(result["pcie_before"], result["pcie_after"])
                    )
                if measured:
                    apply_sync_analysis(result, cams)
            except Exception as e:  # noqa: BLE001
                result["error"] = result["error"] or f"{type(e).__name__}: {e}"
                invalid.append(f"(f) 集計で異常終了: {type(e).__name__}: {e}")
        # (3) 結果を保存する（9）
        _finalize(result, cams, counters_before, counters_after)
        try:
            path = save_result(result, args.out, args.label)
            print(f"saved: {path}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"結果を保存できなかった: {e}", file=sys.stderr)
            print(json.dumps(result, ensure_ascii=False, default=str), file=sys.stderr)
            return 2
        finally:
            try:
                stack.close()
            except Exception as e:  # noqa: BLE001
                print(f"ic4 library exit failed: {e}", file=sys.stderr)
            for signum, handler in old_handlers.items():
                signal.signal(signum, handler)
    return 0 if not result["invalid"] else 1


def _finalize(
    result: Dict[str, Any],
    cams: List[Dict[str, Any]],
    before: Optional[Dict[str, int]],
    after: Optional[Dict[str, int]],
) -> None:
    """カメラの記録を整え、差・(a)(f)(h) の判定を result に書く。"""
    invalid: List[str] = result["invalid"]

    cam_records = []
    for cam in cams:
        rec = {
            k: v
            for k, v in cam.items()
            if k not in ("grabber", "sink", "listener", "touched", "restored")
        }
        rec["settings_touched"] = list(cam["touched"])
        cam_records.append(rec)
        if cam["unrestored"]:
            invalid.append(
                f"(f) {cam['serial']} 戻せなかったプロパティ: "
                f"{[u['property'] for u in cam['unrestored']]}"
            )
        if cam["stop_failed"]:
            invalid.append(f"(f) {cam['serial']} 止められなかった: {cam['stop_failed']}")
        if not cam["restored"]:
            invalid.append(f"(f) {cam['serial']} 設定を戻す処理が完了していない")
    result["cameras"] = cam_records

    timed = [c for c in cams if "start_mono" in c]
    result["start_skew_s"] = _skew([c["start_mono"] for c in timed])
    result["window_start_skew_s"] = _skew(
        [c["window_start_mono"] for c in cams if "window_start_mono" in c]
    )
    result["read_skew_s"] = _skew([c["read_mono"] for c in cams if "read_mono" in c])

    if before is None or after is None:
        return  # 取り込みの後まで進んでいない（理由は invalid に書き済み）

    diff, missing = diff_counters(before, after)
    result["counters_diff"] = diff
    result["counters_missing"] = missing

    # (a) リンク断
    if "carrier_changes" in diff and diff["carrier_changes"] != 0:
        invalid.append(f"(a) carrier_changes が変わった: {diff['carrier_changes']}")

    # (h) 判定に必要なカウンタの欠け・負の差。欠けた値は 0 で補わない
    problems = check_required(diff, missing, required_counter_names(before, after))
    if problems:
        invalid.append(f"(h) 必須カウンタが欠けたか差が負: {problems}")
    cam_diff: Dict[str, int] = {}
    cam_missing: List[str] = []
    cam_required: List[str] = []
    for cam in cams:
        for n in IC4_COUNTERS:
            key = f"{cam['serial']}.{n}"
            cam_required.append(key)
            d = cam.get("counters_delta", {}).get(n)
            if d is None:
                cam_missing.append(key)
            else:
                cam_diff[key] = d
    cam_problems = check_required(cam_diff, cam_missing, cam_required)
    if cam_problems:
        invalid.append(f"(h) IC4 のカウンタが欠けたか差が負: {cam_problems}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="inv-003: enp7s0 の受信バッファの実験（8 台を取り込み、カウンタの前後の差を記録する）"
    )
    parser.add_argument(
        "--expect-rx",
        type=int,
        required=True,
        help="3 章で設定した受信バッファの値（ethtool -g の RX と照合する）",
    )
    parser.add_argument(
        "--duration", type=float, default=3600, help="取り込みの秒数（既定 3600）"
    )
    parser.add_argument(
        "--out", default=".", help="結果のファイルを置くディレクトリ"
    )
    parser.add_argument(
        "--label", default="run", help="結果のファイル名に使う識別子（例: 1-1-2048）"
    )
    parser.add_argument(
        "--fps",
        type=int,
        choices=ALLOWED_FPS,
        default=DEFAULT_FPS,
        help="AcquisitionFrameRate（30 か 50。既定 50）",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="8 台を Action Scheduler の同じ時刻で撮る（--fps 50・--duration 300 のみ）",
    )
    return parser


def check_sync_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """--sync と合わない引数なら、引数のエラーで終わる。"""
    if not args.sync:
        return
    if args.fps != SYNC_FPS:
        parser.error(f"--sync のときの --fps は {SYNC_FPS} だけ")
    if args.duration != SYNC_DURATION_S:
        parser.error(f"--sync のときの --duration は {SYNC_DURATION_S} だけ")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    check_sync_args(parser, args)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
