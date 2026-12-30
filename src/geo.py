"""Step 4. Build the 3D ground for each shot: three nested terrain patches on a round Earth, with textures.

Units are km, with the origin at the shot centre. Patch 0 is about 70 km wide and detailed, 1 is about 580 km, 2 about 2,400 km.
Out: geo/<trip>.npz (vertices, face masks, route) and tex/<trip>_{0,1,2}.png (alpha = water).
"""
import json
import math

import cv2
import numpy as np

from config import CACHE, TRIPS, merc, read

EARTH = 6371.0


def load(path, flag=1):
    return cv2.imdecode(np.fromfile(path, np.uint8), flag)


def save_png(path, im):
    cv2.imencode(".png", im, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tofile(path)


def lat_of(y):
    return np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y))))


def enu(lat, lon, h_km, lat0, lon0):
    """Latitude, longitude, height -> east, north, up in km from (lat0, lon0)."""
    a, o, A, O = map(np.radians, (lat, lon, lat0, lon0))
    r = EARTH + h_km
    x, y, z = r * np.cos(a) * np.cos(o - O), r * np.cos(a) * np.sin(o - O), r * np.sin(a)
    return np.stack([y, -math.sin(A) * x + math.cos(A) * z, math.cos(A) * x + math.sin(A) * z - EARTH], -1)


class Dem:
    """Terrain heights in metres; points outside the grid come back as `outside`."""

    def __init__(self, name):
        self.info = json.loads((CACHE / f"dem/{name}.json").read_text())
        self.grid = np.load(CACHE / f"dem/{name}.npy", mmap_mode="r")

    def __call__(self, lat, lon, outside=np.nan):
        d, (rows, cols) = self.info, self.grid.shape
        x = ((lon - d["lon0"]) * d["n"] - 0.5).astype(np.float32)
        y = ((d["lat1"] - lat) * d["n"] - 0.5).astype(np.float32)
        X0, X1 = max(0, int(x.min()) - 2), min(cols, int(x.max()) + 3)
        Y0, Y1 = max(0, int(y.min()) - 2), min(rows, int(y.max()) + 3)
        if X1 <= X0 or Y1 <= Y0:
            return np.full(x.shape, outside, np.float32)
        q = cv2.remap(np.array(self.grid[Y0:Y1, X0:X1]), x - X0, y - Y0, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        inside = (x >= 0) & (y >= 0) & (x < cols - 1) & (y < rows - 1)
        return np.where(inside, q, outside).astype(np.float32)


def height(name, lat, lon, detailed):
    h = np.zeros(lat.shape, np.float32)
    for level in ("far", "mid") + (("in",) if detailed else ()):
        q = Dem(f"{name}_{level}")(lat, lon)
        h = np.where(np.isnan(q), h, q)
    return h.clip(-5, None)


def paste(base, name, X, Y):
    """Lay a stitched satellite image over `base` (mercator coords X, Y), with soft edges."""
    im, b = load(CACHE / f"tex/src_{name}.png"), json.loads((CACHE / f"tex/src_{name}.json").read_text())
    h, w = im.shape[:2]
    x = ((X - b["x0"]) / (b["x1"] - b["x0"]) * w - 0.5).astype(np.float32)
    y = ((Y - b["y0"]) / (b["y1"] - b["y0"]) * h - 0.5).astype(np.float32)
    shrink = (x[0, -1] - x[0, 0]) / x.shape[1]  # source pixels per output pixel
    if shrink > 1.6:
        im = cv2.GaussianBlur(im, (0, 0), shrink * 0.42)
    q = cv2.remap(im, x, y, cv2.INTER_CUBIC if shrink < 1 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    a = np.clip(np.minimum(np.minimum(x, w - 1 - x) / w, np.minimum(y, h - 1 - y) / h) / 0.05, 0, 1)
    a = (a * a * (3 - 2 * a))[..., None]
    return base * (1 - a) + q * a


def water_mask(h, detailed):
    """Sea = zero height. Lakes = flat areas in the detailed terrain."""
    if detailed:
        k = np.ones((3, 3))
        flat = (cv2.dilate(h, k) - cv2.erode(h, k) < 0.02).astype(np.uint8)
        smallest = 60
    else:
        flat, smallest = (np.abs(h) < 0.03).astype(np.uint8), 400
    _, labels, stats, _ = cv2.connectedComponentsWithStats(flat, connectivity=4)
    keep = stats[:, 4] > smallest
    keep[0] = False
    return keep[labels].astype(np.float32)


def patch(name, k, lat, lon, half, px, verts, sources, hole=None):
    cx, cy = merc(lon, lat)
    hx = half / 360
    axis = lambda c, n: c - hx + (np.arange(n) + 0.5) / n * 2 * hx
    tex = np.empty((px, px, 4), np.uint8)
    xs, ys = axis(cx, px), axis(cy, px)
    for r in range(0, px, 2048):  # strips keep memory low
        X, Y = np.meshgrid(xs, ys[r : r + 2048])
        strip = np.full((*X.shape, 3), (52, 30, 14), np.float32)
        for s in sources:
            strip = paste(strip, f"{name}_{s}", X, Y)
        tex[r : r + 2048, :, :3] = strip.clip(0, 255)
    q = min(px, 3200)
    X, Y = np.meshgrid(axis(cx, q), axis(cy, q))
    wet = water_mask(height(name, lat_of(Y), X * 360 - 180, k == 0), k == 0)
    tex[..., 3] = cv2.resize(cv2.GaussianBlur(wet, (0, 0), 0.8), (px, px), interpolation=cv2.INTER_LINEAR) * 255
    save_png(CACHE / f"tex/{name}_{k}.png", tex)

    X, Y = np.meshgrid(np.linspace(cx - hx, cx + hx, verts), np.linspace(cy - hx, cy + hx, verts))
    la, lo = lat_of(Y), X * 360 - 180
    V = enu(la, lo, height(name, la, lo, k == 0) / 1000 - 0.012 * k, lat, lon).astype(np.float32)
    mask = np.ones((verts - 1, verts - 1), bool)
    if hole:  # leave room for the more detailed patch
        c = np.linspace(-1, 1, verts)
        a = np.abs((c[1:] + c[:-1]) / 2 * half) < hole - 4.4 * half / verts
        mask = ~(a[None] & a[:, None])
    print(f"ground {name}_{k}: {px}px, {wet.mean():.0%} water", flush=True)
    return V, mask


def main():
    R, shots = read("routes.json"), read("shots.json")
    for t in TRIPS:
        n = t["id"]
        out = CACHE / f"geo/{n}.npz"
        lat, lon, half = R[n]["box"]
        path = np.array(shots[n])
        ground = Dem(f"{n}_in")(path[:, 0][None], path[:, 1][None])[0]
        route = enu(path[:, 0], path[:, 1], np.nan_to_num(ground).clip(0) / 1000, lat, lon)
        if out.exists():  # map data is unchanged, so only refresh the route
            data = dict(np.load(out))
        else:
            data = {}
            for k, a in enumerate((
                dict(half=half, px=7168, verts=2300, sources=("near", "in")),
                dict(half=2.6, px=8192, verts=1700, sources=("mid", "near"), hole=half),
                dict(half=11, px=4096, verts=900, sources=("far", "mid"), hole=2.6),
            )):
                data[f"v{k}"], data[f"m{k}"] = patch(n, k, lat, lon, **a)
        data["route"] = route
        np.savez(out, **data)


if __name__ == "__main__":
    main()
