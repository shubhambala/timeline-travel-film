# Prompt for Claude Code

1. Get a paid Claude plan. Claude Code isn't in the free plan.
2. Download this repo and open its folder in Claude Code.
3. Put your Timeline export and your song in the folder.
4. Fill in the [BRACKETS] below and paste the prompt.

```text
Make a vertical travel film from my trips in [YEAR].

FILES IN THIS FOLDER
- Trips: [TIMELINE FILE NAME, or paste a list of places and dates]
- Song: [SONG FILE NAME], use the part from [START] to [END]

OUTPUT
1080x1920, 30 fps, about 30 seconds, MP4. Give me one version with the song and one silent.

START HERE
This folder has a working pipeline. Read README.md and the blender-map-film skill, and use tf.py instead of writing a new one. Put my film in a new folder called my-film.

BEFORE YOU BUILD
1. Check my graphics card, free disk space and installed tools. Tell me honestly what this PC can do and how long the render will take.
2. List everything you want to download, with source, size and licence. Wait for my yes.
3. Show me the trips you found, with dates and km, so I can correct them.
4. Ask me any other questions in one go.

LOOK
- Use Blender with Cycles, on the GPU if there is one.
- Real terrain heights, real satellite images, a physical sky, soft shadows, 3D clouds, light haze and motion blur.
- Set the sun from the real date and place of each trip. Use a daylight hour.
- Keep the ground sharp wherever the camera goes low, including at the end of the dive.

STORY
1. Open with the strongest shots, one per beat, and a short hook: "[YOUR HOOK TEXT]"
2. Start in space and dive down to aircraft height.
3. Fly along one stretch of each trip. Show the place name, dates and a running km counter. Give each trip its own glowing colour.
4. End on all the routes together, with total km and number of trips.

MUSIC
Find the beats and test them against the actual drum hits. Put every cut and counter jump on a beat.

TEXT
Large, white and easy to read on a phone. Keep it clear of Instagram's buttons and caption area.

PRIVACY, MOST IMPORTANT
- Read my trip file only on this PC. Never upload it, copy it or send its coordinates to any website or map service.
- Put the hidden places in my-film/private/hide.json. Never commit private/, build/ or my trip file.
- Hide everything within 15 km of my home and of these places: [FAMILY OR FRIENDS' AREAS]. Also tell me about any other place where I stay often.
- Don't draw a line across a hidden area. Split the route there.
- Before you show me any image, measure the closest drawn point to each hidden place and show me the result. It must be more than 15 km.

MAP DATA
Use only sources whose licence allows my use: [PERSONAL or MONETISED]. Check the licence year of the satellite images. Write the exact credit lines for my caption.

HOW TO WORK
1. Show me one still frame per shot. Wait for my approval.
2. Make a fast, low-quality test with the song, so we can check the movement and beats.
3. Start the full render only after I say yes. Save every frame, so it can continue if it stops.
4. Check the finished video for broken frames, unreadable text and sound level before you give it to me.
5. At the end, save what you learned as a reusable skill, without my trip data in it.
```

## Feedback that helped

- "The hook is not strong enough. Show me three other openings."
- "The ground looks blurry here. Use sharper satellite images."
- "Change only the text. Keep the video the same."
- "Check render progress."
