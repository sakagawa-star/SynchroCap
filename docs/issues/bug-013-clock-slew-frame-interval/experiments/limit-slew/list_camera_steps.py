import sys,glob,re,bisect
R=sys.argv[1]; t0=float(open(R+'/phases.log').read().split('\n')[1].split()[0])
C=[(float(p[0])-t0,int(p[1]),float(p[2])+(int(p[3])-10000)*100) for p in (l.split(None,4) for l in open(R+'/clock.log'))]
P=[(float(l.split()[0])-t0,int(m[1]),int(m[2])) for l in open(R+'/phc2sys.log') if (m:=re.search(r'offset\s+(-?\d+) s2 freq\s+(\S+)',l))]
cams={}
for f in sorted(glob.glob(R+'/cam*.csv')):
    r=[tuple(map(int,x.split(','))) for x in open(f).read().splitlines()[1:]]
    cams[f[-12:-4]]=[(b[1]/1e9-t0,(b[1]-a[1]-1e9/30)/1e3) for a,b in zip(r,r[1:])]
# 乱れ: 5ppm 超が 1 秒以上続く区間
S=[];cur=None
for c in C:
    if abs(c[2])>5: cur=cur or [c,c]; cur[1]=c
    elif cur: S.append(cur); cur=None
for a,b in S:
    mv=(b[1]-a[1])/1e3
    if abs(mv)<60: continue
    w=(a[0],b[0]+25)
    print(f'\n== {a[0]:.1f}-{b[0]:.1f}s 速さ {a[2]:+.0f}ppm 動いた量 {mv:+.0f}us / NICとの差の最大 {max(abs(p[1]) for p in P if w[0]<=p[0]<=w[1])/1e3:.1f}us')
    for s,v in cams.items():
        g=[(t,d) for t,d in v if w[0]<=t<=w[1] and abs(d)>4]
        firsts=[g[i] for i in range(len(g)) if i==0 or g[i][0]-g[i-1][0]>.1]
        print('  ',s,'合計%+.0f'%sum(d for _,d in firsts),' '.join(f'{t-a[0]:.1f}s:{d:+.0f}' for t,d in firsts))
