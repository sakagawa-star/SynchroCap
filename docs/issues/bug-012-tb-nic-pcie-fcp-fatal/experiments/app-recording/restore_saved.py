# カメラ 8 台を SynchroCap の保存値（~/.local/share/synchroCap/camera_settings.json）に戻す。--dry では比べるだけ
# （色の比を読むため BalanceRatioSelector は切り替えて元に戻す）。保存値の AWB「Once」は調整をやり直さず、Off にして保存済みの比を書く
import json, os, sys, imagingcontrol4 as ic4
S = json.load(open(os.path.expanduser("~/.local/share/synchroCap/camera_settings.json")))
SERIALS = ["05520125", "05520126", "05520128", "05520129", "41520554", "41520556", "41520557", "09620700"]
dry = "--dry" in sys.argv; ok = 0
with ic4.Library.init_context():
    devs = {d.serial: d for d in ic4.DeviceEnum.devices()}
    for s in SERIALS:
        g = ic4.Grabber(); r = S[s]; out = []; good = True
        try:
            g.device_open(devs[s]); pm = g.device_property_map
            want = [("TriggerMode", "Off"), ("PixelFormat", "BayerGR8"), ("Width", r["resolution"]["width"]), ("Height", r["resolution"]["height"]),
                    ("ExposureAuto", r["exposure_auto"]), ("ExposureTime", r["exposure_time"]), ("AcquisitionFrameRate", r["frame_rate"]),
                    ("GainAuto", r["gain_auto"]), ("Gain", r["gain"]), ("BalanceWhiteAuto", "Off")]
            get = lambda n, v: pm.get_value_str(n) if isinstance(v, str) else pm.get_value_int(n) if isinstance(v, int) else pm.get_value_float(n)
            def one(label, n, v):
                global good
                b = get(n, v)
                if not dry and b != v: pm.set_value(n, v)
                a = get(n, v); same = a == v if isinstance(v, (str, int)) else abs(a - v) < 0.01
                good &= same; out.append(f"{label} {b}->{a}" + ("" if same else f"(保存値 {v})"))
            for n, v in want: one(n, n, v)
            sel = pm.get_value_str("BalanceRatioSelector")
            for c in ("Red", "Green", "Blue"):
                pm.set_value("BalanceRatioSelector", c); one("WB_" + c, "BalanceRatio", float(r["balance_ratio"][c.lower()]))
            pm.set_value("BalanceRatioSelector", sel)
            out.append("Ptp " + pm.get_value_str("PtpStatus")); ok += good
            print(s, "OK" if good else "違いあり", " / ".join(out), flush=True)
        except Exception as e:
            print(s, "FAILED", type(e).__name__, e, " / ".join(out), flush=True)
        finally:
            if g.is_device_valid: g.device_close()
print("保存値どおり", ok, "/ 8"); sys.exit(0 if ok == 8 else 1)
