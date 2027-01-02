"""bug-018 実験B: 1 台だけ時計をずらし、確認の処理がそのカメラだけを見つけるかを調べる（criteria.md 5 章）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-018-unsynchronized-recording-start/experiments/common-start/run_b.py

- 録画はしない。対象のカメラの PtpEnable を False にし、TimestampReset を実行する。最後に必ず PtpEnable を True に戻す
"""
import gc
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import clock_check
import imagingcontrol4 as ic4

TARGET, CAMERAS, DRIFT_S, RECOVER_S = "05520126", 8, 20, 120


def status(pm) -> str:
    return pm.get_value_str(ic4.PropId.PTP_STATUS)


def all_ok(result: dict) -> bool:
    return all(r[2] == "OK" for r in result.values())


def run(maps: dict) -> None:
    pm = maps[TARGET]
    first = clock_check.check_all(maps)
    clock_check.show("B1-before", first)
    states = {s: status(m) for s, m in maps.items()}
    b1 = all_ok(first) and set(states.values()) == {"Slave"}
    print("RESULT B1", "PASS" if b1 else "FAIL", states, flush=True)
    if not b1:
        return
    try:
        pm.set_value(ic4.PropId.PTP_ENABLE, False)
        t0 = time.monotonic()
        while (elapsed := time.monotonic() - t0) < DRIFT_S:
            offset, error = clock_check.measure(pm)
            print(f"DRIFT {elapsed:5.1f}s {status(pm)} offset_ms={offset / 1e6:+.4f} error_ms={error / 1e6:.4f}", flush=True)
            time.sleep(2)
        before = time.time_ns()
        pm.set_value(ic4.PropId.TIMESTAMP_RESET, True)
        after = time.time_ns()
        shifted = clock_check.check_all(maps)
        clock_check.show("B2-shifted", shifted)
        offset, error, v = shifted[TARGET]
        others = {s: r for s, r in shifted.items() if s != TARGET}
        moved = offset < -3600 * 10**9
        if not moved:
            print("RESULT B2 NOT-EXECUTABLE: TimestampReset で時計が変わらない", flush=True)
            return
        print("RESULT B2", "PASS" if v == "OFF" and all_ok(others) else "FAIL", flush=True)
        # リセットした瞬間の PC の時刻の分だけ、ずれているはず
        gap = offset + (before + after) // 2
        allowed = error + (after - before + 1) // 2
        print(f"RESULT B3 {'PASS' if abs(gap) <= allowed + 100_000 and allowed <= 1_000_000 else 'FAIL'} "
              f"gap_ms={gap / 1e6:+.4f} allowed_ms={allowed / 1e6:.4f}", flush=True)
    finally:
        pm.set_value(ic4.PropId.PTP_ENABLE, True)
        t0 = time.monotonic()
        recovered = None
        while time.monotonic() - t0 < RECOVER_S:
            offset, error = clock_check.measure(pm)
            s, v = status(pm), clock_check.verdict(offset, error)
            elapsed = time.monotonic() - t0
            print(f"RECOVER {elapsed:5.1f}s {s} offset_ms={offset / 1e6:+.4f} error_ms={error / 1e6:.4f} {v}", flush=True)
            if s == "Slave" and v == "OK":
                recovered = elapsed
                break
            time.sleep(1)
        last = clock_check.check_all(maps)
        clock_check.show("B4-restored", last)
        states = {s: status(m) for s, m in maps.items()}
        total = time.monotonic() - t0
        ok = recovered is not None and total <= RECOVER_S and all_ok(last) and set(states.values()) == {"Slave"}
        print("RESULT B4", "PASS" if ok else "FAIL", f"recovered={recovered} total={total:.1f}", states, flush=True)


with ic4.Library.init_context():
    grabbers = []
    try:
        for d in ic4.DeviceEnum.devices():
            g = ic4.Grabber()
            g.device_open(d)
            grabbers.append(g)
        maps = {str(g.device_info.serial): g.device_property_map for g in grabbers}
        if len(maps) != CAMERAS or TARGET not in maps:
            raise SystemExit(f"cameras={sorted(maps)}")
        run(maps)
    finally:
        maps = None
        for g in grabbers:
            g.device_close()
        g = d = None
        grabbers.clear()
        gc.collect()
