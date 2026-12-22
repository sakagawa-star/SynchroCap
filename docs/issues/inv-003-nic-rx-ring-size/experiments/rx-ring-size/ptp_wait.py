import time, datetime, imagingcontrol4 as ic4
with ic4.Library.init_context():
    gs = []
    for d in ic4.DeviceEnum.devices():
        g = ic4.Grabber(); g.device_open(d); gs.append((d.serial, g))
    try:
        for _ in range(60):
            st = {}
            for s, g in gs:
                try: st[s] = g.device_property_map.get_value_str("PtpStatus")
                except Exception as e: st[s] = f"ERR {type(e).__name__}"
            print(datetime.datetime.now().strftime("%T"), " ".join(f"{s}={v}" for s, v in st.items()), flush=True)
            if len(st) == 8 and all(v == "Slave" for v in st.values()):
                print("ALL SLAVE", flush=True); break
            time.sleep(10)
    finally:
        for _, g in gs: g.device_close()
