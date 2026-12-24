# Sound playbook

Contents: 1 Spotting · 2 Voice · 3 Music · 4 Effects · 5 Levels · 6 Checking without ears

## 1. Spotting

Before making a single sound, list the film: time, what happens, what we should feel, what we hear. Mark one place for silence.

```
0.0  hand slams the lid        jolt       slam, then nothing for 0.4 s
0.5  title                     curious    music enters
4.0  the reveal                yes!       riser ends here, impact, music lifts
9.6  price                     trust      music drops under, voice alone
```

## 2. Voice

**Write for the ear.** Short sentences. One idea in a breath. About 2.3 words a second, so 20 seconds holds 40 to 45 words with room to breathe. Say prices and times the way people do. The last word of a line is the one that rings, so put the point there.

**Choose** by audition on the real first line, not by description. `heart` and `michael` are the safe choices. British: `emma`, `george`. English with an Indian lilt: `alpha`, `omega`; listen first, because they were trained mainly on Hindi. A calm subject wants a calm voice even if the picture is quick.

**Direct** in the script, one breath per line:

```
[at 0.2] You've been cutting onions wrong.
[0.5] [slow] Cold water. Thirty seconds.
[at 9.6] Knives from ₹499, at the corner of MG Road.
```

- The tool reads every line back and reports words that were lost or changed. Reword that line, change the pace, or teach the name with `--names`.
- Names, places and brands: always check them. `--try-names "Baner=bahner|bah-nair|baanayr"` shows how each spelling sounds and what a listener would hear, so you can choose once. (One spelling of that road turns into a rude word.) Then use `--names "Baner=bahner"`, or write the sounds yourself: `--names "Baner=/bˈɑːneɹ/"`.
- Over 170 words a minute, cut words. Don't speed it up.
- Writes `voice.words.json`, which drives the captions.

**A recorded voice** almost always beats a made one. `--clean` takes out hiss, hum and room, evens the level, and compares it with the script. It can't fix a voice recorded two metres away in a tiled kitchen; ask for another take.

**Labels.** A generated voice may need an AI label where it's published. See `rules-and-claims.md`.

## 3. Music

Made from scratch, so there is nothing to license and nobody to credit.

| Feeling wanted | Style | bpm |
|---|---|---|
| launch, shop, good news | upbeat | 108–124 |
| food, family, handmade | warm | 84–100 |
| studying, café, behind the scenes | lofi | 74–86 |
| app, gadget, how-to | tech | 100–118 |
| fashion, sport, confident | trap | 68–78 (feels double) |
| a story, a big reveal | cinematic | 72–92 |
| pets, children, mistakes | playful | 104–126 |
| festival, Indian food, local shop | desi | 94–112 |
| health, money, teaching | calm | 70–84 |
| the problem, before the answer | tension | 80–100 |

- Pass the film's length and up to three `--hits`. The tool picks the tempo that puts them on a beat, lifts there, and prints how far off each one is. Then **move the cuts to the beats** in `.beats.json`, not the other way round.
- Don't like it? Change `--seed` before you change the style.
- `--end ring` finishes on a chord, `cut` stops dead (good before a last line), `fade` is for loops.
- Tension into upbeat, joined on the reveal, tells a whole story by itself.
- A trending song can only be added by the person, inside the app, from the library their account may use.

## 4. Effects

`make_sound.py list` has 47. In `edit.json` name them directly: a whoosh peaks on `at`, a riser ends on it, everything else starts on it.

- **Real first:** pour, sizzle, chop, page, shutter, ice. Then **movement:** whoosh, swish. Then **weight:** impact, boom, hit. Then **small signs:** pop, ding, coin, message.
- Build a big moment from three: something low (`boom`), something with edge (`hit`), something high (`sparkle`), and quiet for a third of a second before it.
- `auto_sfx` adds a soft sound to every moving transition. Turn it off if you're placing your own.
- The same effect more than three times in a row turns into a joke. Vary it with `"seed"`, or stop.

## 5. Levels

The editor mixes to about −14 LUFS with peaks under −1 dB, which is what the apps expect.

- Voice is always on top. Music sits about 15 dB under it (`"under_voice":-15`) and comes back up in the gaps.
- Effects under speech: `"gain":-6` or more.
- The clip's own sound at .2 to .4 under everything makes a film feel real. At 0 it feels like an advert.

## 6. Checking without ears

You can't hear, so prove what you can:

- `final_check.py` measures loudness, peaks, clicks, dead air, one-sided or cancelling stereo, and has the finished mix read back: if the reader can't make out the words over the music, a person on a bus can't either.
- It understands English only. For anything else, `final_check.py film.mp4 --for reel --language hindi` checks the levels and leaves the words. They have NOT been checked then, so someone who speaks the language listens to the whole film before it goes out.
- What it can't judge: whether the voice is likeable, whether the music suits the brand, whether a laugh lands. **Tell the person, and ask them to listen once on the phone's own speaker before posting.**
