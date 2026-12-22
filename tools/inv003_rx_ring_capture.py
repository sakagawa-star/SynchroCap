#!/usr/bin/env python3
"""inv-003: enp7s0 の受信バッファ（rx ring）の実験用の取り込みスクリプト。

仕様: docs/issues/inv-003-nic-rx-ring-size/experiments/rx-ring-size/criteria.md 5 章。
8 台のカメラを 1920x1200・BayerGR8・`--fps`（既定 50）のフリーランで --duration 秒取り込み、
フレームは保存せず捨てる。取り込みの前後に NIC・カーネルのカウンタを読み、
結果を {--out}/{--label}-try{N}.json に保存する。

このスクリプトは「取りこぼしあり」の判定をしない（criteria 6 章に従い人が行う）。
無効の条件 (c) も判定しない（cameras の値から人が判定する）。
sudo は使わない。受信バッファの値は変えない。
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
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
    cams: List[Dict[str, Any]] = []
    stack = contextlib.ExitStack()
    counters_before: Optional[Dict[str, int]] = None
    counters_after: Optional[Dict[str, int]] = None
    try:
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
        if step2:
            invalid.extend(step2)
            raise _Abort()

        # (3) PC の固定条件と、取り込みの前のカウンタ
        nic_conf = read_nic_conf()
        result["nic_conf"] = nic_conf
        step3 = check_nic_conf(nic_conf)
        if step3:
            invalid.extend(step3)
            raise _Abort()
        counters_before = collect_counters()
        result["counters_before"] = counters_before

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
            cam["expected_frames"] = expected_frames(args.fps, cam["counting_s"])
            cam["counters_delta"] = {
                n: (cr[n] - cs[n]) if (cr[n] is not None and cs[n] is not None) else None
                for n in IC4_COUNTERS
            }

        # (7) 取り込みの後のカウンタ
        counters_after = collect_counters()
        result["counters_after"] = counters_after
    except _Abort:
        pass
    except BaseException as e:  # noqa: BLE001
        result["error"] = f"{type(e).__name__}: {e}"
        invalid.append(f"(f) 途中で異常終了: {type(e).__name__}: {e}")
    finally:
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
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
