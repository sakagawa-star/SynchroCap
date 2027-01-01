# カメラ 8 台の BalanceWhiteAuto と GainAuto を Off にする（criteria.md 3 章）。--dry では設定を変えずに値を読む
# （ホワイトバランスの比を読むため、BalanceRatioSelector を切り替えて元に戻す）。
# ゲインとホワイトバランスの値は書かない（Off にした時点の値で固定される）。8 台とも条件どおりなら終了コード 0
import sys, imagingcontrol4 as ic4
SERIALS = {"05520125", "05520126", "05520128", "05520129", "09620700", "41520554", "41520556", "41520557"}
dry = "--dry" in sys.argv
ok = set()
with ic4.Library.init_context():
    for dev in sorted(ic4.DeviceEnum.devices(), key=lambda d: d.serial):
        if dev.serial not in SERIALS: print(dev.serial, "対象外"); continue
        g = ic4.Grabber()
        try:
            g.device_open(dev); pm = g.device_property_map; out = []; good = True
            for n in ("BalanceWhiteAuto", "GainAuto"):
                before = pm.get_value_str(n)
                if not dry and before != "Off": pm.set_value(n, "Off")
                now = pm.get_value_str(n); good &= now == "Off"; out.append(f"{n}: {before} -> {now}")
            out.append(f"Gain {pm.get_value_float('Gain'):.3f}")
            sel = pm.get_value_str("BalanceRatioSelector")
            for c in ("Red", "Green", "Blue"):  # 読む色を選ぶだけで、比の値は書かない
                pm.set_value("BalanceRatioSelector", c); out.append(f"WB_{c} {pm.get_value_float('BalanceRatio'):.4f}")
            pm.set_value("BalanceRatioSelector", sel)
            for n in ("Width", "Height"): out.append(f"{n} {pm.get_value_int(n)}")
            out.append(f"AcquisitionFrameRate {pm.get_value_float('AcquisitionFrameRate')}")
            for n in ("ExposureAuto", "TriggerMode", "PtpStatus"): out.append(f"{n} {pm.get_value_str(n)}")
            print(dev.serial, " / ".join(out), flush=True)
            if good: ok.add(dev.serial)
        except Exception as e:
            print(dev.serial, "FAILED", type(e).__name__, e, flush=True)
        finally:
            if g.is_device_valid: g.device_close()
print("Off を確認", len(ok), "/ 8"); sys.exit(0 if ok == SERIALS else 1)
