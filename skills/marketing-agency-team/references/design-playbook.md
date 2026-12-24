# Design playbook

How to make a post that looks made *for this brand* and stops a thumb. Read it all before a first design; come back to the checks each time.

## 1. Find the look in the subject

Write down ten physical things from the brand's world: materials, tools, packaging, signs, tickets, handwriting, the light in the room, what's on the table. The palette, type and shapes come from that list. A bicycle repair shop has grease pencils, chalk marks on tyres, spoke patterns, enamel signs. None of that is "modern and clean", and all of it is theirs.

Then choose:

- **Two or three colours with jobs.** One owns most of the frame. One carries the ink. One appears rarely, on the thing that matters. Decide what each *means* here (hot/cold, before/after, theirs/ours) and stay true to it.
- **One typeface with character for the big words**, and a plain one for the small if you need it. Pick it for the subject: painted-sign, engineered, bookish, soft, loud. Fetch it with `get_font.py`. Check the weight and every character you need, including ₹ and the language's own script.
- **One kind of picture:** real photos, flat shapes, line drawing, screenshots or pure type. Mixing kinds is the quickest way to look unplanned.

## 2. Compose for a phone

A 1080-wide frame is seen at about 390 points wide. So on the 1080 canvas:

| Use | Size |
|---|---|
| The big words | 110–260 px, sometimes much more |
| Second level | 48–72 px |
| Small print that must be read | 34 px or more; never under 30 |
| Margin | 64–96 px, the same on every frame of a set |

- **One big thing.** Make it larger than feels polite. If two things compete, shrink one by half.
- **Off-centre is alive.** Centre only when symmetry *is* the idea. Try the big thing cropped by an edge, words hard against a margin, a wide empty side.
- **Leave space where the eye should rest**, not evenly around everything.
- **Line breaks are design.** Break where a voice would pause. Don't leave one word alone on the last line.
- **Overlap boldly or stay clear.** A comma just touching a drawing looks like a mistake. Nothing that is the same colour as the words may sit behind or near them.
- Tighten big type (`letter-spacing:-0.02em`, `line-height:0.9–1`). Loosen small type (`line-height:1.35`).

### Compositions to reach for

Choose by what the message *does*. Never use the same one twice running in a set.

- **Giant fact**: a number or word fills the frame, one small line explains it. For one surprising truth.
- **Object as page**: the frame *is* the receipt, ticket, thermometer, exam sheet. For a borrowed-object idea.
- **Split**: two halves disagree. For before/after, us/them. Uneven splits look better than halves.
- **Running strip**: one drawing continues across the carousel, so the swipe has a reason.
- **Close crop**: a photo so near it's almost abstract, words in the calm part.
- **List with a twist**: ordinary items, one of them wrong or funny.
- **Annotated picture**: a real photo or screenshot with handwritten-style notes pointing to what matters.
- **Quiet poster**: a tiny sentence in a sea of one strong colour. Needs a very good sentence.

## 3. Carousels

- **Frame 1** makes a promise or opens a question. It has to work alone: most people see nothing else.
- **Frame 2** pays something straight away. The app may show it to people who skipped frame 1, so it must make sense cold.
- **The middle**: one thought per frame, and vary the composition and the density. Loud, quiet, loud.
- **The last frame** asks for one thing. No "thanks for reading".
- 4 to 8 frames. If you can cut one, cut it.

## 4. Pictures without a photographer

1. The brand's own phone photos, cropped hard, with consistent light and colour.
   Footage counts too: take a sharp frame from their video (`ffmpeg -ss 12.4 -i raw.mp4 -frames:v 1 f.png`), cut it out with `edit_image.py`, and build the frame around it. When there's a reel, use the same set for the posts: same wall, same counter, same type.
2. Clean screenshots of the real product, large enough to read.
3. SVG shapes drawn from the subject. Simple, bold, a little imperfect. Vary sizes and angles; a perfect row of identical shapes looks generated.
4. Texture you can make honestly: halftone dots, paper grain, chalk, torn edges (SVG filters or CSS), lightly.
5. Licensed stock, as a last resort. Write down the source and licence.
6. AI-generated pictures, if the person has a tool and wants them. Not for the product itself, not for "customers", and labelled when realistic. Keep words out of the generated image; set them as real type.

## 5. The marks of careless machine work

Look for these in your own render, because everyone has learned to see them:

- everything centred, every frame the same layout
- a gradient, glow or blob that means nothing
- text sitting in rounded cards with soft shadows
- a small capital-letter label above each heading
- one word of the headline in a different colour for no reason
- cream with a delicate serif and a clay accent; black with one acid colour; purple-to-blue anything
- emoji or thin line icons standing in for pictures
- stock slogans, tiny grey body text, five ideas at once

Any of them can be right for a brand. They're wrong when they're what you'd have done for anybody.

## 6. The three looks

1. **Contact sheet, top rows, two seconds each.** What did you see first? Was it the message?
2. **Contact sheet, last row.** At grid size, is frame 1 still a shape and a word, or a smudge?
3. **Full size, slowly.** Edges, spacing, spelling, uneven margins, the ₹ sign, awkward line breaks.

Then remove one thing. Render again.

## 7. Other scripts

Hindi, Telugu, Tamil, Bengali, Arabic and others need their own typeface, more line height (1.3 or more even for big words) and no negative letter-spacing, which breaks joined letters. `get_font.py "Noto Sans Telugu" --subsets telugu latin` is a safe base; Baloo, Mukta, Hind and Anek families have more character. Have a native reader check the final image, not just the text.
