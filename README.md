# Marketing agency team

A Claude skill that works like a small marketing agency. Fifteen specialist roles plan a campaign, write it, design it, film it, edit it and check it, and hand back finished files.

![Six frames from a reel the skill cut from plain raw footage](docs/reel.jpg)
![Four carousel slides and an espresso offer post](docs/posts.jpg)

*Made by the skill for an invented fruit shop, from raw conveyor-belt footage and one photo of a cup.*

## Install

**In the Claude app (web or desktop)**

1. Open the Plugins page: [claude.ai/plugins](https://claude.ai/plugins).
2. Choose **Add**, then **Add marketplace**, and paste this address: `https://github.com/Nikhileshhhh/marketing-agency-team`
3. Add **marketing-agency-team** from the list.

If you don't see "Add marketplace", download [`marketing-agency-team.skill`](https://github.com/Nikhileshhhh/marketing-agency-team/raw/main/download/marketing-agency-team.skill) and choose **Add**, then **Upload plugin**. Code execution has to be on (Settings, then Capabilities).

**In Claude Code**

```
claude plugin marketplace add Nikhileshhhh/marketing-agency-team
claude plugin install marketing-agency-team@nikhileshhhh-marketing
```

**By cloning**

```
git clone https://github.com/Nikhileshhhh/marketing-agency-team
mkdir -p ~/.claude/skills
cp -r marketing-agency-team/skills/marketing-agency-team ~/.claude/skills/
```

## Try it

Start a new chat, attach what you have, and ask in plain words:

- "Make a reel for my cafe from this footage."
- "Make mine like this video." (attach the reference and your raw clips)
- "Take the wire out of this photo and put it on a clean background."
- "What should I post this month?"
- "Check this before I post it."

## What it does

| | |
|---|---|
| **Plan** | research, strategy, three real ideas to choose from, a brief, a content calendar, ad plans, search, emails |
| **Write** | posts, captions, scripts and ads, checked for length, wrong dates, and prices, ratings or promises without proof |
| **Design** | posts, carousels, stories and ad images, checked for size, contrast, cut-off text, and that every price is the approved one |
| **Edit photos** | light and colour, straighten, remove things, cut out, new or brand-coloured backgrounds |
| **Edit video** | finds the best moments, follows the subject, 26 transitions, speed changes, words behind a moving subject, new backgrounds, captions |
| **Match a reference** | reads its cuts, transitions, colour and beat, drafts your edit to match, then compares the two |
| **Sound** | English voice-over in 20 voices, original music in 10 styles, 47 sound effects, voice cleaning |
| **Check** | nothing is handed over until it passes: black or frozen frames, flashing, loudness, clipping, words you can't make out over the music, and more |

## What to know first

- **First use downloads open models from GitHub**, about 760 MB if you use everything. They're needed for voice-over, music, cut-outs, object removal and automatic captions. Some workspaces block this; in the Claude app you may need to allow GitHub under Settings, then Capabilities. The Free plan may not allow it. Everything else works without them.
- **On your own computer** you need Python 3.10 or newer and `ffmpeg`. See what's ready with `python skills/marketing-agency-team/scripts/check_setup.py`; add `--fetch` to get what's missing.
- **Video work is slow and uses more of your plan** than ordinary chat.
- **Voices are English only.** Designs and captions work in other languages, but the claim and speech checks read only English. They say so, and you'll need a native reader.
- **Claude can't hear.** Sound is checked by measurement and by having the speech read back. Listen once yourself before you post.
- **It can't** create footage that was never filmed, rescue very blurry clips, or promise results.

## Rules it keeps

No invented reviews, numbers or deadlines. No reshaped faces, swapped faces or copied voices. A reference gives timing and treatment, never its footage, music or characters. It never posts, spends or sends without your yes, and never overwrites your originals.

## What's inside

```
skills/marketing-agency-team/
  SKILL.md        how the team works
  agents/         15 roles
  references/     playbooks: design, video, editing, sound, platform sizes, rules
  scripts/        the tools that make and check the files
  assets/         brand pack, starters and a worked example
download/         the same skill as one file
tests/            quick checks on the skill itself
```

Changing the skill? Run `python tests/build_download.py`, then `python -m unittest discover tests`. It takes about 20 seconds and downloads nothing.

The scripts run on your machine or in Claude's workspace. Read them before you install, as you should with any skill.

## Licences

The skill is under the [MIT licence](LICENSE). It downloads these when needed, each under its own terms:

| For | What | Licence |
|---|---|---|
| Voice-over | Kokoro v1.0 | Apache 2.0 |
| Reading speech | NVIDIA Parakeet 110M | CC BY 4.0 |
| Voice cleaning | GTCRN | MIT |
| Cut-outs | IS-Net | Apache 2.0 |
| Removing objects | LaMa | Apache 2.0 |
| Finding faces | YuNet | MIT |
| Instruments | GeneralUser GS | free for any music, commercial included |

It also installs Python packages from PyPI, including eSpeak NG (GPL v3) for pronouncing unusual words.

Pictures above: fruit footage from [Intel's sample videos](https://github.com/intel-iot-devkit/sample-videos) (CC BY 4.0), recoloured and cut; coffee photo by Rachel Michetti, from scikit-image (CC0).
