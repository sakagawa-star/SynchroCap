# カメラ 8 台を 1920x1200・FPS 50・露光 10 ms にし、録画と同じ Action Scheduler（33333 us）で撮れる間隔を測る。映像は保存しない。
# 使い方: trig_check.py <結果.json>
#   1 回目: 設定を書き、スケジュールして約 10 秒撮る。2 回目: いったん閉じて開き直し、スケジュールし直さずに約 10 秒撮る
#   （SynchroCap のプレビューと同じ開き方。トリガーが 30 fps で続いていることの確認）
# 終わった後も TriggerMode On とスケジュールを残す。終了コード 0 = 2 回とも合格
import json, os, sys, time, imagingcontrol4 as ic4
SAVED = json.load(open(os.path.expanduser("~/.local/share/synchroCap/camera_settings.json")))
SERIALS = ["05520125", "05520126", "05520128", "05520129", "41520554", "41520556", "41520557", "09620700"]
WANT = [("TriggerMode", "Off"), ("PixelFormat", "BayerGR8"), ("Width", 1920), ("Height", 1200), ("ExposureAuto", "Off"),
        ("ExposureTime", 10000.0), ("AcquisitionFrameRate", 50.0), ("GainAuto", "Off"), ("BalanceWhiteAuto", "Off")]
SEC, INTERVAL_US = 10, 33333

class L(ic4.QueueSinkListener):
    def __init__(self): self.t = []
    def sink_connected(self, sink, image_type, min_buffers_required): sink.alloc_and_queue_buffers(60); return True
    def frames_queued(self, sink):
        b = sink.try_pop_output_buffer()
        while b is not None:
            m = b.meta_data; self.t.append((m.device_frame_number, m.device_timestamp_ns)); b.release()
            b = sink.try_pop_output_buffer()

def get(pm, n, v): return pm.get_value_str(n) if isinstance(v, str) else pm.get_value_int(n) if isinstance(v, int) else pm.get_value_float(n)

def run(devs, first, out):
    gs = []; ok = True
    try:
        for s in SERIALS:
            g = ic4.Grabber(); g.device_open(devs[s]); gs.append((s, g, L())); pm = g.device_property_map
            if pm.get_value_str("PtpStatus") != "Slave": raise RuntimeError(f"{s} が Slave ではない")
            if first:
                pm.try_set_value("ActionSchedulerCancel", True); before = {}
                for n, v in WANT:
                    before[n] = get(pm, n, v); pm.set_value(n, v); r = get(pm, n, v)
                    if r != v: raise RuntimeError(f"{s} {n} が {r}（書いた値 {v}）")
                out["before"][s] = before
                # ゲインと色の比は書かず、保存値と同じことだけを確かめる（違えば測らずに終わる）
                v = {"Gain": pm.get_value_float("Gain")}; w = {"Gain": SAVED[s]["gain"]}; sel = pm.get_value_str("BalanceRatioSelector")
                for c in ("Red", "Green", "Blue"):
                    pm.set_value("BalanceRatioSelector", c); v[c] = pm.get_value_float("BalanceRatio"); w[c] = SAVED[s]["balance_ratio"][c.lower()]
                pm.set_value("BalanceRatioSelector", sel); out["image"][s] = v; print(s, v, flush=True)
                if any(abs(v[k] - w[k]) >= 0.01 for k in v): raise RuntimeError(f"{s} のゲインか色が保存値 {w} と違う")
                pm.set_value("TriggerSelector", "FrameStart"); pm.set_value("TriggerSource", "Action0"); pm.set_value("TriggerMode", "On")
        sinks = [ic4.QueueSink(l, [ic4.PixelFormat.BayerGR8]) for _, _, l in gs]
        for (s, g, l), k in zip(gs, sinks): g.stream_setup(k, setup_option=ic4.StreamSetupOption.ACQUISITION_START)
        if first:
            pm = gs[0][1].device_property_map; pm.set_value("TimestampLatch", True)
            t0 = int(pm.get_value_float(ic4.PropId.TIMESTAMP_LATCH_VALUE)) + 3_000_000_000  # 8 台は PTP で同じ時刻
            for s, g, _ in gs:
                pm = g.device_property_map
                pm.set_value("ActionSchedulerTime", t0); pm.set_value("ActionSchedulerInterval", INTERVAL_US); pm.set_value("ActionSchedulerCommit", True)
            time.sleep(3)
        time.sleep(SEC)
        for s, g, _ in gs: g.acquisition_stop()
        for s, g, l in gs:
            st = g.stream_statistics; g.stream_stop(); ts = [t for _, t in l.t]
            d = [(b - a) / 1e6 for a, b in zip(ts, ts[1:])]; bad = sum(abs(x - 33.333) > 0.1 for x in d)
            jump = sum(b[0] - a[0] != 1 for a, b in zip(l.t, l.t[1:]))  # 番号の飛び。0 のまま間隔だけ延びれば、カメラがトリガーを落としている
            good = len(ts) >= 280 and bad == 0; ok &= good
            r = dict(frames=len(ts), min_ms=min(d, default=None), max_ms=max(d, default=None), bad=bad, number_jumps=jump, first_ns=ts[0] if ts else None,
                     stats={a: getattr(st, a) for a in dir(st) if not a.startswith("_") and isinstance(getattr(st, a), int)})
            out["runs"][-1][s] = r; print(s, "OK" if good else "NG", r["frames"], "枚 間隔", r["min_ms"], "〜", r["max_ms"], "ms 異常", bad, "番号の飛び", jump, r["stats"], flush=True)
    finally:
        for s, g, _ in gs:
            try:
                if g.is_streaming: g.stream_stop()
            finally: g.device_close()
    return ok

out = {"start": time.time(), "before": {}, "image": {}, "runs": []}; ok = True
f = open(sys.argv[1], "x")
with ic4.Library.init_context():
    devs = {d.serial: d for d in ic4.DeviceEnum.devices()}
    try:
        for i in (True, False):
            print("1 回目（設定してスケジュール）" if i else "2 回目（開き直しただけ）", flush=True); out["runs"].append({})
            if not run(devs, i, out): ok = False; break
    except Exception as e: ok = False; out["error"] = f"{type(e).__name__}: {e}"; print("FAILED", out["error"])
    devs.clear()
out["ok"] = ok; out["end"] = time.time(); json.dump(out, f, ensure_ascii=False, indent=1); f.close()
print("合格" if ok else "不合格"); sys.exit(0 if ok else 1)
