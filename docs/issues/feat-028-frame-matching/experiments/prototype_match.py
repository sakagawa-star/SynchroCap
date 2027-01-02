"""8 台分の偽の映像を、撮影時刻で突き合わせてから MP4 に書く試作。使い方: match.py fps 秒数"""
import collections, random, subprocess, sys, threading, time, queue
import numpy as np
FPS, SEC = int(sys.argv[1]), int(sys.argv[2]); OUT = sys.argv[3]
CAMS, W, H, N, WAIT = 8, 1920, 1080, FPS*SEC, 1.0
IV = round(1e6/FPS)*1000
random.seed(1)
drop = [set() for _ in range(CAMS)]
for c in (1, 4, 6):
    for _ in range(4):
        a = random.randrange(20, N-20); drop[c] |= set(range(a, a+random.randint(1, 3)))
dead_from = N//2; drop[7] |= set(range(dead_from, dead_from+FPS*2))   # 8 台目は 2 秒間まったく届かない
base = np.random.default_rng(0).integers(60, 120, (H//8, W//8), np.uint8).repeat(8,0).repeat(8,1)
def image(i):
    a = base.copy(); a[:64, :1024] = np.repeat([[255 if i >> b & 1 else 0 for b in range(16)]], 64, 1).astype(np.uint8); return a
heads = [collections.deque() for _ in range(CAMS)]; cv = threading.Condition()
t0 = time.monotonic()+0.5
def camera(c):
    rng = random.Random(c)
    for i in range(N):
        due = t0 + i*IV/1e9 + rng.uniform(0, .02)     # 届く時刻は 0〜20 ms ばらつく
        time.sleep(max(0, due-time.monotonic()))
        if i in drop[c]: continue
        with cv: heads[c].append((i*IV + rng.randint(-200, 200), i, time.monotonic())); cv.notify()
procs = [subprocess.Popen(["ffmpeg","-y","-hide_banner","-nostats","-loglevel","error","-f","rawvideo","-pix_fmt","bayer_grbg8","-s",f"{W}x{H}","-framerate",str(FPS),"-i","-","-vf","format=yuv420p","-c:v","hevc_nvenc","-b:v","2200k","-maxrate","2200k","-bufsize","4400k","-preset","p4",f"{OUT}/m{c}.mp4"], stdin=subprocess.PIPE) for c in range(CAMS)]
qs = [queue.Queue(maxsize=300) for _ in range(CAMS)]; depth = [0]
def writer(c):
    last = None
    while (x := qs[c].get()) is not None:
        last = last if x == -1 else image(x).tobytes()
        procs[c].stdin.write(last); procs[c].stdin.flush()
    procs[c].stdin.close(); procs[c].wait()
ths = [threading.Thread(target=camera, args=(c,)) for c in range(CAMS)] + [threading.Thread(target=writer, args=(c,)) for c in range(CAMS)]
for t in ths: t.start()
cpu = filled = 0; waits = []; held = 0
for k in range(N):
    first = None
    while True:
        with cv:
            b = time.thread_time(); now = time.monotonic()
            have = [bool(h) for h in heads]
            ref = min((h[0][0] for h in heads if h), default=None)
            ready = ref is not None and (all(have) or now - min(h[0][2] for h in heads if h) > WAIT)
            if ready:
                held = max(held, max(map(len, heads)))
                row = [h.popleft() if h and h[0][0]-ref < IV/2 else None for h in heads]
            cpu += time.thread_time()-b
            if ready: break
            if now > t0+SEC+3: row = None; break
            cv.wait(.05)
    if row is None: print("STOP at", k); break
    waits.append(time.monotonic()-t0-k*IV/1e9)
    for c, r in enumerate(row):
        filled += r is None; qs[c].put(-1 if r is None else r[1])
    depth[0] = max(depth[0], max(q.qsize() for q in qs))
for q in qs: q.put(None)
for t in ths: t.join()
print(f"{FPS}fps {SEC}s: match cpu {cpu/N*1e6:.0f} us/group, filled {filled} (dropped {sum(map(len,drop))}), write delay median {sorted(waits)[len(waits)//2]*1e3:.0f} ms max {max(waits)*1e3:.0f} ms, held max {held}, writer queue max {depth[0]}, finish {time.monotonic()-t0-SEC:+.2f}s")
def verify(c, res):
    d = subprocess.run(["ffmpeg","-v","error","-i",f"{OUT}/m{c}.mp4","-vf","crop=1024:64:0:0,scale=16:1:flags=area,format=gray","-f","rawvideo","-"], capture_output=True).stdout
    a = np.frombuffer(d, np.uint8).reshape(-1, 16) > 128
    got = (a * (1 << np.arange(16))).sum(1).tolist(); want = []; last = None
    for i in range(N):
        last = last if i in drop[c] else i; want.append(last)
    res[c] = (len(got), sum(x != y for x, y in zip(got, want)), len(drop[c]))
res = {}; vs = [threading.Thread(target=verify, args=(c, res)) for c in range(CAMS)]
[v.start() for v in vs]; [v.join() for v in vs]
for c in range(CAMS): print(f"  cam{c+1}: dropped {res[c][2]}, mp4 frames {res[c][0]}/{N}, wrong position {res[c][1]}")
