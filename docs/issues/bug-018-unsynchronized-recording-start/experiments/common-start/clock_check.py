"""bug-018 実験: カメラ 1 台ずつ、時計が PC と合っているかを調べる（criteria.md 3 章）。"""
import time

import imagingcontrol4 as ic4

LIMIT_NS = 1_000_000  # 合格の上限 1 ms
REPEAT = 5


def measure(pm) -> tuple[int, int]:
    """REPEAT 回測り、往復が最も短い回の（ずれ、誤差の最大）を ns で返す。ずれ = カメラの時刻 − PC の時刻"""
    best = None
    for _ in range(REPEAT):
        before = time.time_ns()
        pm.set_value(ic4.PropId.TIMESTAMP_LATCH, True)
        after = time.time_ns()
        camera = pm.get_value_int(ic4.PropId.TIMESTAMP_LATCH_VALUE)
        if best is None or after - before < best[1] - best[0]:
            best = (before, after, camera)
    before, after, camera = best
    return camera - (before + after) // 2, (after - before + 1) // 2


def verdict(offset_ns: int, error_ns: int) -> str:
    if abs(offset_ns) + error_ns <= LIMIT_NS:
        return "OK"
    if abs(offset_ns) - error_ns > LIMIT_NS:
        return "OFF"  # 確かに 1 ms を超えてずれている
    return "UNKNOWN"  # 往復が長く、判断できない


def check_all(maps: dict) -> dict:
    """{serial: property map} を調べ、{serial: (ずれ, 誤差, 判定)} を返す"""
    result = {}
    for serial, pm in maps.items():
        offset, error = measure(pm)
        result[serial] = (offset, error, verdict(offset, error))
    return result


def show(label: str, result: dict) -> None:
    for serial, (offset, error, v) in sorted(result.items()):
        print(f"CHECK {label} {serial} offset_ms={offset / 1e6:+.4f} error_ms={error / 1e6:.4f} {v}", flush=True)
