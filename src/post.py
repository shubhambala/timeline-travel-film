"""Step 8. Grade, text, km counter and encoding. Text changes only need this step, never a new render.

post.py video <frames folder> <out.mp4> [--height 1920] [--silent]
post.py stills <frames folder> <out folder> <frame,frame,...>
post.py sheet <frames folder> <out.jpg> [step]
"""
import argparse
import math
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import P, PROJECT, TRIPS, read

W, H = 1080, 1920
E = read("edit.json")
BPF = 60 / E["bpm"] * E["fps"]  # frames per beat
SHOTS, LOOK = sorted(E["shots"], key=lambda s: s["b0"]), E["defaults"]
FRAMES = round(E["beats"] * BPF)
KM = {n: r["km"] for n, r in read("routes.json").items()}
TOTAL = sum(KM.values())
TEXT = P.get("text", {})
WHITE = (250, 252, 255)
FALLBACK = ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"]


@lru_cache(256)
def font(kind, size):
    """kind = "bold" or "regular", from "fonts" in project.json; otherwise a bold system font."""
    names = [str(PROJECT / P["fonts"][kind])] if kind in P.get("fonts", {}) else []
    for n in names + FALLBACK:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def fit(text, kind, size, width):
    while size > 20 and font(kind, size).getlength(text) > width:
        size -= 2
    return font(kind, size)


def layer(lines):
    """[(text, font, (x, y), anchor)] -> colour, alpha and soft shadow arrays."""
    im, sh = Image.new("RGBA", (W, H)), Image.new("L", (W, H))
    for text, f, xy, anchor in lines:
        ImageDraw.Draw(im).text(xy, text, font=f, fill=(*WHITE, 255), anchor=anchor)
        ImageDraw.Draw(sh).text(xy, text, font=f, fill=255, anchor=anchor)
    s = np.array(sh, np.float32) / 255
    s = np.maximum(cv2.GaussianBlur(s, (0, 0), 5) * 0.75, cv2.GaussianBlur(s, (0, 0), 26) * 0.85)
    q = np.array(im, np.float32) / 255
    return q[..., 2::-1], q[..., 3:4], s.clip(0, 1)[..., None]


@lru_cache(32)
def words(kind):
    if kind == "hook":
        lines = TEXT.get("hook", ["MY YEAR", "ON A MAP"])
        return layer([(t, fit(t, "bold", 126, 800), (540, 640 + 130 * i), "ms") for i, t in enumerate(lines)])
    if kind == "dive":
        t = TEXT.get("dive", "HOW FAR?")
        return layer([(t, fit(t, "bold", 120, 800), (540, 1330), "ms")])
    big = f"{TOTAL:,} KM"
    small = TEXT.get("end", "{trips} TRIPS, 1 YEAR").format(trips=len(TRIPS))
    return layer([(big, fit(big, "bold", 196, 800), (540, 1450), "ms"), (small, fit(small, "regular", 70, 800), (540, 1534), "ms")])


@lru_cache(64)
def trip_name(i):
    name, dates = SHOTS[i]["text"]
    return layer([(name, fit(name, "bold", 150, 830), (72, 1392), "ls"), (dates, font("regular", 58), (76, 1244), "ls")])


@lru_cache(64)
def counter(km):
    t, f = f"{km:,}", font("bold", 112)
    return layer([(t, f, (72, 262), "ls"), ("KM", font("regular", 50), (88 + f.getlength(t), 262), "ls")])


@lru_cache(1)
def logo():
    if not P.get("logo"):
        return None
    im = cv2.imdecode(np.fromfile(PROJECT / P["logo"], np.uint8), cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 3:
        im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
    return cv2.resize(im, (120, 120), interpolation=cv2.INTER_AREA).astype(np.float32) / 255


def put(y, text, alpha=1.0, drop=0):
    colour, a, shadow = text
    if drop:
        colour, a, shadow = (np.roll(q, int(drop), 0) for q in (colour, a, shadow))
    y = y * (1 - shadow * 0.74 * alpha)
    return y * (1 - a * alpha) + colour * a * alpha


def shot_at(f):
    return next(i for i, s in enumerate(SHOTS) if round(s["b0"] * BPF) <= f < round(s["b1"] * BPF))


def km_at(f, i):
    """The counter jumps on every beat of a trip."""
    s = SHOTS[i]
    done = sum(KM[t["id"]] for t in SHOTS[:i] if "text" in t)
    beat = (f - round(s["b0"] * BPF)) / BPF
    ease = 1 - (1 - min(beat % 1 * BPF / 5, 1)) ** 3
    return round(done + KM[s["id"]] * min((int(beat) + ease) / (s["b1"] - s["b0"]), 1))


def filmic(x):
    return ((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)).clip(0, 1)


def grade(x, f, s):
    """HDR render -> graded picture: bloom that pulses on the beat, filmic curve, cool shadows, vignette, light grain."""
    blur, scale = cv2.GaussianBlur, x.shape[0] / H
    beat = (f - round(s["b0"] * BPF)) / BPF
    x = x * 2 ** (s.get("ev", LOOK["ev"]) + P.get("exposure", 0.15) + 0.32 * math.exp(-beat * 6))
    peak = x.max(2, keepdims=True)
    hot = x * np.clip((peak - 1.3) / 1.5, 0, 1)
    hot = hot * np.minimum(1, 9 / np.maximum(hot.max(2, keepdims=True), 1e-3))
    small = cv2.resize(hot, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    size = (x.shape[1], x.shape[0])
    bloom = sum(cv2.resize(blur(small, (0, 0), r * scale / 4), size) * w for r, w in ((7, 0.10), (26, 0.085), (90, 0.07)))
    x = x + bloom * (1 + 0.5 * math.exp(-(beat % 1) * 5))
    luma = (x @ np.array([0.0722, 0.7152, 0.2126], np.float32))[..., None]
    x = np.maximum(luma + (x - luma) * 1.10, 0) * 0.62
    peak = x.max(2, keepdims=True)
    vivid = 1 - x.min(2, keepdims=True) / np.maximum(peak, 1e-4)
    w = np.clip((vivid - 0.55) / 0.25, 0, 1) * np.clip((peak - 0.6) / 1.2, 0, 1)  # keep each route's hue when it glows
    y = filmic(x) * (1 - w) + (x / np.maximum(peak, 1e-4) * filmic(peak) * 0.94 + 0.06) * w
    y = y ** (1 / 2.2)
    mean = y.mean(2, keepdims=True)
    y = y + np.array([0.014, 0.002, -0.010], np.float32) * (1 - mean) ** 2 + np.array([-0.022, 0.002, 0.018], np.float32) * mean**2
    y = y + 0.10 * (y - 0.5) * (1 - np.abs(2 * y - 1))
    h, wd = y.shape[:2]
    yy, xx = np.mgrid[:h, :wd].astype(np.float32)
    edge = np.hypot((xx / wd - 0.5) * 0.9, yy / h - 0.5)
    y *= (1 - 0.67 * np.clip(edge - 0.28, 0, 1) ** 1.5)[..., None]
    grain = blur(np.random.default_rng(f).standard_normal((h, wd)).astype(np.float32), (0, 0), 0.75 * max(scale, 0.4))
    return (y + (grain / grain.std() * 0.008)[..., None] * (1 - 0.5 * mean)).clip(0, 1)


def frame(f, src):
    """Finished 1080x1920 BGR frame, or None if it isn't rendered yet."""
    i = shot_at(f)
    s, path = SHOTS[i], Path(src) / f"{SHOTS[i]['id']}_{f:04d}.npy"
    if not path.exists():
        return None
    x = np.nan_to_num(np.load(path).astype(np.float32)[..., ::-1], posinf=50).clip(0, 200)
    y = grade(x, f, s)
    if y.shape[0] != H:
        y = cv2.resize(y, (W, H), interpolation=cv2.INTER_CUBIC)
    local, length = f / BPF - s["b0"], s["b1"] - s["b0"]
    if s["id"].startswith("hook"):
        y = put(y, words("hook"))
    elif s["id"] == "dive":
        a = min(max((local - 1) / 0.4, 0), 1) * min(max((length - 1.5 - local) / 0.5, 0), 1)
        y = put(y, words("dive"), a) if a else y
    elif s["id"] == "final":
        q = min((local - length / 2) * BPF / 4, 1)
        y = put(y, words("end"), q, (1 - q) ** 2 * 24) if q > 0 else y
    else:
        q = min((f - round(s["b0"] * BPF) + 1) / 3, 1)
        y = put(put(y, counter(km_at(f, i))), trip_name(i), q, (1 - q) ** 2 * 18)
    if logo() is not None:
        a = logo()[..., 3:] * 0.7
        y[130:250, 900:1020] = y[130:250, 900:1020] * (1 - a) + logo()[..., :3] * a
    return (y.clip(0, 1) * 255 + 0.5).astype(np.uint8)


def video(src, out, height, silent):
    song, wd, secs = P["song"], height * 9 // 16, FRAMES / E["fps"]
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{wd}x{height}", "-r", str(E["fps"]), "-i", "-"]
    if song.get("file") and not silent:
        fades = f"volume={song.get('gain_db', 0)}dB,afade=t=in:d=0.02,afade=t=out:st={secs - 0.25}:d=0.25"
        cmd += ["-ss", str(song.get("start", 0)), "-t", str(secs), "-i", str(PROJECT / song["file"]), "-map", "0:v", "-map", "1:a", "-af", fades, "-c:a", "aac", "-b:a", "256k"]
    cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    last, missing = np.zeros((H, W, 3), np.uint8), 0
    with ThreadPoolExecutor(6) as ex:
        for i in range(0, FRAMES, 24):
            for y in ex.map(lambda f: frame(f, src), range(i, min(FRAMES, i + 24))):
                missing += y is None
                last = last if y is None else y
                p.stdin.write((last if height == H else cv2.resize(last, (wd, height), interpolation=cv2.INTER_AREA)).tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg failed")
    print(f"{out}: {FRAMES} frames, {missing} missing (a missing frame repeats the one before it)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("video", "stills", "sheet"))
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("extra", nargs="?")
    ap.add_argument("--height", type=int, default=H)
    ap.add_argument("--silent", action="store_true")
    a = ap.parse_args()
    if a.mode == "video":
        return video(a.src, a.out, a.height, a.silent)
    if a.mode == "stills":
        Path(a.out).mkdir(parents=True, exist_ok=True)
        for f in map(int, a.extra.split(",")):
            y = frame(f, a.src)
            if y is not None:
                cv2.imencode(".jpg", y, [1, 94])[1].tofile(Path(a.out) / f"f{f:04d}_{SHOTS[shot_at(f)]['id']}.jpg")
        return
    cells = [cv2.resize(y, (270, 480), interpolation=cv2.INTER_AREA) for f in range(0, FRAMES, int(a.extra or 1)) if (y := frame(f, a.src)) is not None]
    cells += [np.zeros((480, 270, 3), np.uint8)] * (-len(cells) % 8)
    cv2.imencode(".jpg", np.vstack([np.hstack(cells[i : i + 8]) for i in range(0, len(cells), 8)]), [1, 90])[1].tofile(a.out)


if __name__ == "__main__":
    main()
