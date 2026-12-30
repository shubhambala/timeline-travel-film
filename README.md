# Timeline travel film

Turn your Google Maps Timeline, or a simple list of places, into a vertical 3D travel film. The camera dives from space, flies along your real routes over real terrain, and cuts on the beat of your song.

![A glowing pink route through snowy mountains in Spiti](docs/img/hero.jpg)

Everything runs on your own computer with free tools: Python, Blender and FFmpeg. You can run the commands yourself or let [Claude Code](https://claude.com/claude-code) do it for you.

![The same view as bare terrain, with satellite images, with clouds, and with the route](docs/img/layers.jpg)

## Read this first

- **Your Timeline file is your full location history.** Never commit, post or share it. This repo ignores it by default, but always check before you push. See [Privacy](#privacy).
- **You need a strong PC.** The original 32-second film took 6 hours to render on an NVIDIA RTX 3060. Without a supported graphics card, Blender uses the processor, which is much slower.
- **Keep about 25 GB free** for map data and frames.
- This is a personal project, shared as it is. It isn't connected to Google, Anthropic or Blender.

## Set up

1. Install [Python 3.12](https://www.python.org/downloads/), [Blender 5.2 LTS](https://www.blender.org/download/lts/) and [FFmpeg](https://ffmpeg.org/download.html).
2. For an NVIDIA card, update the driver to 575 or newer.
3. Install the Python packages:

   ```
   pip install -r requirements.txt
   ```

4. Tell the tool where Blender is. On Windows PowerShell:

   ```
   $env:BLENDER = "C:\path\to\blender.exe"
   ```

   On macOS or Linux:

   ```
   export BLENDER=/path/to/blender
   ```

## Try the example

The example has two made-up trips and needs no Timeline file.

```
python tf.py prepare example
python tf.py draft example
```

`prepare` downloads map data and builds the 3D ground. `draft` makes a small, rough film at `example/out/draft.mp4`.

On my PC, `prepare` took about 15 minutes and `draft` about 7. Two full-quality frames from the example, made with `python tf.py stills example`:

![Two example frames: a pink route in Spiti and a teal route in South Goa](docs/img/example.jpg)

## Make your own film

1. Make a folder, such as `my-film`, and copy `example/project.json` into it.
2. **Hide your private places first.** Create `my-film/private/hide.json` with your home, family homes and anywhere else you stay often:

   ```json
   {"radius_km": 15, "places": [[12.34, 56.78], [23.45, 67.89]]}
   ```

3. Put your Timeline export in the folder and name it in `project.json`: `"timeline": "Timeline.json"`.
   - Android: Settings > Location > Location services > Timeline > Export Timeline data.
   - iPhone: in Google Maps, tap your profile picture and look in Settings for Export Timeline data.
4. List your trips in `project.json`.
5. Run the steps in order, and check the result of each one:

   | Command | What you get |
   |---|---|
   | `python tf.py beats my-film` | Tempo and first beat of your song, to fill in `project.json` |
   | `python tf.py prepare my-film` | Routes, map data, terrain and a privacy check |
   | `python tf.py draft my-film` | A rough film with the song, to check movement and timing |
   | `python tf.py stills my-film` | One full-quality picture per shot |
   | `python tf.py render my-film` | The full render. If it stops, run it again and it continues |
   | `python tf.py film my-film` | `out/film_song.mp4` and `out/film_silent.mp4` |

   After you change text, cameras or timing, run `python tf.py plan my-film`. If you only changed text, run `film` again. If you changed cameras or timing, delete the old frames for those shots and render again.

### project.json

| Setting | Meaning |
|---|---|
| `utc_offset` | Your time zone in hours, for the sun position. India is `5.5` |
| `timeline` | File name of your Timeline export. Leave it out if every trip has `waypoints` |
| `song` | `file`, `bpm`, `start` in seconds, and `gain_db` to lower a loud song |
| `text` | `hook` lines, `dive` question and `end` line. `{trips}` becomes the number of trips |
| `timing` | Length in beats of the `hook`, the `dive` from space and the `final` map |
| `fonts` | Optional `bold` and `regular` font files. Barlow Condensed suits this look |
| `logo` | Optional square PNG for the top-right corner |
| `clouds_date` | Day of the real satellite clouds in the view from space |

Each trip has:

| Setting | Meaning |
|---|---|
| `id` | Short name with letters, numbers and `_` only |
| `name`, `dates`, `color` | What appears on screen |
| `beats` | Length of the shot |
| `sun` | Local date and time for the light. Late afternoon looks best |
| `start`, `end` | Trip dates, when you use a Timeline |
| `window` | Optional start and end time of the stretch to show, such as `["2026-03-10T09:30", "2026-03-10T13:00"]` |
| `waypoints` | A list of `[latitude, longitude]` points, when you don't use a Timeline |
| `km` | Optional. Replaces the measured distance |
| `mode` | `road` (default) or `air` |
| `camera` | Optional. Overrides any camera or look value. See `DEFAULTS` in `src/plan.py` |

## Privacy

- Your Timeline file is only read on your computer. No route point is sent anywhere.
- Map servers do see **which areas** you download, about 60 km wide for each trip.
- Every route point within `radius_km` of a hidden place is removed. Lines are cut there too, so none crosses the hidden circle.
- With a Timeline, places Google has marked as home are hidden automatically. Family homes, offices and hotels are **not** found for you, so add them to `private/hide.json`.
- `check.py` measures every drawn line against every hidden place before each render, and stops if one is too close.
- The film shows the trips and dates you choose. If you post while travelling, people can tell you're away.
- Never commit `private/`, `build/`, `out/` or your Timeline export. `.gitignore` covers them, but run `git status` before every push.
- If you use Claude Code, the parts of your files that Claude reads are sent to Anthropic. Use `waypoints` if you don't want that.

## Use it with Claude Code

Claude Code needs a paid Claude plan. Open this folder in Claude Code and paste the prompt from [docs/PROMPT.md](docs/PROMPT.md). The skill in `.claude/skills/blender-map-film` teaches Claude the pipeline and the mistakes to avoid.

## Good to know

- Routes that cross the 180° meridian, and trips near the poles, aren't supported.
- Roads come from OpenStreetMap's main road classes. A trek or a small track shows as a straight line between road points.
- Land images are from 2016, so new roads and lakes may be missing.
- The iPhone Timeline format is supported but was only tested with made-up data.
- The final film was made on Windows. macOS and Linux should work, but aren't tested.

## Credits and licences

The code is under the [MIT licence](LICENSE). **Map data has its own licences, and you must credit it in your caption.** See [ATTRIBUTION.md](ATTRIBUTION.md).

Made by [@tech_travel_shubham](https://www.instagram.com/tech_travel_shubham/) with Claude Code.
