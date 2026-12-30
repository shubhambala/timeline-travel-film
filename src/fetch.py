"""Step 2. Download map data for each trip's box: satellite tiles, terrain heights and roads.

The map servers see which area you download (about 60 km wide per trip). They never get your route points.
"""
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from cog import Cog
from config import CACHE, TRIPS, ensure_dirs, merc, read

AGENT = {"User-Agent": "timeline-travel-film"}
EOX = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg"  # 2016 mosaic, CC BY 4.0
ROADS = "motorway|trunk|primary|secondary|tertiary|unclassified"


def download(url, path, tries=6):
    if path.exists() and path.stat().st_size:
        return True
    for k in range(tries):
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30).read()
            path.write_bytes(data)
            return True
        except OSError as e:
            err = e
            time.sleep(1.5 * (k + 1))
    print("could not download", path.name, err, flush=True)
    return False


def satellite(name, zoom, lat, lon, half):
    """Stitch tiles for lat/lon +- half degrees into tex/src_<name>.png, with its mercator bounds beside it."""
    out = CACHE / f"tex/src_{name}.png"
    if out.exists():
        return
    n = 2**zoom
    x0, y1 = merc(lon - half, lat - half)
    x1, y0 = merc(lon + half, lat + half)
    X0, X1, Y0, Y1 = int(x0 * n), int(x1 * n), int(y0 * n), int(y1 * n)
    jobs = [(x, y) for y in range(Y0, Y1 + 1) for x in range(X0, X1 + 1)]
    tile = lambda x, y: CACHE / f"tiles/{zoom}_{x}_{y}.jpg"
    with ThreadPoolExecutor(8) as ex:
        ok = sum(ex.map(lambda a: download(EOX.format(z=zoom, x=a[0], y=a[1]), tile(*a)), jobs))
    im = np.zeros(((Y1 - Y0 + 1) * 256, (X1 - X0 + 1) * 256, 3), np.uint8)
    for x, y in jobs:
        if tile(x, y).exists():
            t = cv2.imdecode(np.fromfile(tile(x, y), np.uint8), 1)
            im[(y - Y0) * 256 : (y - Y0 + 1) * 256, (x - X0) * 256 : (x - X0 + 1) * 256] = t
    cv2.imencode(".png", im, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tofile(out)
    out.with_suffix(".json").write_text(json.dumps(dict(x0=X0 / n, y0=Y0 / n, x1=(X1 + 1) / n, y1=(Y1 + 1) / n)))
    print(f"satellite {name}: {ok}/{len(jobs)} tiles, {im.shape[1]}x{im.shape[0]}", flush=True)


def terrain(name, lat, lon, half, metres, per):
    """Copernicus DEM for lat/lon +- half degrees at `per` samples a degree -> dem/<name>.npy."""
    out = CACHE / f"dem/{name}.npy"
    if out.exists():
        return
    la0, la1 = math.floor(max(-89, lat - half)), math.ceil(min(89, lat + half))
    lo0, lo1 = math.floor(lon - half), math.ceil(lon + half)
    grid = np.zeros(((la1 - la0) * per, (lo1 - lo0) * per), np.float32)

    def one(cell):
        la, lo = cell
        ns, ew = ("N" if la >= 0 else "S"), ("E" if lo >= 0 else "W")
        tile = f"Copernicus_DSM_COG_{metres // 3}_{ns}{abs(la):02d}_00_{ew}{abs(lo):03d}_00_DEM"
        f = CACHE / f"dem/{tile}_{per}.npy"
        if f.exists():
            return cell, np.load(f)
        try:
            c = Cog(f"https://copernicus-dem-{metres}m.s3.amazonaws.com/{tile}/{tile}.tif", 65536)
            level = min(range(len(c.levels)), key=lambda i: abs(c.levels[i][1] - per))
            q = c.read(level)[:, :, 0]
            if q.shape != (per, per):
                q = cv2.resize(q, (per, per), interpolation=cv2.INTER_AREA)
        except urllib.error.HTTPError:  # no tile = open sea
            q = np.zeros((per, per), np.float32)
        np.save(f, q)
        return cell, q

    cells = [(la, lo) for la in range(la0, la1) for lo in range(lo0, lo1)]
    with ThreadPoolExecutor(4 if per > 1000 else 16) as ex:
        for (la, lo), q in ex.map(one, cells):
            grid[(la1 - 1 - la) * per : (la1 - la) * per, (lo - lo0) * per : (lo - lo0 + 1) * per] = q
    np.save(out, grid)
    out.with_suffix(".json").write_text(json.dumps(dict(lon0=lo0, lat1=la1, n=per)))
    print(f"terrain {name}: {len(cells)} cells, {grid.min():.0f} to {grid.max():.0f} m", flush=True)


def roads(name, lat, lon, half):
    out = CACHE / f"osm/{name}.json"
    if out.exists():
        return
    box = f"{lat - half},{lon - half},{lat + half},{lon + half}"
    query = f'[out:json][timeout:120];(way["highway"~"^({ROADS})$"]({box}););out geom;'
    for k in range(6):
        host = ("https://overpass-api.de", "https://overpass.kumi.systems")[k % 2]
        try:
            req = urllib.request.Request(host + "/api/interpreter", urllib.parse.urlencode({"data": query}).encode(), AGENT)
            data = urllib.request.urlopen(req, timeout=150).read()
            json.loads(data)
            out.write_bytes(data)
            print(f"roads {name}: {len(data) // 1024} KB", flush=True)
            return
        except (OSError, ValueError) as e:
            err = e
            time.sleep(8)
    print("could not download roads for", name, err)


def drop_stale(R):
    """If a trip's map box moved, delete that trip's cached map so it's downloaded again."""
    f = CACHE / "boxes.json"
    old = json.loads(f.read_text()) if f.exists() else {}
    for n, r in R.items():
        if n in old and old[n] != r["box"]:
            for pattern in (f"tex/src_{n}_*", f"tex/{n}_[012].png", f"dem/{n}_*", f"osm/{n}.json", f"geo/{n}.npz"):
                for x in CACHE.glob(pattern):
                    x.unlink()
            print(f"{n}: map box changed, downloading its map again")
    f.write_text(json.dumps({**old, **{n: r["box"] for n, r in R.items()}}))


def main():
    ensure_dirs()
    R = read("routes.json")
    drop_stale(R)
    for t in TRIPS:
        n = t["id"]
        lat, lon, half = R[n]["box"]
        satellite(n + "_in", 14, lat, lon, half)
        satellite(n + "_near", 12, lat, lon, 1.3)
        satellite(n + "_mid", 10, lat, lon, 2.7)
        satellite(n + "_far", 7, lat, lon, 11.2)
        terrain(n + "_in", lat, lon, half + 0.02, 30, 3600)
        terrain(n + "_mid", lat, lon, 2.7, 90, 300)
        terrain(n + "_far", lat, lon, 11.2, 90, 60)
        if R[n]["mode"] == "road":
            roads(n, lat, lon, half)


if __name__ == "__main__":
    main()
