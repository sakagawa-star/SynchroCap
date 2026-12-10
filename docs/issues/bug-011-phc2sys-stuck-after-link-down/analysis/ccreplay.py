"""Replay linuxptp v4.0 clockcheck_sample/clockcheck_set_freq on a phc2sys log.
ts(PHC) = mono + offset (offset = phc - sys; sys and mono advance at the same rate, constant term cancels).
Freq written = -ppb (log freq) only when state is s1/s2 (s0 = UNLOCKED, no write)."""
import re,sys
pat=re.compile(r'T(\d\d:\d\d:\d\d)\+09:00.*?\[(\d+\.\d+)\] (?:enp7s0 sys offset\s+(-?\d+) s(\d) freq\s+([+-]?\d+)|(clockcheck))')
LIMIT=200000000; MAXF=900000000; MIN=1e9
cc=dict(known=False,cur=0,mx=-MAXF,mn=MAXF,last_ts=0,last_mono=0)
pending_fail=False; agree=dis=0; t0,t1=sys.argv[2],sys.argv[3]
def sample(ts,mono):
    if not cc['known']: return 0
    iv=ts-cc['last_ts']
    if 0<=iv<MIN: return 0
    miv=mono-cc['last_mono']
    if miv<MIN: return 0
    r=0
    if cc['last_ts'] and cc['mx']<=MAXF:
        maxf=1e9*(iv/(1+cc['mn']/1e9)/miv-1); minf=1e9*(iv/(1+cc['mx']/1e9)/miv-1)
        if minf>LIMIT: r='FWD'
        elif maxf<-LIMIT: r='BACK'
    cc['last_mono']=mono; cc['last_ts']=ts; cc['mx']=cc['mn']=cc['cur']
    return r
def setf(f):
    cc['mx']=max(cc['mx'],f); cc['mn']=min(cc['mn'],f); cc['cur']=f; cc['known']=True
for line in open(sys.argv[1]):
    m=pat.search(line)
    if not m: continue
    hh,mono,off,st,fr,ccw=m.groups()
    if ccw: pending_fail=True; continue
    mono=int(round(float(mono)*1e9)); ts=mono+int(off)
    r=sample(ts,mono)
    actual=pending_fail; pending_fail=False
    if st in('1','2'): setf(-int(fr))
    if t0<=hh<=t1 and (bool(r) or actual):
        ok=bool(r)==actual; agree+=ok; dis+=not ok
        print(hh,'pred',r or '-','actual',actual,'' if ok else '<<MISMATCH')
    elif bool(r)!=actual: dis+=1; print(hh,'MISMATCH outside window',r,actual)
print('agree',agree,'mismatch',dis)
