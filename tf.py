"""Timeline travel film. One command per step:

  python tf.py beats   <project>     find the song's tempo
  python tf.py prepare <project>     routes, map downloads, terrain, plan and privacy check
  python tf.py plan    <project>     redo only the plan after you change text, cameras or timing
  python tf.py stills  <project>     one full-quality frame per shot, to approve
  python tf.py draft   <project>     whole film, small and rough, with the song
  python tf.py render  <project>     the full render. Takes hours; run it again to resume
  python tf.py film    <project>     encode the finished frames, with the song and silent

Options: --blender PATH (or the BLENDER variable), --samples N, --shots a,b
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PREPARE = ["routes", "fetch", "snap", "geo", "globe", "plan", "check"]


def python(name, *args):
    print(f"== {name}", flush=True)
    if subprocess.run([sys.executable, str(ROOT / "src" / f"{name}.py"), *map(str, args)]).returncode:
        sys.exit(f"Stopped at step '{name}'. Fix the problem above and run the command again.")


def blender(exe, script, *args):
    """Run a script in Blender. Blender returns 0 even when a script fails, so look for the error text too."""
    cmd = [exe, "-b", "--factory-startup", "-P", str(ROOT / "src" / script), "--", *map(str, args)]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail, failed = [], False
    for line in p.stdout:
        tail = (tail + [line])[-25:]
        failed |= line.startswith("Traceback")
        if line.startswith("FRAME"):
            print(line.rstrip(), flush=True)
    if p.wait() or failed:
        sys.exit("Blender failed:\n" + "".join(tail))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("beats", "prepare", "plan", "stills", "draft", "render", "film"))
    ap.add_argument("project", type=Path)
    ap.add_argument("--blender", default=os.environ.get("BLENDER") or shutil.which("blender"))
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--shots", default="")
    a = ap.parse_args()
    if not (a.project / "project.json").exists():
        sys.exit(f"No project.json in {a.project}")
    os.environ["TF_PROJECT"] = str(a.project.resolve())
    sys.path.insert(0, str(ROOT / "src"))
    import config

    if a.step == "beats":
        return python("beats")
    if a.step == "prepare":
        for name in PREPARE:
            python(name)
        return
    if a.step == "plan":
        python("plan")
        return python("check")

    out = a.project / "out"
    out.mkdir(exist_ok=True)
    full = config.FRAMES / "full"
    if a.step == "film":
        python("post", "video", full, out / "film_song.mp4")
        return python("post", "video", full, out / "film_silent.mp4", "--silent")
    if not a.blender:
        sys.exit("Blender not found. Pass --blender PATH or set the BLENDER variable.")
    python("check")
    if not (config.CACHE / "cloud_c.vdb").exists():
        print("== clouds", flush=True)
        blender(a.blender, "clouds.py")
    E = config.read("edit.json")
    per_beat = 60 / E["bpm"] * E["fps"]
    pick = set(a.shots.split(",")) - {""}
    shots = [(s["id"], round(s["b0"] * per_beat), round(s["b1"] * per_beat)) for s in E["shots"] if not pick or s["id"] in pick]
    if a.step == "stills":
        middle = [(n, (f0 + f1) // 2) for n, f0, f1 in shots]
        for n, f in middle:
            blender(a.blender, "film.py", n, f, full, a.samples, 100)
        return python("post", "stills", full, out / "stills", ",".join(str(f) for _, f in middle))
    draft = a.step == "draft"
    frames = config.FRAMES / ("draft" if draft else "full")
    for n, f0, f1 in shots:
        if len(list(frames.glob(f"{n}_[0-9][0-9][0-9][0-9].npy"))) < f1 - f0 or draft:
            blender(a.blender, "film.py", n, "all", frames, 8 if draft else a.samples, 28 if draft else 100)
    if draft:
        python("post", "video", frames, out / "draft.mp4", "--height", 960)


if __name__ == "__main__":
    main()
