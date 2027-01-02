"""bug-015: 試し撮り → 予約の取り消し → 同じ撮影のまま本番の予約、の順で、次を測る（測定。判定はしない）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-015-camera-all-frames-incomplete/experiments/test_shot_then_start.py 回数

- 取り消しの後に届くフレームの枚数と、最後に届くまでの時間
- 本番の 1 枚目のフレーム番号（試し撮りの最後の番号 + 1 になるか）と、1 枚目の時刻 − 開始時刻
"""
import gc
import os
import sys
import time

os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
import imagingcontrol4 as ic4

P = ic4.PropId
COUNT = int(sys.argv[1])


class Listener(ic4.QueueSinkListener):
    def sink_connected(self, *a):
        return True

    def frames_queued(self, sink):
        pass


def pop(cams, seconds):
    """seconds 秒間に届いた（フレーム番号, 時刻, 届いた時の単調時計）をカメラごとに返す"""
    got = {s: [] for s in cams}
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for s, c in cams.items():
            while (b := c["sink"].try_pop_output_buffer()) is not None:
                got[s].append((b.meta_data.device_frame_number, b.meta_data.device_timestamp_ns, time.monotonic()))
                b.release()
        time.sleep(0.001)
    return got


def schedule(pm, target):
    pm.set_value(P.ACTION_SCHEDULER_CANCEL, True)
    pm.set_value(P.ACTION_SCHEDULER_TIME, target)
    pm.set_value(P.ACTION_SCHEDULER_INTERVAL, 33333)
    pm.set_value(P.ACTION_SCHEDULER_COMMIT, True)


def main():
    cams = {}
    for d in ic4.DeviceEnum.devices():
        g = ic4.Grabber()
        g.device_open(d)
        cams[d.serial] = {"g": g, "pm": g.device_property_map, "listener": Listener()}
    try:
        for i in range(1, COUNT + 1):
            for c in cams.values():
                c["sink"] = ic4.QueueSink(c["listener"], accepted_pixel_formats=[ic4.PixelFormat.BayerGR8])
                c["g"].stream_setup(c["sink"], setup_option=ic4.StreamSetupOption.DEFER_ACQUISITION_START)
                c["sink"].alloc_and_queue_buffers(100)
            for c in cams.values():
                schedule(c["pm"], time.time_ns() + 1_000_000_000)
                c["g"].acquisition_start()
            test = pop(cams, 1.3)
            for c in cams.values():
                c["pm"].set_value(P.ACTION_SCHEDULER_CANCEL, True)
            canceled = time.monotonic()
            late = pop(cams, 1.0)
            target = time.time_ns() + 1_000_000_000
            for c in cams.values():
                schedule(c["pm"], target)
            real = pop(cams, 1.5)
            lines = []
            for s in sorted(cams):
                last = (test[s] + late[s])[-1][0] if test[s] + late[s] else None
                lines.append((s, len(test[s]), len(late[s]), round(max((x[2] - canceled for x in late[s]), default=0) * 1000, 1),
                              last, real[s][0][0] if real[s] else None, len(real[s]),
                              round((real[s][0][1] - target) / 1e6, 4) if real[s] else None))
            ok = sum(x[4] is not None and x[5] == x[4] + 1 for x in lines)
            print(f"RUN {i} late_frames={sum(x[2] for x in lines)} late_max_ms={max(x[3] for x in lines)} number_continues={ok}/8 "
                  f"first_minus_target_ms={min(x[7] for x in lines if x[7] is not None)}..{max(x[7] for x in lines if x[7] is not None)} "
                  f"test={sorted({x[1] for x in lines})} real={sorted({x[6] for x in lines})} zero={[x[0] for x in lines if not x[1]]}", flush=True)
            for c in cams.values():
                c["g"].acquisition_stop()
                c["g"].stream_stop()
    finally:
        for c in cams.values():
            if c["g"].is_streaming:
                c["g"].stream_stop()
            c["g"].device_close()
        c = d = g = None
        cams.clear()
        gc.collect()


with ic4.Library.init_context():
    main()
