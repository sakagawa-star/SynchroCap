# For each outage: replay clockcheck (same as ccreplay / clockcheck.c v4.0), and at every
# sample with PHC advance > 0.5 s inside the outage, print the check result with the
# remembered freq actually held, and with it replaced by +1e6 and +9e8 (counterfactual).
import re, sys
LIMIT=200000000; CMAX=900000000
pat=re.compile(r'T(\d\d:\d\d:\d\d\.\d+)\+09:00.*?\[(\d+\.\d+)\] (?:enp7s0 sys offset\s+(-?\d+) s(\d) freq\s+([+-]?\d+)|(clockcheck))')
def sec(s): h,m,x=s.split(':'); return int(h)*3600+int(m)*60+float(x)
def foff(iv,miv,f): return 1e9*(iv/(1+f/1e9)/miv-1)
def run(path, td, tu, label):
    td,tu=sec(td),sec(tu)
    cc=dict(known=False,cur=0,mx=-CMAX,mn=CMAX,last_ts=0,last_mono=0)
    prev=None; nexc=0; print(f'== {label}  outage {tu-td:.1f}s')
    for line in open(path):
        m=pat.search(line)
        if not m or m.group(6): continue
        t=sec(m[1]); mono=int(round(float(m[2])*1e9)); off=int(m[3]); st=m[4]; fr=int(m[5]); ts=mono+off
        adv=None if prev is None else ((mono-prev[0])+(off-prev[1]))/1e9
        res='skip'; mxmn=(cc['mx'],cc['mn'])
        if cc['known']:
            iv=ts-cc['last_ts']; miv=mono-cc['last_mono']
            if not (0<=iv<1e9) and miv>=1e9:
                res='-'
                if cc['last_ts'] and cc['mx']<=CMAX:
                    if foff(iv,miv,cc['mx'])>LIMIT: res='FWD'
                    elif foff(iv,miv,cc['mn'])<-LIMIT: res='BACK'
                    else: res='PASS'
                ivs,mivs=iv,miv
                cc['last_mono']=mono; cc['last_ts']=ts; cc['mx']=cc['mn']=cc['cur']
        if td<=t<tu and adv is not None and adv>0.5:
            nexc+=1
            line=f'  {m[1]} +{t-td:6.2f}s adv {adv:.3f}s  check={res} held[min,max]={mxmn}'
            if res in('PASS','BACK','FWD'):
                line+=f'  margin(actual): {foff(ivs,mivs,mxmn[1])/1e6:+.1f}e6 ppb (limit ±200e6)'
                for f in (1e6,9e8): line+=f' | if held={f:.0e}: {foff(ivs,mivs,f)/1e6:+.1f}e6'
            line+=f'  -> logged s{st} freq {fr}'
            print(line)
        if st in('1','2'):
            f=-fr; cc['mx']=max(cc['mx'],f); cc['mn']=min(cc['mn'],f); cc['cur']=f; cc['known']=True
        prev=(mono,off)
    print(f'  exception samples in outage: {nexc}')
for a in sys.argv[1:]:
    p,td,tu,lab=a.split(','); run(p,td,tu,lab)
