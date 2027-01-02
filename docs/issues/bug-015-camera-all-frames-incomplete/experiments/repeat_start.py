"""bug-015: 8 台の取り込みの開始と停止を繰り返し、1 枚も受け取れないカメラが出るかを調べる（測定。判定はしない）。

使い方（SynchroCap を起動していないときに、リポジトリのルートで実行）:
    micromamba run -n SynchroCap python docs/issues/bug-015-camera-all-frames-incomplete/experiments/repeat_start.py LABEL 回数 [ログの段階]

- 1 回ごとに、録画と同じ手順（映像を止める → stream_setup(DEFER) → Action Scheduler → acquisition_start）で約 0.3 秒取り込む
- 映像は保存しない。トリガーの設定は始める前の値に戻す
- 出たら、予約だけ → 撮影の始め直し → 予約だけ → stream_setup のやり直し の順に試し、どれで直るかを調べる
- ドライバの診断ログは一時ファイル（環境変数 BUG015_TMP のフォルダ）に取り、終わりに調べる。0 枚が出た回と、パケットサイズの
  決まり方がふだん（9000）と違った回の分だけを残す。IC4_GENTL_GEV_PROP_INIT に driver_log.json を渡すとパケット単位になる
"""
import gc
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

LABEL, COUNT = sys.argv[1], int(sys.argv[2])
LEVEL = sys.argv[3] if len(sys.argv) > 3 else "0"  # 0 が最も詳しい。off で出さない
AGAIN = int(os.environ.get("BUG015_AGAIN", "0"))  # 予約だけをやり直す回数
FPS, LEAD_S, TAKE_S = 30, 0.3, 0.3
OUT = Path(__file__).resolve().parent / "results"
OUT.mkdir(exist_ok=True)
LOG = Path(os.environ.get("BUG015_TMP", "/tmp")) / f"{LABEL}-driver.log"
LOG.unlink(missing_ok=True)
os.environ.setdefault("GENICAM_GENTL64_PATH", "/usr/lib/x86_64-linux-gnu/gentl/tis")
if LEVEL != "off":
    os.environ["IC4_GENTL_GEV_DEBUG"] = LEVEL
    os.environ["IC4_GENTL_GEV_DEBUG_FILE"] = str(LOG)

import imagingcontrol4 as ic4

P = ic4.PropId
COUNTERS = ("StreamDeliveredFrameCount", "StreamPacketLossFrameCount", "StreamResendRequestedPackets", "StreamLostFrameCount")
TRIGGER = ("TriggerSelector", "TriggerSource", "TriggerMode")


class Listener(ic4.QueueSinkListener):
    def sink_connected(self, sink, image_type, min_buffers_required):
        return True

    def frames_queued(self, sink):
        pass


def setup(cam, defer=True):
    cam["sink"] = ic4.QueueSink(cam["listener"], accepted_pixel_formats=[ic4.PixelFormat.BayerGR8])
    option = ic4.StreamSetupOption.DEFER_ACQUISITION_START if defer else ic4.StreamSetupOption.ACQUISITION_START
    cam["g"].stream_setup(cam["sink"], setup_option=option)
    cam["sink"].alloc_and_queue_buffers(60)


def schedule(cams):
    """全台に同じ開始時刻を予約する。命令の返事が遅れて時刻を過ぎると拒まれるので、時刻を取り直す"""
    for _ in range(3):
        begin = time.time_ns()
        target = begin + int(LEAD_S * 1e9)
        try:
            for cam in cams:
                pm = cam["g"].device_property_map
                pm.set_value(P.ACTION_SCHEDULER_CANCEL, True)
                pm.set_value(P.ACTION_SCHEDULER_TIME, target)
                pm.set_value(P.ACTION_SCHEDULER_INTERVAL, round(1e6 / FPS))
                pm.set_value(P.ACTION_SCHEDULER_COMMIT, True)
            return
        except ic4.IC4Exception as e:
            print(f"SCHEDULE REFUSED {cam['serial']} elapsed_ms={(time.time_ns() - begin) / 1e6:.0f} {e}", flush=True)
    raise SystemExit("schedule refused 3 times")


def take(cams):
    """LEAD_S + TAKE_S 秒待ちながら受け取り、カメラごとの（枚数、カウンタ）を返す"""
    frames = {c["serial"]: 0 for c in cams}
    end = time.monotonic() + LEAD_S + TAKE_S
    while time.monotonic() < end:
        for cam in cams:
            while (buf := cam["sink"].try_pop_output_buffer()) is not None:
                frames[cam["serial"]] += 1
                buf.release()
        time.sleep(0.005)
    return {c["serial"]: {"frames": frames[c["serial"]],
                          "packet_size": c["g"].device_property_map.get_value_int("GevSCPSPacketSize"),
                          **{n: c["g"].driver_property_map.get_value_int(n) for n in COUNTERS}} for c in cams}


def save_incomplete(cam, path):
    """不完全なフレームも渡す設定にして、同じストリームのまま 1 枚保存する。欠けた場所を画像で見るため"""
    dp = cam["g"].driver_property_map
    try:
        dp.set_value("DropIncompleteFrames", False)
        end = time.monotonic() + 1
        while time.monotonic() < end:
            if (buf := cam["sink"].try_pop_output_buffer()) is not None:
                path.write_bytes(buf.numpy_wrap().tobytes())
                buf.release()
                return "saved"
            time.sleep(0.005)
        return "no frame"
    except ic4.IC4Exception as e:
        return f"failed: {e}"
    finally:
        dp.set_value("DropIncompleteFrames", True)


def retry(cam, how):
    """0 枚だったカメラだけ、やり直して約 0.3 秒取り込む"""
    g = cam["g"]
    if how == "schedule":  # 撮影は止めず、予約だけやり直す
        schedule([cam])
        return take([cam])[cam["serial"]]
    g.acquisition_stop()
    if how == "stream":
        g.stream_stop()
        setup(cam)
    schedule([cam])
    g.acquisition_start()
    return take([cam])[cam["serial"]]


def main():
    cams = []
    rows = open(OUT / f"{LABEL}.jsonl", "w")
    zero = 0
    windows = []
    try:
        for d in ic4.DeviceEnum.devices():
            g = ic4.Grabber()
            g.device_open(d)
            pm = g.device_property_map
            cams.append({"serial": str(d.serial), "g": g, "listener": Listener(),
                         "saved": {n: pm.get_value_str(n) for n in TRIGGER}})
        cams.sort(key=lambda c: (c["serial"][0] != "0" or c["serial"] == "09620700", c["serial"] == "09620700", c["serial"]))
        if len(cams) != 8:
            raise SystemExit(f"cameras={[c['serial'] for c in cams]}")
        for c in cams:
            pm = c["g"].device_property_map
            for n, v in zip(TRIGGER, ("FrameStart", "Action0", "On")):
                pm.set_value(n, v)
        print("SIZE", {c["serial"]: (c["g"].device_property_map.get_value_int("Width"), c["g"].device_property_map.get_value_int("Height"), c["g"].device_property_map.get_value_str("PtpStatus")) for c in cams}, flush=True)
        for i in range(1, COUNT + 1):
            begin = time.monotonic()
            wall = datetime.now()
            for c in cams:
                setup(c)
            schedule(cams)
            for c in cams:
                c["g"].acquisition_start()
            got = take(cams)
            bad = [c for c in cams if got[c["serial"]]["frames"] == 0]
            row = {"run": i, "wall": wall.isoformat(), "result": got, "bad": [c["serial"] for c in bad], "retry": {}}
            for c in bad:
                row["incomplete"] = save_incomplete(c, OUT / f"{LABEL}-run{i}-{c['serial']}.raw")
                print("INCOMPLETE", c["serial"], row["incomplete"], flush=True)
                row["retry"][c["serial"]] = [(how, retry(c, how)) for how in ("schedule", "acquisition", "schedule", "stream")]
            # 良い状態で始まった後、撮影を止めずに予約だけをやり直しても、悪くならないかを見る
            row["again"] = []
            for _ in range(AGAIN if not bad else 0):
                schedule(cams)
                more = take(cams)
                row["again"].append({s: [r["frames"], r["StreamPacketLossFrameCount"]] for s, r in more.items()})
            for c in cams:
                c["g"].acquisition_stop()
                c["g"].stream_stop()
            rows.write(json.dumps(row) + "\n")
            rows.flush()
            if bad:
                zero += 1
                print("ZERO", json.dumps({"run": i, **{s: got[s] for s in row["bad"]}, "retry": row["retry"]}), flush=True)
            windows.append((i, wall, bool(bad)))
            n = [r["frames"] for r in got.values()]
            loss = sum(r["StreamPacketLossFrameCount"] for r in got.values())
            resend = sum(r["StreamResendRequestedPackets"] for r in got.values())
            print(f"RUN {i} frames={min(n)}-{max(n)} loss={loss} resend={resend} {time.monotonic() - begin:.2f}s", flush=True)
    finally:
        rows.close()
        for c in cams:
            try:
                if c["g"].is_streaming:
                    c["g"].stream_stop()
                for n in TRIGGER:
                    c["g"].device_property_map.set_value(n, c["saved"][n])
            except ic4.IC4Exception as e:
                print("RESTORE FAILED", c["serial"], e, flush=True)
            c["g"].device_close()
        cams.clear()
        gc.collect()
    data = [json.loads(x) for x in open(OUT / f"{LABEL}.jsonl")]
    again = [(s, v) for r in data for a in r["again"] for s, v in a.items()]
    print(f"AGAIN checks={len(again)} zero={sum(v[0] == 0 for _, v in again)} loss={sum(v[1] for _, v in again)}", flush=True)
    print(f"DONE runs={COUNT} zero={zero}", flush=True)
    return windows


def scan_log(windows):
    """診断ログを回ごとに分け、サイズの決まり方がふだんと違う回と、0 枚の回を残す"""
    day = windows[0][1].strftime("%F ")
    parts = {i: [] for i, _, _ in windows}
    starts = [(w.strftime("%H:%M:%S.%f"), i) for i, w, _ in windows]
    at = 0
    with LOG.open(errors="replace") as f:
        for line in f:
            t = line[1:16]
            while at + 1 < len(starts) and t >= starts[at + 1][0]:
                at += 1
            parts[starts[at][1]].append(line)
    odd = 0
    for i, _, zero in windows:
        text = parts[i]
        sizes = [int(m) for line in text if "Opening Stream" in line for m in re.findall(r"max_pckt_size=(\d+)", line)]
        tests = sum("testing packet size" in line for line in text)
        strange = not zero and (any(x != 9000 for x in sizes))
        if zero or strange:
            odd += strange
            keep = text if zero else [x for x in text if "GVSP" not in x]
            (OUT / f"{LABEL}-run{i}-driver.log").write_text("".join(keep))
            print(f"{'ZERO-LOG' if zero else 'ODD'} {day}run={i} sizes={sizes} tests={tests}", flush=True)
    print(f"SCAN odd={odd}", flush=True)
    LOG.unlink()


with ic4.Library.init_context():
    found = main()
if LEVEL != "off":
    scan_log(found)
