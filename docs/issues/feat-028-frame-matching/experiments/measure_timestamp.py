"""feat-028: 撮影時刻と露光時間の関係、画像が届くまでの時間を測る（測定。判定はしない）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/feat-028-frame-matching/experiments/measure_timestamp.py [間隔 µs 露光 ms ...]

- 引数なし: 8 台を今の設定で測り、2 台を露光 5・10・15 ms で測る（30 fps）
- 引数あり: 2 台だけを、指定の間隔と露光で測る
- TARGETS の 2 台の露光時間を一時的に変える。例外が出ても、最後に必ず元の値に戻し、読み直して表示する
- phase = 撮影時刻 − 予約した開始時刻 − コマ番号 × 間隔。arrival = PC が受け取った時刻 − 撮影時刻
"""
import gc
import os
import sys
import time

os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
import imagingcontrol4 as ic4

P = ic4.PropId
TARGETS = ("05520125", "41520554")
INTERVAL_US = int(sys.argv[1]) if len(sys.argv) > 1 else 33333
EXPOSURES = [float(x) * 1000 for x in sys.argv[2:]] or [5000.0, 10000.0, 15000.0]
IV = INTERVAL_US * 1000


class Listener(ic4.QueueSinkListener):
    def sink_connected(self, *a):
        return True

    def frames_queued(self, sink):
        pass


def record(cams, seconds):
    for c in cams.values():
        c["sink"] = ic4.QueueSink(c["listener"], accepted_pixel_formats=[ic4.PixelFormat.BayerGR8])
        c["g"].stream_setup(c["sink"], setup_option=ic4.StreamSetupOption.DEFER_ACQUISITION_START)
        c["sink"].alloc_and_queue_buffers(200)
    target = time.time_ns() + 1_500_000_000
    for c in cams.values():
        pm = c["pm"]
        pm.set_value(P.TRIGGER_SELECTOR, "FrameStart")
        pm.set_value(P.TRIGGER_SOURCE, "Action0")
        pm.set_value(P.TRIGGER_MODE, "On")
        pm.set_value(P.ACTION_SCHEDULER_CANCEL, True)
        pm.set_value(P.ACTION_SCHEDULER_TIME, target)
        pm.set_value(P.ACTION_SCHEDULER_INTERVAL, INTERVAL_US)
        pm.set_value(P.ACTION_SCHEDULER_COMMIT, True)
        c["g"].acquisition_start()
    got = {s: [] for s in cams}
    end = time.time_ns() + int((seconds + 1.5) * 1e9)
    while time.time_ns() < end:
        for s, c in cams.items():
            while (b := c["sink"].try_pop_output_buffer()) is not None:
                got[s].append((b.meta_data.device_timestamp_ns, time.time_ns()))
                b.release()
        time.sleep(0.0005)
    for c in cams.values():
        c["g"].acquisition_stop()
        c["g"].stream_stop()
    return target, got


def report(name, cams, target, got):
    print(f"## {name}", flush=True)
    for s in sorted(got):
        if not got[s]:
            print(f"{s} no frames")
            continue
        phase = [(t - target) - i * IV for i, (t, _) in enumerate(got[s])]
        arrival = sorted((a - t) / 1e6 for t, a in got[s])
        print(f"{s} exposure_us={cams[s]['pm'].get_value_float(P.EXPOSURE_TIME):.0f} n={len(phase)} "
              f"phase_ms={min(phase) / 1e6:.4f}..{max(phase) / 1e6:.4f} "
              f"arrival_ms median={arrival[len(arrival) // 2]:.2f} min={arrival[0]:.2f} max={arrival[-1]:.2f}", flush=True)


def main():
    cams = {}
    for d in ic4.DeviceEnum.devices():
        g = ic4.Grabber()
        g.device_open(d)
        cams[d.serial] = {"g": g, "pm": g.device_property_map, "listener": Listener()}
    original = {s: cams[s]["pm"].get_value_float(P.EXPOSURE_TIME) for s in TARGETS}
    try:
        if len(sys.argv) == 1:
            report("変更なし、8 台", cams, *record(cams, 5))
        pair = {s: cams[s] for s in TARGETS}
        for exposure in EXPOSURES:
            for c in pair.values():
                c["pm"].set_value(P.EXPOSURE_TIME, exposure)
            report(f"間隔 {INTERVAL_US} us、露光 {exposure / 1000:g} ms", pair, *record(pair, 1))
    finally:
        for s, value in original.items():
            cams[s]["pm"].set_value(P.EXPOSURE_TIME, value)
            print(f"restored {s} {value:.1f} -> {cams[s]['pm'].get_value_float(P.EXPOSURE_TIME):.1f}", flush=True)
        for c in cams.values():
            if c["g"].is_streaming:
                c["g"].stream_stop()
            c["g"].device_close()
        c = d = g = pair = None
        cams.clear()
        gc.collect()


with ic4.Library.init_context():
    main()
