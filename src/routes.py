"""Step 1. Trips -> build/routes.json: distance, legs and one shot path per trip, with every hidden place removed.

Two kinds of trip in project.json:
  Timeline trip   "start" and "end" dates; points come from the Google Timeline export named in "timeline"
  Waypoint trip   "waypoints": [[lat, lon], ...]; no Timeline needed
Runs only on this computer and sends nothing. Never prints coordinates.
"""
import datetime as dt
import json
import sys

from config import BUILD, HALF, P, PROJECT, TRIPS, hidden_places, km, write

SHOT_KM = 45  # length of route shown when a trip has no "window"


def latlon(s):
    a, b = s.replace("°", "").replace("geo:", "").split(",")
    return float(a), float(b)


def place(v):
    return latlon(v["latLng"] if isinstance(v, dict) else v)


def load_timeline(path):
    """Android ({"semanticSegments": [...]}) and iPhone ([...]) exports -> points, flights, home places."""
    data = json.loads(path.read_text(encoding="utf-8"))
    segments = data["semanticSegments"] if isinstance(data, dict) else data
    when = dt.datetime.fromisoformat
    points, flights, homes = [], [], set()
    for s in segments:
        t0 = when(s["startTime"])
        for q in s.get("timelinePath", []):
            t = when(q["time"]) if "time" in q else t0 + dt.timedelta(minutes=float(q["durationMinutesOffsetFromStartTime"]))
            points.append((t, latlon(q["point"])))
        if "visit" in s:
            top = s["visit"]["topCandidate"]
            if "home" in str(top.get("semanticType", "")).lower():
                homes.add(tuple(round(x, 3) for x in place(top["placeLocation"])))
        if "activity" in s and "fly" in str(s["activity"].get("topCandidate", {}).get("type", "")).lower():
            a = s["activity"]
            flights.append((t0, when(s["endTime"]), place(a["start"]), place(a["end"])))
    points.sort(key=lambda p: p[0])
    return points, flights, homes


def clean(points):
    """Drop GPS spikes and points closer than 300 m."""
    out = []
    for i, p in enumerate(points):
        if 0 < i < len(points) - 1:
            a, b = points[i - 1][1], points[i + 1][1]
            if km(a, p[1]) + km(p[1], b) > 4 * km(a, b) + 2:
                continue
        if not out or km(out[-1][1], p[1]) > 0.3:
            out.append(p)
    return out


def split_hidden(path, hidden, radius, step=1.0):
    """Cut a path wherever it enters a hidden circle, checking between points too, so no line crosses one."""
    runs = [[]]
    for i, p in enumerate(path):
        if i and hidden:
            q = path[i - 1]
            n = max(1, int(km(q, p) / step))
            if any(km((q[0] + (p[0] - q[0]) * k / n, q[1] + (p[1] - q[1]) * k / n), h) < radius for k in range(n + 1) for h in hidden):
                runs.append([])
        if not any(km(p, h) < radius for h in hidden):
            runs[-1].append(p)
    return [r for r in runs if len(r) > 1]


def length(path):
    return sum(km(a, b) for a, b in zip(path, path[1:]))


def middle(path, want):
    """The middle `want` km of a path."""
    skip = max(0.0, (length(path) - want) / 2)
    out, s = [path[0]] if skip == 0 else [], 0.0
    for a, b in zip(path, path[1:]):
        s += km(a, b)
        if skip <= s <= skip + want:
            out.append(b)
    return out if len(out) > 1 else path


def main():
    hidden, radius = hidden_places()
    points, flights = [], []
    if P.get("timeline"):
        points, flights, homes = load_timeline(PROJECT / P["timeline"])
        hidden = hidden + sorted(homes)
        print(f"Timeline: {len(points)} points, {len(flights)} flights, {len(homes)} home place(s) found and hidden")
        if not hidden:
            sys.exit("No home found in the Timeline. Add your home and family places to private/hide.json first.")
    elif not hidden:
        print("WARNING: private/hide.json is missing, so nothing is hidden. Only continue if no route starts at a private place.")
    radius_out = radius + 0.5  # margin for smoothing later
    result = {}
    for t in TRIPS:
        legs, total, windowed = [], 0.0, []
        if "waypoints" in t:
            path = [tuple(p) for p in t["waypoints"]]
            total = length(path)
            legs = [dict(mode=t.get("mode", "road"), pts=r) for r in split_hidden(path, hidden, radius_out)]
        else:
            day = lambda x: x.strftime("%Y-%m-%d")
            fl = [f for f in flights if t["start"] <= day(f[0]) <= t["end"]]
            pts = clean([p for p in points if t["start"] <= day(p[0]) <= t["end"] and not any(f[0] <= p[0] <= f[1] for f in fl)])
            runs = [[]]
            for i, p in enumerate(pts):
                if i:
                    if any(f[0] >= pts[i - 1][0] and f[1] <= p[0] for f in fl):
                        runs.append([])
                    else:
                        total += km(pts[i - 1][1], p[1])
                runs[-1].append(p[1])
            for r in runs:
                legs += [dict(mode="road", pts=q) for q in split_hidden(r, hidden, radius_out)]
            for f in fl:
                total += km(f[2], f[3])
                line = [(f[2][0] + (f[3][0] - f[2][0]) * k / 200, f[2][1] + (f[3][1] - f[2][1]) * k / 200) for k in range(201)]
                legs += [dict(mode="air", pts=q) for q in split_hidden(line, hidden, radius_out)]
            if "window" in t:
                a, b = t["window"]
                inside = [p[1] for p in pts if a <= p[0].strftime("%Y-%m-%dT%H:%M") <= b]
                windowed = max(split_hidden(inside, hidden, radius_out), key=length, default=[])
        if not legs:
            sys.exit(f"Trip {t['id']}: no route left. Check its dates and the hidden places.")
        mode = t.get("mode", "road")
        longest = max((l for l in legs if l["mode"] == mode), key=lambda l: length(l["pts"]), default=max(legs, key=lambda l: length(l["pts"])))
        shot = windowed or middle(longest["pts"], t.get("shot_km", SHOT_KM))
        la, lo = [p[0] for p in shot], [p[1] for p in shot]
        box = t.get("box") or [round((min(la) + max(la)) / 2, 2), round((min(lo) + max(lo)) / 2, 2), HALF]
        shot = [p for p in shot if abs(p[0] - box[0]) < box[2] * 0.97 and abs(p[1] - box[1]) < box[2] * 0.97]
        if len(shot) < 2:
            sys.exit(f"Trip {t['id']}: fewer than 2 points inside its map box. Set a different window or box.")
        result[t["id"]] = dict(km=round(t.get("km", total)), mode=longest["mode"], legs=legs, box=box, raw=shot)
        print(f"{t['id']:14s} {result[t['id']]['km']:6d} km  {len(legs)} leg(s)  shot {length(shot):.0f} km")
    write("routes.json", result)
    print("total", sum(r["km"] for r in result.values()), "km ->", BUILD / "routes.json")


if __name__ == "__main__":
    main()
