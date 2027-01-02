import glob,os,re,sys,datetime as d
D=sys.argv[1]
def load(p): return [(int(a),int(b)) for a,b in (l.strip().split(',')[:2] for l in open(p) if l[0].isdigit())]
f=lambda t:d.datetime.fromtimestamp(t/1e9).strftime('%H:%M:%S.%f')[:-3]
N=33333333
allv={}
for p in sorted(glob.glob(D+'/l4/**/*.csv',recursive=True)):
    r=load(p); allv[os.path.basename(p)[3:11]]=[(b[1],(b[1]-a[1])/(b[0]-a[0])-N) for a,b in zip(r,r[1:])]
print('5us 以上ずれた間隔の一覧')
L=sorted((t,c,x) for c,v in allv.items() for t,x in v if abs(x)>5000)
for t,c,x in L: print(f(t),c,'%.1f'%(x/1e3))
print('--- phc2sys')
A=[(d.datetime(2026,12,31,2,20,22),25),(d.datetime(2026,12,31,2,25,47),22)]
for l in open(D+'/phc.log'):
    if l[0]=='-': continue
    h=d.datetime.fromtimestamp(float(l.split()[0]))
    if any(a<=h<=a+d.timedelta(seconds=s) for a,s in A): m=re.search(r'offset\s+(-?\d+) s\d freq\s+(\S+)',l); print(h.strftime('%H:%M:%S'),m[1],m[2],end=' ; ')
