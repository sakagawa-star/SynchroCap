# カメラを開かずに、カメラ用の常駐プログラム（ic4-gentl-gev-service）が覚えている状態を読む
import imagingcontrol4 as ic4
with ic4.Library.init_context():
    for i in ic4.DeviceEnum.interfaces():
        if not i.devices: continue
        m = i.property_map; sel = m.find_integer("DeviceSelector")
        for k, d in enumerate(i.devices):
            sel.value = k
            print(d.serial, *[m.get_value_str(n) for n in ("GevDeviceIPAddress", "DeviceAccessStatus", "DeviceReachableStatus")], flush=True)
