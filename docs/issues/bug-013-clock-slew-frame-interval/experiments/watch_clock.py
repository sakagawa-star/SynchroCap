# 読み取りだけ。大きな補正(10 ppm 超)が起きたら 150 秒後まで記録して終わる。最長 12 時間
import sys,time,ctypes,subprocess
class TV(ctypes.Structure): _fields_=[('s',ctypes.c_long),('u',ctypes.c_long)]
L=ctypes.c_long; I=ctypes.c_int
class TX(ctypes.Structure): _fields_=[('modes',I),('offset',L),('freq',L),('maxerror',L),('esterror',L),('status',I),('constant',L),('precision',L),('tolerance',L),('time',TV),('tick',L),('ppsfreq',L),('jitter',L),('shift',I),('stabil',L),('jitcnt',L),('calcnt',L),('errcnt',L),('stbcnt',L),('tai',I),('pad',I*11)]
c=ctypes.CDLL(None,use_errno=True)
def diff():
    b=None
    for _ in range(5):
        a=time.clock_gettime_ns(4);r=time.time_ns();e=time.clock_gettime_ns(4)
        if b is None or e-a<b[0]: b=(e-a,r-(a+e)//2)
    return b[1]
def q(*a): return subprocess.run(['chronyc','-n','-c',*a],capture_output=True,text=True).stdout.strip().replace('\n',' | ')
end=time.time()+12*3600; hit=None; pk=None; k=0; last=None
with open(sys.argv[1],'w') as f:
    while time.time()<end and not (hit and time.time()>hit+150):
        t=TX(); t.modes=0; c.adjtimex(ctypes.byref(t))
        key=(t.freq,t.tick); ppm=t.freq/65536+(t.tick-10000)*100
        if key!=pk or k%5==0: f.write(f'C {time.time():.3f} {diff()} {ppm:.4f}\n'); pk=key
        if abs(ppm)>10 and not hit: hit=time.time(); print('大きな補正を検出',time.strftime('%F %T'),f'{ppm:.1f} ppm',flush=True)
        if k%5==0:
            tr=q('tracking'); u=tr.split(',')[3:4]
            s=q('sources')
            if (u,s.count('|'))!=last or k%50==0 or hit: f.write(f'T {time.time():.3f} {tr} || {s} || {q("sourcestats")}\n'); last=(u,s.count('|'))
        f.flush(); k+=1; time.sleep(0.2)
print('終了',time.strftime('%F %T'),'検出あり' if hit else '12時間で検出なし')
