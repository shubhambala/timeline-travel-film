"""Step 6. Turn project.json into build/edit.json: every shot's timing (in beats), camera, sun, clouds and colour.

Good defaults come from the route direction and terrain. Override any value for one trip with "camera": {...} in
project.json, or for the whole film with "look": {...}. DEFAULTS lists every setting.
"""
import math

import numpy as np

from config import CACHE, FPS, P, TRIPS, read, write
from geo import load

DEFAULTS = dict(
    dist=20, pitch=27, az=0, fov=58, roll=0, side=0, ahead=0.14,  # camera: km from target, degrees down, compass direction
    u0=0.3, km=12, smooth_km=5, ridge=False, ease=1.5,  # route: where on it the shot starts (0-1), km travelled
    lift=0.06, width=0.036, glow=26, pulse=1.6, shutter=0.4,  # route line and motion blur
    clouds=[], cloud_amb=[0.62, 0.72, 0.92], cloud_glow=0.045, vol_bounces=8, vol_biased=False, vol_step=1.0,
    haze_km=48, scale_h=2.6, fog_color=[0.33, 0.47, 0.70], fog_sun=[1.25, 0.86, 0.56], fog_gain=1.15,
    sat=1.0, albedo=1.9, tex_gamma=1.0, tint=[1, 1, 1], water=[0.006, 0.03, 0.045], water_tex=0.25, water_rough=0.22,
    sky_alt=3000, aerosol=1.0, sky_gain=0.24, sky_cam=0.12, sun_gain=9, ev=0.0,
)
PALETTE = ["#38E0F9", "#38F999", "#F938CC", "#F9387F", "#BF38F9", "#5138F9", "#38F9E6", "#385EF9", "#38F95E", "#3892F9", "#F338F9", "#8538F9", "#F93865"]
rgb = lambda h: [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]


def bearing(path, a, b):
    """Compass direction from fraction a to fraction b of a path."""
    p, q = path[int(a * (len(path) - 1))], path[int(b * (len(path) - 1))]
    return math.degrees(math.atan2((q[1] - p[1]) * math.cos(math.radians(p[0])), q[0] - p[0])) % 360


def ground_light(trip):
    """Lower the ground brightness where the satellite image is already bright, such as snow or desert."""
    t = load(CACHE / f"tex/{trip}_0.png", -1)[::16, ::16].astype(np.float32) / 255
    land = (t[..., :3] ** 2.2).max(2)[t[..., 3] < 0.5]
    return round(float(np.clip(0.8 / max(np.percentile(land, 90), 0.01), 0.95, 2.0)), 2) if land.size else 1.9


def trip_camera(i, trip, path, beats, beat_s):
    heights = np.load(CACHE / f"dem/{trip['id']}_in.npy", mmap_mode="r")[::40, ::40]
    top, mountains = float(np.percentile(heights, 99)) / 1000, float(np.ptp(np.percentile(heights, [2, 98]))) > 900
    az = bearing(path, 0.25, 0.75)
    cam = dict(albedo=ground_light(trip["id"]), az=[az - 8, az + 8], km=round(min(14, max(4, 5.5 * beats * beat_s)), 1))
    if mountains:
        cam.update(ridge=True, pitch=[31, 26])
    if trip.get("mode") == "air":
        cam.update(arc=8, dist=24, pitch=20)
    # clouds sit ahead of the camera and to one side, so they don't cover the route
    a = math.radians(az + (28 if i % 2 else -28))
    cam["clouds"] = [dict(v="bac"[i % 3], at=[round(30 * math.sin(a), 1), round(30 * math.cos(a), 1)], z=round(top + 0.9, 1), zs=0.45, rot=40 * i)]
    return {**cam, **P.get("look", {}), **trip.get("camera", {})}


def main():
    R, paths = read("routes.json"), read("shots.json")
    bpm = P["song"]["bpm"]
    timing = {**dict(hook=8, dive=8, final=8), **P.get("timing", {})}
    shots, cams = [], {}

    def add(id, b0, b1, geo, color, cam, **more):
        shots.append(dict(id=id, geo=geo, b0=b0, b1=b1, color=rgb(color), **{**cam, **more}))

    colors = {t["id"]: t.get("color", PALETTE[i % len(PALETTE)]) for i, t in enumerate(TRIPS)}
    for i, t in enumerate(TRIPS):
        cams[t["id"]] = dict(sun=t["sun"], **trip_camera(i, t, paths[t["id"]], t.get("beats", 3), 60 / bpm))
    order = P.get("hook_order") or [t["id"] for t in TRIPS]
    for b in range(timing["hook"]):  # one quick, closer shot per beat
        n = order[b % len(order)]
        turn = 14 * (b // len(order))
        az = cams[n]["az"][0] if isinstance(cams[n]["az"], list) else cams[n]["az"]
        close = dict(az=[az + 12 + turn, az + 20 + turn], u0=0.55, km=5, dist=15, pitch=21)
        add(f"hook{b + 1}", b, b + 1, n, colors[n], {**cams[n], **close})
    b = timing["hook"]
    if timing["dive"]:
        first = cams[TRIPS[0]["id"]]
        start = lambda k: (lambda v: v[0] if isinstance(v, list) else v)(first.get(k, DEFAULTS[k]))
        orbit = dict(dist=[15000, start("dist")], pitch=[84, start("pitch")], pp=3.0, az=[start("az") - 108, start("az")], fov=[40, 58], target=[[350, 250, -300]])
        add("dive", b, b + timing["dive"], "dive", colors[TRIPS[0]["id"]], first, orbit=orbit, limb=5, space_amb=0.12, shutter=0.25)
        b += timing["dive"]
    for t in TRIPS:
        n = t.get("beats", 3)
        add(t["id"], b, b + n, t["id"], colors[t["id"]], cams[t["id"]], text=[t["name"], t.get("dates", "")])
        b += n
    if timing["final"]:
        k = read("final.json")["box"][2] / 16.5  # camera distances were tuned on a map 33 degrees wide
        orbit = dict(dist=[1500 * k, 3700 * k], pitch=[48, 60], az=[-6, 3], fov=[52, 52], target=[[0, -350 * k, 0], [0, -700 * k, -90 * k]])
        look = dict(limb=5, space_amb=0.35, width=4.6 * k, glow=9, haze_km=60 * k, albedo=1.7, u0=0, km=1, clouds=[], water_tex=0.6)
        add("final", b, b + timing["final"], "final", "#FFFFFF", dict(sun=TRIPS[-1]["sun"][:11] + P.get("final_time", "16:20:00")), orbit=orbit, **look)
        b += timing["final"]
    boxes = {n: r["box"] for n, r in R.items()}
    boxes["dive"], boxes["final"] = boxes[TRIPS[0]["id"]], read("final.json")["box"]
    write("edit.json", dict(bpm=bpm, fps=FPS, beats=b, utc_offset=P.get("utc_offset", 0), defaults=DEFAULTS, boxes=boxes, shots=shots))
    print(f"{len(shots)} shots, {b} beats, {b * 60 / bpm:.1f} s, {round(b * 60 / bpm * FPS)} frames")


if __name__ == "__main__":
    main()
