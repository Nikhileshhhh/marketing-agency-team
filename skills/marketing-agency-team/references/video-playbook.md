# Video playbook

For vertical short video (Reels, Shorts, TikTok, stories, vertical ads). Longer YouTube videos follow the same logic with chapters.

## 1. The shape

| Part | Time in a 20-second film | Job |
|---|---|---|
| Stop | 0–2 s | something already happening; the first words on screen by 0.5 s |
| Promise | 2–4 s | why stay |
| Pay | 4–16 s | give it, in 3–5 beats, each a little better than the last |
| Ask or loop | 16–20 s | one action, or an ending that joins the beginning |

- **Start in the middle.** No logo opening, no "hi guys", no fade from black. Frame 0 is often the cover, so it has to be a finished picture: words fully there, not fading in.
- **Name the brand early and lightly**, in the scene rather than on a card.
- **Most people first meet it with the sound off.** It must make sense silent and be better with sound.
- **Length** is however long it stays interesting. 12–25 seconds suits most small-brand ideas.

### Stories that fit in 20 seconds

- *Transformation*: before, the turn, after. Show the turn; most people skip it.
- *One tip, proved*: say it, do it, show the result.
- *The wrong way*: do what everybody does, watch it fail, fix it.
- *A number travels*: a count, a price, a temperature, a clock carries the film.
- *A question from a real customer*, answered.
- *Making of*: hands, material, process, finished thing.

## 2. Movement

- **One thing moves at a time**, and what moves is what matters. Everything else holds still.
- Things have weight: quick start, soft landing (`outCubic`, `outExpo`). Straight-line movement looks mechanical. Bounce only if the brand is playful.
- **Movement means something.** Falls because it got colder, shrinks because it got cheaper. Fading and sliding everything up is the default nobody remembers.
- Falling, flying or scattered things keep out of the words' space, above all when they share a colour.
- Change something every 1.5–3 seconds: size, angle, colour, pace. Then hold once, on the best moment, and let it land.
- Cut on action. A hard cut is nearly always better than a fancy transition.
- Hold words long enough to read twice: about 0.35 s per word, and never less than 1 s.

## 3. Building it in HTML

Start from `assets/video-starter.html`. The rule is that `film.seek(t)` draws the whole frame for second `t`. No CSS transitions or animations, no `setTimeout`, no `Math.random()` without a seed.

- Work out the film as beats with start times in one list at the top, so timing can change in one place.
- Use `transform` and `opacity`. Set text once and move it, rather than rewriting it every frame.
- Numbers that count: use `font-variant-numeric: tabular-nums`, so they don't jitter.
- Keep words inside the pink line on the stills. The app covers the rest with buttons and captions.
- Look at `--stills-only` early and often. It takes seconds.

`assets/example/film.html` shows a finished film built this way. Learn how it's put together (one list of beats, a seeded scatter, a number that drives everything). Don't borrow its look.

Drawn graphics over real footage: make the page's background transparent and use it as the `overlay` in `edit.json`.

## 4. Filming with a phone

Give the person a list they can finish in 20 minutes:

- Hold it upright, clean the lens, stand with the window behind the camera, not behind the subject.
- Record each shot for 5 seconds longer than needed. Film everything twice: once wide, once close enough to be uncomfortable.
- Hands doing things beat faces saying things, if nobody likes being on camera.
- Voice: a quiet room with soft furnishings, phone a hand's width away, one sentence at a time.
- Six shots are enough: the place, the hands, the detail, the problem, the result, a person's reaction (who said yes to being filmed).

What they send goes to the video-editor: `references/editing-playbook.md`.

## 5. Sound

- Voice, music and effects are made here: `references/sound-playbook.md`.
- Even out loudness to about −14 LUFS. `edit_video.py` and `render_video.py --audio` do this.
- Captions always, in type large enough to read, not in the app's bottom zone. Check names and numbers by hand.
- Music: the app's own library for that type of account, or a track with a written licence. A trending song on a business account can be muted.
- Voice: the person's own is best. A generated voice may need a label; a copy of a real person's voice needs their written consent.

## 6. Last look

- [ ] Frame 0 works as a still
- [ ] It makes sense with no sound
- [ ] Every word can be read twice
- [ ] Nothing important outside the pink line
- [ ] The best moment has room to land
- [ ] The end asks for one thing, or loops
- [ ] The file plays: right length, 1080×1920, sound or silence as stated
