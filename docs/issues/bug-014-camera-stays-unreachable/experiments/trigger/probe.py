# リンク断の前後で、8 台の到達の状態を 1 秒ごとに読む。モード B では、リンク断の始まりの 0.76 秒後に 05520125 を開こうとする
# 使い方: probe.py {A|B|wait}    時刻は開始からの秒（time.monotonic）。1 行 1 レコードの JSON を出す
import json, os, sys, threading, time
import imagingcontrol4 as ic4

MODE, TARGET, N, DELAY, T0 = sys.argv[1], "05520125", 8, 0.76, time.monotonic()
lock = threading.Lock(); down = threading.Event(); up = threading.Event(); stop = threading.Event()
t_link = {}

def now() -> float:
    return time.monotonic() - T0

def out(ev: str, **kw) -> None:
    with lock:
        print(json.dumps({"ev": ev, **{k: round(v, 3) if isinstance(v, float) else v for k, v in kw.items()}}, ensure_ascii=False), flush=True)

def carrier() -> bool:
    try:
        return open("/sys/class/net/enp7s0/carrier").read().strip() == "1"
    except OSError:
        return False  # NIC が閉じている間は読めない

def watch() -> None:
    """リンクだけを 5 ms ごとに見る（状態の読み取りとは別のスレッド）"""
    last = True
    while not stop.is_set():
        c = carrier(); t = now()
        if c != last:
            last = c; out("link_up" if c else "link_down", t=t)
            if not c and not down.is_set(): t_link["down"] = t; down.set()
            elif c and down.is_set() and not up.is_set(): t_link["up"] = t; up.set()
        time.sleep(0.005)

def status() -> dict:
    r = {}
    for i in ic4.DeviceEnum.interfaces():
        ds = i.devices
        if not ds:
            continue
        m = i.property_map; sel = m.find_integer("DeviceSelector")
        for k, d in enumerate(ds):
            try:
                sel.value = k; r[d.serial] = m.get_value_str("DeviceReachableStatus")
            except ic4.IC4Exception as e:
                r[d.serial] = f"ERR {e.code}"
    return r

def all_ok(s: dict) -> bool:
    return len(s) == N and all(v == "Reachable" for v in s.values())

def try_open() -> None:
    if not down.wait(20):
        return
    dev = next((d for d in ic4.DeviceEnum.devices() if d.serial == TARGET), None)
    if dev is None:
        out("open_none", t=now()); return
    g = ic4.Grabber(); time.sleep(max(0.0, t_link["down"] + DELAY - now()))
    c = carrier(); b = now()
    try:
        g.device_open(dev); r = "開けた"
    except ic4.IC4Exception as e:
        r = f"{e.code} {e}"
    out("open", begin=b, end=now(), carrier=c, result=r)
    if g.is_device_valid: g.device_close()

def sample() -> None:
    """1 秒の刻みごとに 1 回だけ読む。遅れた刻みは飛ばし、追いつくための読み取りはしない"""
    k = int(now()) + 1
    while not stop.is_set():
        time.sleep(max(0.0, k - now()))
        b = now(); s = status(); out("status", begin=b, end=now(), status=s)
        k = max(k, int(now())) + 1

with ic4.Library.init_context():
    if MODE == "wait":
        while now() < 30:
            s = status()
            if all_ok(s):
                out("ready", t=now()); sys.exit(0)
            time.sleep(0.2)
        out("not_ready", status=s); sys.exit(1)
    s = status(); out("before", status=s, carrier=carrier())
    if not (all_ok(s) and carrier()): sys.exit(1)
    T = [threading.Thread(target=f, daemon=True) for f in ([watch, sample] + ([try_open] if MODE == "B" else []))]
    for t in T: t.start()
    time.sleep(1.1)
    rc = 1
    if down.is_set():
        out("early_link_down")
    else:
        print("READY", flush=True)
        if not down.wait(20): out("no_link_down")
        elif not up.wait(30): out("no_link_up")
        else:
            time.sleep(31); rc = 0
    stop.set()
    for t in T: t.join(timeout=10)
    if any(t.is_alive() for t in T):  # SDK の呼び出しが戻らない。SDK の終了処理をせずに異常終了する
        out("stuck"); os._exit(2)
    out("end", ok=rc == 0)
    sys.exit(rc)
