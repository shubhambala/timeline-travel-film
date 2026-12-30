---
name: blender-map-film
description: Make a ray-traced vertical travel-map film from a Google Timeline export or a list of places, using this repo's Blender pipeline (real terrain, satellite images, sun position, clouds, beat-synced cuts). Use for travel recaps on a map, route flyovers and orbit-to-ground dives.
---

# Blender map film

Use the pipeline in this repo. Don't write a new one. `README.md` lists the commands and every `project.json` setting.

## Order of work
1. Check the graphics card, free disk space (25 GB), Blender 5.2, FFmpeg and Python packages. Tell the user what's missing, and ask before you install or download anything.
2. Make a project folder. Ask for home, family homes and other private places, and write them to `private/hide.json` before you read any trips. Never repeat those coordinates in chat.
3. Show the trips you found, with dates and km, and let the user correct them.
4. Find the tempo with `beats`, and check it: kicks must land on the grid through the whole section.
5. Run `prepare`. It must end with `Closer than 15 km: 0` before you show any picture.
6. Run `draft` and check movement and timing. Then run `stills` and wait for approval.
7. Run `render` only after a clear yes. Say how long it will take, based on the time per frame of the stills.
8. Run `film`. Look at a contact sheet (`src/post.py sheet`), check the sound level, and give the user the credit lines from `ATTRIBUTION.md`.

## Rules learned
- **Privacy:** removing points near home isn't enough. A straight line across the gap still crosses the hidden circle, so split the route there. `routes.py` does this, so keep it that way.
- **Never commit** `private/`, `build/`, `out/` or a Timeline export. Check `git status` before each commit.
- **Licences:** EOX satellite images from 2018 onwards are non-commercial. Stay on the 2016 set for monetised pages.
- **Distance:** satellite detail is about 10 m per pixel, so keep the camera 13 km or more from its target.
- **Speed:** 4 to 9 km of travel per second at 20 km distance. Faster turns the ground to mush.
- **Clouds:** keep them off the front of the route. Flat clouds look real, and tall ones look like cones, so use `zs` of about 0.45.
- **Light:** a low sun, 15 to 30 degrees, looks best. If a trip was at night, use a daylight hour.
- **Text:** white, large, and away from the bottom 340 px and right 140 px, where Instagram puts its buttons.
- **Song level:** aim for about -14 LUFS. Set `gain_db` for loud songs.
- **Render time on an RTX 3060:** 3 to 9 s per frame without clouds, 15 to 55 s with clouds, at 32 samples. 64 samples looked the same.
- **Text changes never need a new render.** Run `film` again.
