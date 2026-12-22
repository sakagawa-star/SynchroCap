# 1-3-8184-try1.json の original の値に 8 台を戻す（settings_touched の逆順）。--dry で読むだけ
import json, sys, imagingcontrol4 as ic4
d = json.load(open(sys.argv[1])); dry = "--dry" in sys.argv
want = {c["serial"]: c for c in d["cameras"]}
def rd(pm, name, v):
    return pm.get_value_str(name) if isinstance(v, str) else (pm.get_value_int(name) if isinstance(v, int) else pm.get_value_float(name))
with ic4.Library.init_context():
    devs = ic4.DeviceEnum.devices(); print("devices", len(devs))
    for dev in devs:
        c = want.get(dev.serial)
        if c is None: print(dev.serial, "not in json"); continue
        g = ic4.Grabber(); g.device_open(dev); pm = g.device_property_map
        print(dev.serial, "PtpStatus", pm.get_value_str("PtpStatus"), "PacketSize", pm.get_value_int("GevSCPSPacketSize"))
        for name in reversed(c["settings_touched"]):
            v = c["original"][name]
            try:
                before = rd(pm, name, v)
                if not dry:
                    pm.set_value(name, v if isinstance(v, (str, int)) else float(v))
                print(f"  {name}: now={before} orig={v}" + ("" if dry else f" -> read={rd(pm, name, v)}"), flush=True)
            except Exception as e:
                print(f"  {name}: FAILED orig={v} {type(e).__name__} {e}", flush=True)
        g.device_close()
