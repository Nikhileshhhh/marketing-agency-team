# Editing playbook

For work that starts from what the person already has: photos, raw video, or a video they want to match.
Contents: 1 Photos · 2 Raw video · 3 Matching a reference · 4 Craft of the cut · 5 Making plain footage look like the brand · 6 An `edit.json` to start from · 7 What these tools can't do

Commands run as `python <skill>/scripts/<name>.py`. Originals are never changed.

## 1. Photos

`edit_image.py --look photo.jpg` reads the photo. `edit_image.py --help-edit` lists every step. Steps go in a list, in order:

| They ask | Steps that usually do it |
|---|---|
| "Make it look professional" | `straighten`, `tone` auto, one local fix (`tone` with `"where":"subject"` or a box), `crop`, `sharpen` .35 |
| Product on a clean background | `tone` auto, `cutout` with `"keep":"largest"`, `crop` with `fill` .5–.7 and `room` for words, `background` with a colour or gradient and `"shadow":"soft"` |
| Take something out | `heal` with a box or polygon that covers the thing *and its shadow*. Small and tight beats large |
| Dark or yellow indoor photo | `white` on something that was white, `tone` with shadows .3 and highlights -.2, `denoise` .3 |
| Food | `white` first, `tone` exposure +.15, temperature +.1, vibrance .15, a little `sharpen`. Never blue shadows |
| A person | `tone` on `"faces"` +.15, `soften_skin` .2 at most, `background` with `"blur":18`. Shape is never touched |
| Several photos as one set | finish one, then `match` the others to it at .6 |
| Same set as the reel | `backdrop` with the same `tint` or `areas` you used in the film |
| Poster, label or screen in a scene | `place` with the four corners. It keeps the surface's own light |
| Photo of a page, a menu, a shop sign at an angle | `perspective` with four corners |
| Wide photo needed as a tall post | `crop` first. Only if that loses the subject, `extend`, and only over plain wall, table or sky |

To find places (0 to 1 across and down), open the photo and estimate, run the step, look, and move the numbers. Two or three rounds is normal.

**Look for these after every edit:** a halo round the cut-out; a shadow with no object, or the reverse; repeated texture in a healed patch; grey whites; plastic skin; sky with bands; a crop through a joint, a word or a logo.

## 2. Raw video

1. `study.py --raw a.mp4 b.mov photo.jpg --out study`: every file's best moments with times, faults (soft, shaky, dark, blown out), what is said, and a sheet to open. HDR phone video, sideways clips and uneven frame rates are handled.
2. Look at every sheet. Write beside each number what is happening.
3. Decide the one-sentence story, the length, and the shape: vertical unless they said otherwise.
4. Talking? `study.py --tighten talk.mp4 --size 1080x1920 --out edit.json` does the first cut, cleans the voice and writes the captions. Then read the words, and take out repeats and detours by deleting clips *and their words*.
5. Write or adjust `edit.json` (section 6). Get the sound from the sound designer: voice, then music with `--hits` on your big moments, then move cuts onto its beats.
6. `edit_video.py edit.json --out video/film.mp4 --stills` → look → `--draft` → look → full.
7. `final_check.py video/film.mp4 --for reel --script audio/script.txt` → open the sheet.

**Framing.** `"focus":"auto"` finds faces, or else the thing that stands out, and follows it. When it follows the wrong thing, give points: `"focus":[[0,.3,.5],[1.5,.7,.5]]`. When the whole width matters (a group, a screen, a pitch), use `"extend"` if the surroundings are plain, or `"fit":"blur"`.

**Small footage.** A 720p landscape clip cropped to a tall frame is enlarged more than twice and looks soft. Say so, keep it on screen for less time, or use `"fit":"blur"`.

## 3. Matching a reference

**Study.** `study.py reference.mp4 --out study` gives shots, cuts, transitions, camera moves, colour, tempo, beats, loudness, words, and three pictures. In testing it found about 95 of every 100 changes of shot, usually to the exact frame, and named the kind correctly for about 96 of those. So look at the transitions sheet yourself, above all where it says "check by eye", and correct the JSON if it's wrong.

**Then write what no tool can.** In `reference.md`:

- *Opening:* what is on screen at 0.0 s, and what question it plants
- *Turn:* the second when things change, and how you know
- *Rhythm:* fast, slow, fast? Where does it hold?
- *Transitions:* which, and what each one means (a new place, a surprise, a joke)
- *Camera and framing:* how close, how high, what moves
- *Light and colour:* time of day, warm or cold, hard or soft, what colour keeps coming back
- *Type:* size, weight, place, how words arrive, how long they stay
- *Sound:* music mood, what the effects do, where it goes quiet
- *It works because…* one sentence

**Match.**

1. `study.py --raw …` on their footage.
2. Music at the reference's tempo: `make_sound.py music --style … --bpm <its bpm> --length <its length> --hits <its big moments> --out audio/music.wav`.
3. `study.py --match study/reference.json --with study/raw.json --music audio/music.beats.json --out edit.json`.
4. **Recast it.** The draft matches movement and light. You choose for meaning: their opening must plant *their* question.
5. Write captions in the reference's manner with their own words, in `captions` or in an `overlay` page.
6. Render, then `study.py --compare reference.mp4 video/film.mp4 --out study`.

**Close enough means:** same length; every cut within 0.12 s; the same kind of transition at each turn; cuts on the beat as often as the reference; and side by side, the two rows of pictures feel like the same hand. `eye` lines (light, colour) depend on what was filmed. Don't force a white kitchen to look like a dark garage.

**If their footage can't do it,** say which shots are missing and how to film each one with a phone: "slot 4 needs a close-up of hands, two seconds, moving left to right".

**What you may take:** timing, structure, kinds of transition, camera ideas, the colour treatment. **What you may not:** footage, music, voice, characters, logos, exact lines, or a layout so close that people would think the same brand made it.

## 4. Craft of the cut

**Which transition, and when.** Straight cuts are the default. Each of the others says something:

| Transition | Says | Watch out |
|---|---|---|
| `whip-*` | and then, quickly, somewhere else | the next shot should move the same way |
| `zoom-in`, `zoom-out` | go inside; step back | twice in a film is plenty |
| `dissolve` | time passes | sleepy in a fast film |
| `dip-black`, `dip-white` | one chapter ends | leave a beat of quiet |
| `flash` | a hit, a photo, a memory | never several in a row; it can harm people |
| `push-*`, `slide-*` | next item in a list | keep one direction |
| `circle`, `wipe`, `blinds`, `ink`, `light-leak`, `glitch`, `spin`, `blur` | style. Use only if it belongs to this subject | one kind per film |

Length: 0.2–0.35 s for quick ones, 0.4–0.8 s for soft ones.

**Without a transition you can still:** cut on movement; match a shape or a position between two shots; let the sound lead (`"sound_lead":.4`) or trail (`"sound_tail":.5`); use `"punch":[[t,1.12]]` on a beat; use `"ramp"` to race to a moment and then slow down on it.

**Speed.** 60 fps footage slows to half cleanly. 30 fps footage needs in-between pictures made up, which is fine for steady movement and poor for hands and water. Below .4 looks false.

**Colour.** Set `"fix":"auto"` on each clip, then compare neighbours. One `look` for the whole film, gently.

**Hold.** After the best moment, give it a second longer than feels comfortable.

## 5. Making plain footage look like the brand

This is where ordinary clips turn into a campaign, and it costs a few lines. Think of the frame as a set you can paint: wall, counter, sky, floor.

**Paint the set.** Give the background the brand's colours and leave the subject exactly as filmed. `tint` keeps the real light, texture and shadows, so it still looks filmed:

```json
{"src":"raw/fruit.mp4","in":40.6,"dur":2.0,
 "backdrop":{"areas":[{"from":0,"to":0.648,"tint":"#FFF6E5"},{"from":0.648,"to":1,"tint":"#1F4D3A"}]},
 "extend":0.72,"extend_y":0.36,
 "behind":[{"text":"5 am","x":0.05,"y":0.27,"size":380,"color":"#E4572E","font":"Shrikhand","weight":400,"at":0.2,"in":"wipe"}]}
```

- **`areas`** split the picture by height. Find where the wall meets the floor on a still and use that number. One colour for everything: `"backdrop":{"tint":"#1F4D3A"}`.
- **`behind`** puts words between the subject and the background, so real things pass in front of them. It is the quickest way to make type and footage feel like one picture. One to three words, very large. Let the subject cover part of a letter, never the meaning. For anything richer, give it an HTML page with `window.film`, timed from the start of the clip.
- **`extend`** puts a wide clip in a tall frame without cropping in hard: the picture fills that share of the height and its plain edges carry on above and below. For walls, tables, sky and studio backgrounds. If the subject is cut by the top of the picture, keep that edge at the top of the frame (`extend_y` = half of `extend`).
- **`place`** lifts the subject out and sets it down where your layout wants it, at the size you want, with a soft shadow. Works for clips and photos: `{"src":"photos/cup.jpg","dur":1.8,"backdrop":{"color":"#1F4D3A"},"place":[0.55,0.62],"subject_size":0.36,"shadow":"soft","behind":[{"text":"50","x":0.02,"y":0.28,"size":640}]}`
- **A new place behind a person or product:** `{"color":…}`, `{"image":…}`, `{"blur":22}`, `{"dim":0.4}`. In a crowded picture, point at the right one with `subject_box`.
- The first run looks for the subject about three times a second, roughly 12 seconds of work for each second of film on a small computer. The result is kept, so later renders are quick. Get the cut right first, then add this.
- Use the same set for the whole film and for the posts. That is what makes it a campaign.

Changing what's behind someone must not change what the film claims: no famous places they weren't in, no fuller shop, no bigger crowd.

## 6. An `edit.json` to start from

```json
{"size":[1080,1920],"fps":30,"look":"warm","brand":"../../brand-pack.md","safe":"reel",
 "clips":[
  {"src":"raw/pour.mp4","in":3.2,"dur":1.4,"fix":"auto","punch":[[0.4,1.1]]},
  {"src":"raw/hands.mp4","in":10.0,"dur":2.0,"fix":"auto","to":{"type":"whip-left","dur":0.3}},
  {"src":"raw/shop.mov","in":1.0,"dur":2.5,"ramp":[[0,2.5],[0.8,1]],"fix":"auto","sound":0.4},
  {"src":"photos/cake.jpg","dur":2.0,"zoom":[1.0,1.08]}],
 "captions":{"words":"audio/voice.words.json","style":"pop","font":"Inter"},
 "voice":[{"file":"audio/voice.wav","at":0.2}],
 "music":{"file":"audio/music.wav","under_voice":-15},
 "sfx":[{"name":"pour","at":0.0,"gain":-4},{"name":"ding","at":5.9}],
 "auto_sfx":true,"loudness":-14}
```

If the voice starts at 0.2, give `captions` `"at":0.2` as well. Titles, prices and end cards go in an `overlay` page: a copy of `assets/video-starter.html` with a transparent background.

Changed only the sound? `edit_video.py edit.json --out video/film.mp4 --sound-only` keeps the picture and takes seconds.

## 7. What these tools can't do

Say so early, and offer the nearest thing:

- **Make new footage, or add objects or people that weren't filmed.** That needs a connected image or video generator.
- **Separate things that look alike:** glass on glass, smoke, a crowd, very fast blur. Look at the stills. If the edge isn't clean, use a tint or a blur instead of a new background.
- **Pin a title to a moving object** automatically. You can place it by hand in the overlay, second by second.
- **Rescue focus or big blur.** Sharpening helps edges only.
- **Speak other languages.** The built-in voices are for English. For another language, record a person, or use a connected voice tool. Then give `--language` to `final_check.py`, and type the captions with their times yourself: word times read from non-English speech are guesses.
- **Change faces or bodies, swap faces, or copy voices.** We don't do these.
