import socket,struct,time
from concurrent.futures import ThreadPoolExecutor
def q(n):
    try: h=socket.getaddrinfo(n,123,socket.AF_INET,socket.SOCK_DGRAM)[0][4][0]
    except Exception as e: return f'{n} {e!r}'
    for _ in range(3):
        s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(2)
        try:
            t=time.time(); s.sendto(b'\x23'+47*b'\0',(h,123)); d,_x=s.recvfrom(100)
            r=struct.unpack('!II',d[16:24]); return f'{n:26} {h:16} {(time.time()-t)*1e3:5.1f}ms stratum={d[1]} refid={d[12:16]!r} 基準時刻={r[0]}.{r[1]}'
        except Exception as e: err=repr(e)
        finally: s.close()
    return f'{n:26} {h:16} {err}'
with ThreadPoolExecutor(8) as e: print('\n'.join(e.map(q,['133.7.6.117','133.7.127.117','time.google.com','time.cloudflare.com','ntp.ubuntu.com','ntp.jst.mfeed.ad.jp'])))
