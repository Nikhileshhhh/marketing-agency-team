#!/usr/bin/env python3
"""Check a campaign's words before anyone designs around them.

  python check_copy.py copy.json --brand brand-pack.md
  python check_copy.py --facts "their message, or a file"     before you start: do the days and dates they gave you agree?
  python check_copy.py copy.json --calendar calendar.csv      the posting plan too: real dates, no clashes, captions that match copy.json

copy.json: {"items":[{"id":"01","platform":"instagram","overlay":["Text on the image"],"caption":"...","hashtags":["#one"],
  "claims":[{"text":"Delivered in 30 minutes","proof":"dispatch log, Nov 2026"}]}]}
Other fields by platform: title, description (youtube); text (x, linkedin, threads, whatsapp); headlines[], descriptions[] (google_search);
primary, headline (meta_ad); subject, preheader, body (email).
Prices, ratings, promises and customers' words need proof: in that item's claims, or in the brand pack's "proof" list.
"""
import argparse, csv, datetime as dt, io, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _studio as S

# (field, hard limit, length shown before "more" or a cut)   Checked December 2026: see references/platform-specs.md
LIMITS = {
    "instagram": [("caption", 2200, 125)], "facebook": [("caption", 63206, 125)], "tiktok": [("caption", 4000, 100)],
    "youtube": [("title", 100, 60), ("description", 5000, 150)], "youtube_short": [("title", 100, 40), ("description", 5000, 150)],
    "linkedin": [("text", 3000, 200)], "x": [("text", 280, None)], "threads": [("text", 500, None)], "whatsapp": [("text", 1024, None)],
    "google_search": [("headlines", 30, None), ("descriptions", 90, None)],
    "meta_ad": [("primary", None, 125), ("headline", None, 40)], "meta_reel_ad": [("primary", None, 40), ("headline", None, 55)],
    "email": [("subject", None, 45), ("preheader", None, 90)],
}
TAGS = {"instagram": 5, "tiktok": 5, "youtube": 15, "youtube_short": 15, "linkedin": 5, "x": 2, "threads": 1, "facebook": 3}
RISKY = [
    (r"\bguarantee[ds]?\b|\b100 ?%|\brisk[- ]?free\b|\bno[- ]risk\b", "promises certainty"),
    (r"(?<!\w)#1\b|\bno\. ?1\b|\bnumber one\b|\b(india|world|city|country|town)['’]?s (best|top|leading|no|favou?rite)\b|\bleading\b|\bworld[- ]class\b", "ranks you first"),
    # "the best biryani in town" is a claim; "the best part of Sunday" is how people talk
    (r"\bthe best\b(?! (?:part|bit|thing|things|way|ways|time|times|day|days|moment|moments|kind|seat|of both|of luck|one is|version of))", "ranks you first"),
    (r"\bcures?\b|\bheals?\b|\bclinically\b|\b(?:doctor|dermatologist|dentist)[- ](?:recommended|approved)\b|\bmiracle\b|\bdetox\b", "makes a health claim"),
    (r"\btreat(?:s|ed|ing|ment for)?\s+(?:\w+\s+){0,2}(?:acne|pain|aches?|arthritis|diabetes|cancer|anxiety|depression|stress|insomnia|eczema|psoriasis|dandruff|hair ?(?:fall|loss)|infections?|allerg\w+|asthma|migraines?|disease|symptoms?|thyroid|pcos|pcod|blood pressure|cholesterol|wrinkles)\b", "makes a health claim"),
    (r"\b(?:lose|drop|shed|burn|gain)\s+(?:up to\s+)?\d+[\d.]*\s?(?:kgs?|kilos?|lbs?|pounds?|inch(?:es)?|cm)\b", "promises a change to someone's body"),
    (r"\b(double|triple) your\b|\bget rich\b|\bpassive income\b|\bassured returns?\b|\bguaranteed returns?\b", "makes a money claim"),
    (r"\bselections?\b.{0,20}\b(sure|assured)\b|\btoppers?\b|\brank(ers?)? 1\b", "makes an exam-result claim"),
    (r"\bonly \d+ (left|seats?|spots?)\b|\blast chance\b|\bends (today|tonight)\b|\b(?:only a )?few (?:seats?|spots?|pieces?|slots?)? ?left\b|\blimited (?:time|period|stock|seats?|edition|offer)\b|\bselling (?:out )?fast\b|\balmost (?:gone|sold out)\b|\bwhile (?:stocks?|suppl(?:y|ies)) lasts?\b|\bhurry\b", "uses urgency; it has to be true"),
    (r"\brated \d(?:\.\d)?\b|\b\d(?:\.\d)?\s?(?:/ ?5\b|out of 5\b|stars?\b|★|⭐)|(?:★|⭐){3,}", "quotes a rating"),
    (r"\b(?:trusted|loved|used|chosen|recommended) by (?:over |more than |nearly )?(?:\d[\d,.]*|hundreds|thousands|lakhs|crores|millions|everyone|experts|doctors|professionals)\b", "says how many people chose you"),
]
# "It changed my life!" - Priya, Pune      Someone's words with a name under them
QUOTED = re.compile(r"[\"“]([^\"”\n]{12,240})[\"”]\s*(?:\n\s*)?[-–—~]\s*([A-Z][\w.]+(?:[ ,]+[A-Z][\w.]+){0,3})")
UNIT = r"%|\+|x\b| ?(?:lakh|crore|k|million|users|customers|students|people|orders|reviews|stars?|minutes|mins|hours|hrs|days|weeks|years)\b"
MONEY = re.compile(r"(?:₹|\brs\.? ?|\binr ?|\$|€|£)\s?\d(?:[\d,]*\d)?(?:\.\d+)?(?: ?(?:lakh|crore|k|million|m)\b)?")
TELLS = [r"\bunlock\b", r"\belevate\b", r"\bgame[- ]chang", r"\bdive in\b", r"\bin today['’]s (fast|digital|world)", r"\bseamless", r"\bunleash\b", r"\btransform your\b",
         r"\bsay goodbye to\b", r"\blook no further\b", r"\bnot just\b.{1,40}\bit['’]?s\b", r"\btake your .{1,25} to the next level\b", r"\brevolution"]


def flat(v):
    return v if isinstance(v, list) else [v] if v else []


def plain(s): return re.sub(r"\s+", " ", re.sub(r"(?<=\d),(?=\d)", "", re.sub(r"\b(?:rs\.?|inr) ?(?=\d)", "₹", str(s).lower()))).replace("₹ ", "₹").strip()


def proven(bit, backed):
    """Is this exact wording or figure in the proof? '5%' is not proven by '25%', nor '₹49' by '₹499'."""
    b = plain(bit); return bool(b) and bool(re.search(rf"(?<![\w.]){re.escape(b)}(?![\w]|\.\d)" if b[-1].isalnum() else rf"(?<![\w.]){re.escape(b)}", plain(backed)))


def x_length(t):
    """X counts every link as 23, and emoji, ₹ and Chinese or Japanese letters as 2."""
    t = re.sub(r"https?://\S+", "x" * 23, t); return sum(1 if ord(c) <= 4351 or 8192 <= ord(c) <= 8205 or 8208 <= ord(c) <= 8223 or 8242 <= ord(c) <= 8247 else 2 for c in t)


def calendar(path, items):
    """A post on the wrong day, two at once, or a caption nobody approved."""
    F = []; bad, look = (lambda m: F.append(("FAIL", m))), (lambda m: F.append(("WARN", m)))
    try: rows = list(csv.DictReader(io.StringIO(Path(path).read_text(encoding="utf-8-sig"))))
    except (OSError, ValueError) as e: S.fail(f"{path} can't be read: {e}")
    if not rows: S.fail(f"{path} has no rows")
    lost = [c for c in ("date", "time", "platform", "id", "job", "caption", "status") if c not in rows[0]]
    if lost: S.fail(f"{path} has no column called {', '.join(lost)}. The shape is in references/templates.md")
    by = {str(it.get("id")): it for it in items}; seen, past, jobs = {}, dt.date.today(), []
    for n, r in enumerate(rows, 2):
        g = lambda k: str(r.get(k) or "").strip(); at = f"[line {n} {g('id') or '?'}]"; day = None
        if not any(str(v or "").strip() for k, v in r.items() if k not in ("date", "time", "status")): continue      # a gap left open on purpose
        try: day = dt.date.fromisoformat(g("date"))
        except ValueError: bad(f"{at} \"{g('date')}\" isn't a date. Write it as 2027-01-17")
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", g("time")): bad(f"{at} \"{g('time')}\" isn't a time. Write it as 18:30")
        status = g("status").lower()
        if status not in ("draft", "approved", "posted"): bad(f"{at} status is \"{g('status')}\"; use draft, approved or posted")
        if day and day < past and status != "posted": bad(f"{at} {day} has already passed")
        k = (g("date"), g("time"), g("platform").lower())
        if day and k in seen: bad(f"{at} goes out at the same minute as line {seen[k]} on {k[2]}")
        seen.setdefault(k, n)
        for l, m in S.check_dates(g("caption")): F.append((l, f"{at} {m}"))
        if S.PLACEHOLDER.search(g("caption")): bad(f"{at} placeholder left in: \"{S.PLACEHOLDER.search(g('caption')).group(0)}\"")
        it = by.get(g("id")); said = " ".join((flat((it or {}).get("caption")) or flat((it or {}).get("text")) or [""])[0].split())
        if items and not it: bad(f"{at} there is no item {g('id') or 'with that id'} in copy.json, so nobody has checked its words")
        elif said and g("caption") and not " ".join(g("caption").replace("\\n", " ").split()).startswith(said): bad(f"{at} the caption isn't the one in copy.json. Copy it across again")
        if "ai_label" in r and not g("ai_label"): look(f"{at} ai_label is empty; write yes or no")
        if day: jobs.append((day, g("time").zfill(5), n, g("job").lower()))
    jobs.sort()
    for p, q in zip(jobs, jobs[1:]):
        if p[3] == q[3] == "act": look(f"lines {p[2]} and {q[2]} are two 'act' posts in a row; put something useful between them")
    print(f"{len(jobs)} post(s) in {path}" + (f", {jobs[0][0]:%a %d %b %Y} to {jobs[-1][0]:%a %d %b %Y}." if jobs else "."))
    return F


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("copy", nargs="?"); a.add_argument("--brand"); a.add_argument("--facts", help="any text or text file"); a.add_argument("--calendar", help="calendar.csv, checked against copy.json"); a = a.parse_args()
    if a.facts:
        try: t = Path(a.facts).read_text(encoding="utf-8")
        except (OSError, ValueError): t = a.facts
        f = S.check_dates(t); S.report(f) if f else print("No day and date that disagree."); sys.exit(1 if any(l == "FAIL" for l, _ in f) else 0)
    if not a.copy and a.calendar: sys.exit(1 if S.report(calendar(a.calendar, [])) else 0)
    if not a.copy: S.fail("give copy.json, or --facts")
    brand = S.load_brand(a.brand)
    try:
        items = json.loads(Path(a.copy).read_text(encoding="utf-8"))["items"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        S.fail(f"{a.copy} is not the expected shape: {e}")
    proofs = " | ".join(str(p.get("claim", "")) for p in brand.get("proof", []) if p.get("evidence"))
    out, firsts = [], {}
    for it in items:
        i, pf = it.get("id", "?"), it.get("platform", "")
        say = lambda lvl, m: out.append((lvl, f"[{i} {pf}] {m}"))
        if pf not in LIMITS:
            say("WARN", f"platform not in the checker; known: {', '.join(LIMITS)}")
        for field, hard, soft in LIMITS.get(pf, []):
            vals = flat(it.get(field))
            if not vals:
                say("WARN", f"no {field}")
            for v in vals:
                size = x_length(v) if pf == "x" else len(v)
                if hard and size > hard:
                    say("FAIL", f"{field} is {size} characters{' the way X counts them' if pf == 'x' else ''}; the limit is {hard}: \"{v[:50]}\"")
                elif soft and field in ("title", "subject", "headline", "preheader", "primary") and len(v) > soft:
                    say("WARN", f"{field} is {len(v)} characters and is cut after about {soft}: \"{v[:50]}\"")
        if pf == "google_search":
            h, d = len(flat(it.get("headlines"))), len(flat(it.get("descriptions")))
            if h < 3 or d < 2: say("FAIL", f"a search ad needs at least 3 headlines and 2 descriptions; this has {h} and {d}")
        tags = flat(it.get("hashtags")) + re.findall(r"#\w+", " ".join(flat(it.get("caption")) + flat(it.get("text"))))
        if pf in TAGS and len(set(tags)) > TAGS[pf]:
            say("FAIL" if pf == "instagram" else "WARN", f"{len(set(tags))} hashtags; {'Instagram allows' if pf == 'instagram' else 'keep to'} {TAGS[pf]}")
        words = {k: flat(it.get(k)) for k in ("overlay", "caption", "text", "title", "description", "headlines", "descriptions", "primary", "headline", "subject", "preheader", "body", "script", "cta")}
        everything = " \n ".join(x for v in words.values() for x in v)
        low = everything.lower()
        backed = proofs + " | " + " | ".join(str(c.get("text", "")) for c in it.get("claims", []) if c.get("proof"))
        for lvl, m in S.check_dates(everything): say(lvl, m)
        if S.PLACEHOLDER.search(everything):
            say("FAIL", f"placeholder left in: \"{S.PLACEHOLDER.search(everything).group(0)}\"")
        if S.MERGE.search(everything):
            say("WARN" if pf in ("email", "whatsapp", "sms") else "FAIL", f"\"{S.MERGE.search(everything).group(0)}\" is a mail-merge slot" + ("; send yourself one first and see that it fills in" if pf in ("email", "whatsapp", "sms") else ", which only a mailing tool fills in"))
        for b in brand.get("banned", []):
            if b and re.search(rf"(?<!\w){re.escape(b.lower())}(?!\w)", low):
                say("FAIL", f"uses a word this brand has banned: \"{b}\"")
        for rx, why in RISKY:
            for m in re.finditer(rx, low):
                if not proven(m.group(0), backed):
                    say("FAIL", f"\"{m.group(0).strip()}\" {why}. Prove it in claims, or cut it.")
        for m in QUOTED.finditer(everything):
            if not proven(m[1], backed) and not proven(m[2], backed):
                say("FAIL", f"\"{m[1][:40]}...\" is given as {m[2]}'s own words. List it in claims with where they said it and that they agreed, or cut it. Never write one.")
        for m in MONEY.finditer(low):
            if not proven(m.group(0), backed):
                say("FAIL", f"the price \"{m.group(0).strip()}\" isn't in the brand pack or this item's claims. Check it with the person, then list it")
        for m in re.finditer(rf"(?<![\w.,₹$€£])\d(?:[\d,.]*\d)?(?:{UNIT})", low):
            if not proven(m.group(0), backed) and not any(re.search(rx, m.group(0)) for rx, _ in RISKY):
                say("WARN", f"the figure \"{m.group(0).strip()}\" has no proof listed in claims")
        letters = [c for c in everything if c.isalpha()]
        if len(letters) > 20 and sum(ord(c) > 591 for c in letters) > .3 * len(letters):
            say("WARN", "much of this isn't in the Latin alphabet, and the claim check reads English only. Go through its promises, prices and superlatives yourself, and ask a native reader")
        for c in it.get("claims", []):
            if not str(c.get("proof", "")).strip():
                say("FAIL", f"claim without proof: \"{str(c.get('text'))[:60]}\"")
        for rx in TELLS:
            m = re.search(rx, low)
            if m: say("WARN", f"\"{m.group(0)}\" reads as machine-written; say the plain thing")
        if everything.count("—") > 1: say("WARN", "several long dashes; most people don't type them")
        ov = " ".join(words["overlay"][:1]).lower().strip(" .!?")
        cap = (words["caption"] or words["text"] or [""])[0]
        first = re.split(r"[\n.!?]", cap.strip())[0].lower().strip()
        if ov and first and (ov == first or (len(ov) > 12 and ov in first)):
            say("WARN", "the caption opens by repeating the image. Let the image stop people and the caption add something.")
        if first and first in firsts:
            say("WARN", f"opens exactly like item {firsts[first]}")
        firsts.setdefault(first, i)
        for o in words["overlay"]:
            if len(o.split()) > 16: say("WARN", f"{len(o.split())} words in one block on an image: \"{o[:40]}...\"")
    # one campaign, one set of facts
    allw = [(it.get("id", "?"), " ".join(str(x) for k, v in it.items() if k not in ("claims", "hashtags", "id", "platform") for x in flat(v))) for it in items]
    days = {}
    for i, t in allw:
        for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", t.lower()): days.setdefault(f"{int(m[1] or m[4])} {(m[2] or m[3]).capitalize()}", set()).add(str(i))
    if len(days) > 1: out.append(("WARN", "different dates appear: " + "; ".join(f"{d} in {', '.join(sorted(v))}" for d, v in days.items()) + ". Is each one meant?"))
    if a.calendar: out += calendar(a.calendar, items)
    out = list(dict.fromkeys(out))
    print(f"{len(items)} item(s) read.")
    sys.exit(1 if S.report(out) else 0)


main()
