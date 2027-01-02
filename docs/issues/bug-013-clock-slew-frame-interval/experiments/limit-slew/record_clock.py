# 読み取りだけ: REALTIME と MONOTONIC_RAW の差、カーネルの補正速度(adjtimex modes=0)、chronyc tracking を記録
import ctypes,time,subprocess,sys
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
end=time.time()+float(sys.argv[2]); k=0; tr=''
with open(sys.argv[1],'w') as f:
    while time.time()<end:
        t=TX(); t.modes=0; c.adjtimex(ctypes.byref(t))
        if k%10==0: tr=subprocess.run(['chronyc','-n','-c','tracking'],capture_output=True,text=True).stdout.strip()
        f.write(f'{time.time():.3f} {diff()} {t.freq/65536:.4f} {t.tick} {tr}\n'); f.flush(); k+=1; time.sleep(0.1)
