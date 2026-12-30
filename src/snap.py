"""Step 3. Snap each road shot to real roads and smooth it -> build/shots.json. Runs only on this computer."""
import heapq
import json
import math
from collections import defaultdict

import numpy as np
from scipy.ndimage import gaussian_filter1d

from config import CACHE, TRIPS, hidden_places, km, read, write
from routes import split_hidden

COST = {"motorway": 0.75, "trunk": 0.75, "primary": 0.85, "secondary": 0.95, "tertiary": 1.05, "unclassified": 1.4}


def road_graph(name):
    g = defaultdict(dict)
    for e in json.loads((CACHE / f"osm/{name}.json").read_bytes())["elements"]:
        nodes = [(round(p["lat"], 6), round(p["lon"], 6)) for p in e.get("geometry", [])]
        cost = COST.get(e["tags"].get("highway"), 1)
        for a, b in zip(nodes, nodes[1:]):
            w = km(a, b) * cost
            g[a][b] = min(w, g[a].get(b, 9e9))
            g[b][a] = min(w, g[b].get(a, 9e9))
    return g


def shortest(g, a, b, limit):
    dist, prev, heap = {a: 0}, {}, [(0, a)]
    while heap:
        s, u = heapq.heappop(heap)
        if u == b:
            path = [b]
            while path[-1] != a:
                path.append(prev[path[-1]])
            return path[::-1]
        if s > dist[u] or s > limit:
            continue
        for v, w in g[u].items():
            if s + w < dist.get(v, 9e9):
                dist[v], prev[v] = s + w, u
                heapq.heappush(heap, (s + w, v))
    return None


def snap(g, points, reach=1.2):
    """Nearest road node for each point, joined by the shortest road path, with short out-and-back spurs removed."""
    nodes = np.array(list(g))
    c = math.cos(math.radians(points[0][0]))
    keys = []
    for p in points:
        d = np.hypot(nodes[:, 0] - p[0], (nodes[:, 1] - p[1]) * c) * 111
        j = int(np.argmin(d))
        if d[j] < reach and (not keys or keys[-1] != tuple(nodes[j])):
            keys.append(tuple(nodes[j]))
    if len(keys) < 2:
        return list(points)
    path = [keys[0]]
    for a, b in zip(keys, keys[1:]):
        path += (shortest(g, a, b, km(a, b) * 3 + 3) or [a, b])[1:]
    out, seen = [], {}
    for p in path:
        if p in seen and sum(km(x, y) for x, y in zip(out[seen[p]:], out[seen[p] + 1:])) < 9:
            for q in out[seen[p] + 1:]:
                seen.pop(q, None)
            out = out[: seen[p] + 1]
        else:
            seen[p] = len(out)
            out.append(p)
    return out


def resample(path, step, sigma):
    p = np.array(path, float)
    c = math.cos(math.radians(p[0, 0]))
    s = np.r_[0, np.cumsum(np.hypot(np.diff(p[:, 0]), np.diff(p[:, 1]) * c) * 111.2)]
    keep = np.r_[True, np.diff(s) > 1e-6]
    p, s = p[keep], s[keep]
    t = np.arange(0, s[-1], step)
    q = np.c_[np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])]
    return gaussian_filter1d(q, sigma, axis=0, mode="nearest") if sigma else q


def main():
    R, out = read("routes.json"), {}
    hidden, radius = hidden_places()
    for t in TRIPS:
        n, r = t["id"], R[t["id"]]
        air = r["mode"] == "air"
        path = r["raw"] if air else snap(road_graph(n), r["raw"])
        runs = split_hidden([tuple(p) for p in path], hidden, radius + 0.3)
        path = max(runs, key=len)
        q = resample(path, 0.5 if air else 0.12, 0 if air else 2)
        la, lo, half = r["box"]
        q = q[(abs(q[:, 0] - la) < half * 0.97) & (abs(q[:, 1] - lo) < half * 0.97)]
        out[n] = np.round(q, 6).tolist()
        print(f"{n:14s} {len(q) * (0.5 if air else 0.12):.0f} km on {'a flight line' if air else 'roads'}")
    write("shots.json", out)


if __name__ == "__main__":
    main()
