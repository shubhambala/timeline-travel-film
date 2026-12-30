"""Tiny Cloud-Optimised GeoTIFF range reader (uint8 deflate/pred2 and float32 deflate/pred3). read(url, level, window)->array. Pure numpy; HTTP range reads only."""
import struct, urllib.request, zlib, time
import numpy as np
from concurrent.futures import ThreadPoolExecutor

def rng(u, a, b):
    for k in range(5):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers={'Range': f'bytes={a}-{b}', 'User-Agent': 'Mozilla/5.0'}), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise
            err = e
            time.sleep(1 + k)
        except Exception as e:
            err = e
            time.sleep(1 + k)
    raise err
SZ = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 11: 4, 12: 8, 16: 8}
FM = {1: 'B', 3: 'H', 4: 'I', 11: 'f', 12: 'd', 16: 'Q'}

class Cog:

    def __init__(s, u, head=262144):
        s.u = u
        s.b = rng(u, 0, head - 1)
        e = '<' if s.b[:2] == b'II' else '>'
        s.e = e
        assert struct.unpack(e + 'H', s.b[2:4])[0] == 42
        off = struct.unpack(e + 'I', s.b[4:8])[0]
        s.ifd = []
        while off:
            n = struct.unpack(e + 'H', s.at(off, 2))[0]
            d = {}
            raw = s.at(off + 2, n * 12 + 4)
            for i in range(n):
                t, ty, c = struct.unpack(e + 'HHI', raw[i * 12:i * 12 + 8])
                sz = SZ.get(ty, 1) * c
                v = raw[i * 12 + 8:i * 12 + 12][:sz] if sz <= 4 else s.at(struct.unpack(e + 'I', raw[i * 12 + 8:i * 12 + 12])[0], sz)
                if ty in FM:
                    d[t] = struct.unpack(e + str(c) + FM[ty], v)
                else:
                    d[t] = v
            s.ifd.append(d)
            off = struct.unpack(e + 'I', raw[n * 12:])[0]
        d = s.ifd[0]
        s.scale = d.get(33550)
        s.tie = d.get(33922)
        s.levels = [(q[256][0], q[257][0]) for q in s.ifd]

    def at(s, o, n):
        return s.b[o:o + n] if o + n <= len(s.b) else rng(s.u, o, o + n - 1)

    def read(s, lv=0, win=None):
        d = s.ifd[lv]
        W, H = (d[256][0], d[257][0])
        tw, th = (d[322][0], d[323][0])
        sp = d.get(277, (1,))[0]
        bps = d[258][0]
        pr = d.get(317, (1,))[0]
        cp = d[259][0]
        assert cp in (8, 32946), cp
        x0, y0, x1, y1 = win or (0, 0, W, H)
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(W, x1)
        y1 = min(H, y1)
        nx = -(-W // tw)
        dt = {8: np.uint8, 16: np.uint16, 32: np.float32}[bps]
        out = np.zeros((y1 - y0, x1 - x0, sp), dt)

        def one(a):
            tx, ty = a
            i = ty * nx + tx
            o, c = (d[324][i], d[325][i])
            if c == 0:
                return
            r = zlib.decompress(s.at(o, c))
            if bps == 8:
                q = np.frombuffer(r, np.uint8).reshape(th, tw, sp)
                if pr == 2:
                    q = np.cumsum(q, 1, dtype=np.uint8)
            elif bps == 16:
                q = np.frombuffer(r, '<u2').reshape(th, tw, sp)
                if pr == 2:
                    q = np.cumsum(q, 1, dtype=np.uint16)
            else:
                q = np.frombuffer(r, np.uint8).reshape(th, tw * sp * 4)
                if pr == 3:
                    q = np.cumsum(q, 1, dtype=np.uint8).reshape(th, 4, tw * sp).transpose(0, 2, 1)[:, :, ::-1].copy().view('<f4').reshape(th, tw, sp)
                else:
                    q = q.copy().view('<f4').reshape(th, tw, sp)
            X, Y = (tx * tw, ty * th)
            a0, b0 = (max(X, x0), max(Y, y0))
            a1, b1 = (min(X + tw, x1), min(Y + th, y1))
            out[b0 - y0:b1 - y0, a0 - x0:a1 - x0] = q[b0 - Y:b1 - Y, a0 - X:a1 - X]
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(one, [(tx, ty) for ty in range(y0 // th, (y1 - 1) // th + 1) for tx in range(x0 // tw, (x1 - 1) // tw + 1)]))
        return out
