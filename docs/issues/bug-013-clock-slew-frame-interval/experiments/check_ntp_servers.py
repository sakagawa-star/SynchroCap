import socket,struct,time
from concurrent.futures import ThreadPoolExecutor
def ntp(h):
    b=None; n=0; inf=''
    for _ in range(4):
        s=socket.socket(socket.AF_INET6 if ':' in h else socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(2)
        try:
            t=time.time(); s.sendto(b'\x23'+47*b'\0',(h,123)); d,_x=s.recvfrom(100); r=(time.time()-t)*1e3; n+=1
            if b is None or r<b: b=r
            ref=struct.unpack('!II',d[16:24]); inf=f'refid={d[12:16]!r} precision={struct.unpack("b",d[3:4])[0]} poll={d[2]} rootdelay={struct.unpack("!I",d[4:8])[0]/65536*1e3:.3f}ms rootdisp={struct.unpack("!I",d[8:12])[0]/65536*1e3:.3f}ms 基準時刻={ref[0]%100000}.{ref[1]}'
        except Exception as e: inf=inf or repr(e)
        finally: s.close()
        time.sleep(.5)
    return f'NTP {h:24} {n}/4 最短={b and round(b,2)}ms {inf}'
def dns(h):
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(3)
    p=b'\x12\x34\x01\x00\x00\x01'+6*b'\0'+b'\x07example\x03com\x00\x00\x01\x00\x01'
    try: t=time.time(); s.sendto(p,(h,53)); d,_=s.recvfrom(600); return f'DNS(UDP53) {h} 応答 {len(d)} bytes {(time.time()-t)*1e3:.1f}ms'
    except Exception as e: return f'DNS(UDP53) {h} {e!r}'
J=[(ntp,h) for h in ('192.0.2.1','198.51.100.7','203.0.113.9','133.243.238.244','133.243.238.163','2001:df0:232:eea0::fff3','133.7.6.117','133.7.127.117')]+[(dns,'8.8.8.8'),(dns,'192.0.2.1')]
with ThreadPoolExecutor(12) as e: print('\n'.join(e.map(lambda j:j[0](j[1]),J)))
