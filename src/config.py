"""Project settings and paths. Every script reads the project folder from TF_PROJECT (tf.py sets it).

project folder/
  project.json          your trips, text, song and cameras (safe to share once you've read it)
  private/hide.json     places to hide. Never commit this file
  build/                everything generated: routes, map data, frames. Never commit this folder
"""
import json
import math
import os
from pathlib import Path

PROJECT = Path(os.environ.get("TF_PROJECT", ".")).resolve()
BUILD = PROJECT / "build"
CACHE = Path(os.environ.get("TF_CACHE", BUILD / "cache")).resolve()
FRAMES = Path(os.environ.get("TF_FRAMES", BUILD / "frames")).resolve()
P = json.loads((PROJECT / "project.json").read_text(encoding="utf-8"))
TRIPS = P["trips"]
FPS = 30
HALF = 0.32  # half size of a shot's detailed map box, in degrees


def ensure_dirs():
    for name in ("tiles", "dem", "tex", "osm", "geo"):
        (CACHE / name).mkdir(parents=True, exist_ok=True)
    FRAMES.mkdir(parents=True, exist_ok=True)


def read(name):
    return json.loads((BUILD / name).read_text(encoding="utf-8"))


def write(name, data):
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / name).write_text(json.dumps(data), encoding="utf-8")


def merc(lon, lat):
    """Longitude, latitude -> web mercator, 0..1."""
    return (lon + 180) / 360, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2


def km(a, b):
    """Great-circle distance between (lat, lon) pairs."""
    p = math.pi / 180
    x = math.sin((b[0] - a[0]) * p / 2) ** 2 + math.cos(a[0] * p) * math.cos(b[0] * p) * math.sin((b[1] - a[1]) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def hidden_places():
    """(places, radius_km) from private/hide.json, or ([], 15) when the file is missing."""
    f = PROJECT / "private" / "hide.json"
    if not f.exists():
        return [], 15.0
    d = json.loads(f.read_text(encoding="utf-8"))
    return [tuple(p) for p in d["places"]], float(d.get("radius_km", 15))
