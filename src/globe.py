"""Step 5. The view from space: globe, real clouds of one day for the dive, and all routes together for the ending."""
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from config import CACHE, P, TRIPS, hidden_places, km, merc, read, write
from fetch import AGENT, terrain
from geo import Dem, enu, lat_of, load, save_png
from routes import split_hidden

GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{layer}/default/{date}/GoogleMapsCompatible_Level{level}/{z}/{y}/{x}.{ext}"
MARBLE = dict(layer="BlueMarble_ShadedRelief_Bathymetry", date="2004-08", level=8, ext="jpeg")
CLOUDS = dict(layer="VIIRS_NOAA20_CorrectedReflectance_TrueColor", date=P.get("clouds_date", "2026-01-01"), level=9, ext="jpg")


def tiles(src, z, X, Y):
    def one(a):
        x, y = a
        f = CACHE / f"tiles/{src['layer'][:5]}_{src['date']}_{z}_{x}_{y}.jpg"
        for k in range(5):
            if f.exists():
                return a, cv2.imdecode(np.fromfile(f, np.uint8), 1)
            try:
                url = GIBS.format(z=z, x=x % 2**z, y=y, **src)
                f.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30).read())
            except OSError:
                time.sleep(1 + k)
        return a, np.zeros((256, 256, 3), np.uint8)

    im = np.zeros((len(Y) * 256, len(X) * 256, 3), np.uint8)
    with ThreadPoolExecutor(8) as ex:
        for (x, y), q in ex.map(one, [(x, y) for y in Y for x in X]):
            im[(y - Y[0]) * 256 : (y - Y[0] + 1) * 256, (x - X[0]) * 256 : (x - X[0] + 1) * 256] = q
    return im


def blue(im, limit):
    """Where Blue Marble shows open water."""
    return ((im.max(2) < limit) & (im[..., 0] > im[..., 2] * 1.5)).astype(np.float32)


GRID = 1100
GX, GY = np.meshgrid(np.linspace(0, 1, GRID), np.linspace(0.06, 0.94, GRID))


def sphere(lat, lon, half):
    """Whole-Earth mesh seen from (lat, lon), with a hole where the detailed ground sits."""
    V = enu(lat_of(GY), GX * 360 - 180, np.full(GX.shape, -0.15), lat, lon).astype(np.float32)
    cx, cy = merc(lon, lat)
    mid = lambda a: (a[1:] + a[:-1]) / 2
    h = half / 360 * 0.985
    return V, ~((abs(mid(GX[0]) - cx) < h)[None] & (abs(mid(GY[:, 0]) - cy) < h)[:, None])


def build_globe():
    world = tiles(MARBLE, 5, range(32), range(32))
    lat, lon, _ = read("routes.json")[TRIPS[0]["id"]]["box"]
    sky = cv2.resize(tiles(CLOUDS, 4, range(16), range(16)), (8192, 8192), interpolation=cv2.INTER_CUBIC)
    x, y = (int(v * 64) for v in merc(lon, lat))
    X, Y = range(max(0, x - 7), min(64, x + 8)), range(max(0, y - 7), min(64, y + 8))
    near = tiles(CLOUDS, 6, X, Y)
    sky[Y[0] * 128 : (Y[-1] + 1) * 128, X[0] * 128 : (X[-1] + 1) * 128] = cv2.resize(near, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    sky = sky.astype(np.float32)
    low, ground = sky.min(2), world.astype(np.float32).max(2)
    white = np.clip((low - 95) / 110, 0, 1) * np.clip(1 - (sky.max(2) - low) / 70, 0, 1)
    white[sky.max(2) < 3] = 0
    white *= np.clip((low - ground * 0.75) / 45, 0, 1)  # bright ground is not cloud
    save_png(CACHE / "tex/cloudmask.png", (cv2.GaussianBlur(white, (0, 0), 0.8) * 255).astype(np.uint8))
    save_png(CACHE / "tex/globe.png", np.dstack([world, (blue(world, 72) * 255).astype(np.uint8)]))
    return world


def build_dive(world):
    """The first trip's ground, with its far patch fading into the globe."""
    n = TRIPS[0]["id"]
    lat, lon, _ = read("routes.json")[n]["box"]
    data = dict(np.load(CACHE / f"geo/{n}.npz"))
    data["v3"], data["m3"] = sphere(lat, lon, 11)
    np.savez(CACHE / "geo/dive.npz", **data)
    t = load(CACHE / f"tex/{n}_2.png", -1)
    px, (cx, cy) = t.shape[0], merc(lon, lat)
    axis = lambda c: (np.linspace(c - 11 / 360, c + 11 / 360, px) * 8192 - 0.5).astype(np.float32)
    far = cv2.remap(world, *np.meshgrid(axis(cx), axis(cy)), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    q = np.abs(np.linspace(-1, 1, px))
    noise = cv2.GaussianBlur(np.random.default_rng(1).standard_normal((px, px)).astype(np.float32), (0, 0), 60)
    e = np.clip((1 - np.maximum(q[None], q[:, None]) + noise / noise.std() * 0.05 - 0.04) / 0.5, 0, 1)[..., None]
    e = e * e * (3 - 2 * e)
    t[..., :3] = t[..., :3] * e + far * (1 - e)
    save_png(CACHE / "tex/dive_2.png", t)
    for k in (0, 1):
        (CACHE / f"tex/dive_{k}.png").write_bytes((CACHE / f"tex/{n}_{k}.png").read_bytes())


def build_final(world):
    """Region map that fits every trip, with relief x4 and each route as its own line."""
    R = read("routes.json")
    pts = np.array([p for r in R.values() for l in r["legs"] for p in l["pts"]])
    lat, lon = ((pts.min(0) + pts.max(0)) / 2).round(2)
    half = float(np.clip(np.ptp(pts, axis=0).max() * 0.62 + 4, 7, 35))
    cx, cy = merc(lon, lat)
    hx = half / 360
    z = 8 if half < 18 else 7 if half < 30 else 6
    n = 2**z
    X = range(int((cx - hx) * n), int((cx + hx) * n) + 1)
    Y = range(max(0, int((cy - hx) * n)), min(n - 1, int((cy + hx) * n)) + 1)
    src, px = tiles(MARBLE, z, X, Y), 8192
    axis = lambda c, o: ((np.linspace(c - hx, c + hx, px) * n - o) * 256 - 0.5).astype(np.float32)
    t = cv2.remap(src, *np.meshgrid(axis(cx, X[0]), axis(cy, Y[0])), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    save_png(CACHE / "tex/final_0.png", np.dstack([t, (cv2.GaussianBlur(blue(t, 90), (0, 0), 1.2) * 255).astype(np.uint8)]))
    relief = half <= 20
    if relief:
        name = f"region_{lat}_{lon}_{half:.1f}"
        terrain(name, lat, lon, half + 1, 90, 60)
        dem = Dem(name)
    heights = lambda la, lo: np.nan_to_num(dem(la, lo)).clip(0) / 1000 * 4 if relief else np.zeros(la.shape, np.float32)
    q = np.linspace(-1, 1, 2600)
    vx, vy = np.meshgrid(cx + q * hx, cy + q * hx)
    la, lo = lat_of(vy), vx * 360 - 180
    data = dict(v0=enu(la, lo, heights(la, lo), lat, lon).astype(np.float32), m0=np.ones((2599, 2599), bool))
    data["v3"], data["m3"] = sphere(lat, lon, half)

    hidden, radius = hidden_places()
    rng, meta = np.random.default_rng(5), []
    for trip, r in R.items():
        for leg in r["legs"]:
            # hide a bit more than the radius, by a different amount each time, so cut ends don't draw a circle
            for run in split_hidden([tuple(p) for p in leg["pts"]], hidden, radius + 5 + rng.uniform(0, 9)):
                run = np.array(run, float)
                s = np.r_[0, np.cumsum([km(a, b) for a, b in zip(run, run[1:])])]
                if s[-1] < 25:
                    continue
                u = np.linspace(0, s[-1], int(np.clip(s[-1] / 4, 12, 400)))
                line = np.c_[np.interp(u, s, run[:, 0]), np.interp(u, s, run[:, 1])]
                up = np.sin(np.pi * u / s[-1]) * s[-1] * 0.17 if leg["mode"] == "air" else heights(line[:, :1].T, line[:, 1:].T)[0]
                i = len(meta)
                data[f"q{i}"], data[f"r{i}"] = line, enu(line[:, 0], line[:, 1], up + 6, lat, lon)
                meta.append([i, trip, leg["mode"]])
    np.savez(CACHE / "geo/final.npz", **data)
    write("final.json", dict(box=[float(lat), float(lon), half], routes=meta))
    print(f"ending: {len(meta)} route pieces, {half * 2:.0f} degrees wide")


def main():
    world = build_globe()
    build_dive(world)
    build_final(world)


if __name__ == "__main__":
    main()
