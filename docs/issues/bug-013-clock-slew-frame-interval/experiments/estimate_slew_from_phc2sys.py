import re,sys,datetime as d,statistics as st,collections
R=re.compile(r'^(\d+\.\d+).*?phc2sys\[(\d+)\].*?offset\s+(-?\d+)\s+(s\d)\s+freq\s+([+-]?\d+)')
rows=[(float(m[1]),int(m[3]),m[4],int(m[5]),m[2]) for l in open(sys.argv[1]) if (m:=R.match(l))]
f=lambda t:d.datetime.fromtimestamp(t).strftime('%m-%d %H:%M:%S')
big=collections.Counter((f(r[0])[:8],r[4],r[2]) for r in rows if abs(r[1])>20000)
print('20us超の行の内訳',sorted(big.items()))
# PC の時計の速さの変化 = Δoffset/Δt + 直前の freq − 平常値(前後2分の中央値)
need=[None]
for a,b in zip(rows,rows[1:]):
    dt=b[0]-a[0]
    need.append((b[1]-a[1])/dt+a[3] if a[4]==b[4] and a[2]==b[2]=='s2' and .5<dt<1.6 else None)
ev=[];i=0
for i,n in enumerate(need):
    if n is None: continue
    w=[x for x in need[max(0,i-60):i-5]if x is not None]
    if len(w)<30: continue
    dev=n-st.median(w)
    if abs(dev)>15000 and abs(rows[i][1])<400000:
        dt=rows[i][0]-rows[i-1][0]
        if ev and rows[i][0]-ev[-1][1]<5: e=ev[-1];e[1]=rows[i][0];e[2].append(dev*dt);e[3].append(rows[i][1])
        else: ev.append([rows[i][0],rows[i][0],[dev*dt],[rows[i][1]]])
n=0
for e in ev:
    tot=sum(e[2])/1e6
    if abs(tot)>=.03 and len(e[2])>=2: print(f(e[0]),'秒',len(e[2]),'動いた量ms %.3f'%-tot,'最大の速さppm %.0f'%(max(map(abs,e[2]))/1e3),'最大offset us %.1f'%(max(map(abs,e[3]))/1e3));n+=1
print(n)
