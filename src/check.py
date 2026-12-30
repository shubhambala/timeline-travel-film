"""Privacy check. Measures every drawn route against every hidden place. Prints distances only, never coordinates.

Exits with an error if anything is closer than the hidden radius, so tf.py will not render.
"""
import sys

import numpy as np

from config import CACHE, P, PROJECT, hidden_places, read
from routes import load_timeline


def nearest(path, place):
    p = np.array(path, float)
    s = np.linspace(0, len(p) - 1, len(p) * 8)  # also check between points
    la, lo = (np.radians(np.interp(s, range(len(p)), p[:, k])) for k in (0, 1))
    a, o = np.radians(place)
    h = np.sin((la - a) / 2) ** 2 + np.cos(a) * np.cos(la) * np.sin((lo - o) / 2) ** 2
    return float((12742 * np.arcsin(np.sqrt(h))).min())


def main():
    hidden, radius = hidden_places()
    if P.get("timeline"):
        hidden = hidden + sorted(load_timeline(PROJECT / P["timeline"])[2])
    if not hidden:
        print("PRIVACY: no hidden places are set, so nothing could be checked. Add private/hide.json.")
        return
    lines = {f"shot {n}": p for n, p in read("shots.json").items()}
    for n, r in read("routes.json").items():
        lines.update({f"route {n} {i}": l["pts"] for i, l in enumerate(r["legs"])})
    final = np.load(CACHE / "geo/final.npz")
    lines.update({f"ending {n} {i}": final[f"q{i}"] for i, n, _ in read("final.json")["routes"]})
    bad = 0
    for name, path in lines.items():
        d = min(nearest(path, h) for h in hidden)
        bad += d < radius
        if d < radius * 1.5:
            print(f"{name:28s} {d:6.1f} km {'TOO CLOSE' if d < radius else ''}")
    print(f"PRIVACY: {len(lines)} lines checked against {len(hidden)} place(s). Closer than {radius:g} km: {bad}")
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
