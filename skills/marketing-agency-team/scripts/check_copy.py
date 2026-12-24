#!/usr/bin/env python3
"""Check a campaign's words before anyone designs around them.

  python check_copy.py copy.json --brand brand-pack.md
  python check_copy.py --facts "their message, or a file"     before you start: do the days and dates they gave you agree?

copy.json: {"items":[{"id":"01","platform":"instagram","overlay":["Text on the image"],"caption":"...","hashtags":["#one"],
  "claims":[{"text":"Delivered in 30 minutes","proof":"dispatch log, Nov 2026"}]}]}
Other fields by platform: title, description (youtube); text (x, linkedin, threads, whatsapp); headlines[], descriptions[] (google_search);
primary, headline (meta_ad); subject, preheader, body (email).
"""
import argparse, json, re, sys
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
    (r"(?<!\w)#1\b|\bno\. ?1\b|\bnumber one\b|\bthe best\b|\b(india|world|city|country)['’]?s (best|top|leading|no)\b|\bleading\b|\bworld[- ]class\b", "ranks you first"),
    (r"\bcures?\b|\btreats?\b|\bheals?\b|\bclinically\b|\bdoctor[- ]recommended\b|\bmiracle\b|\bdetox\b", "makes a health claim"),
    (r"\b(double|triple) your\b|\bget rich\b|\bpassive income\b|\bassured returns?\b", "makes a money claim"),
    (r"\bselections?\b.{0,20}\b(sure|assured)\b|\btoppers?\b|\brank(ers?)? 1\b", "makes an exam-result claim"),
    (r"\bonly \d+ (left|seats?|spots?)\b|\blast chance\b|\bends (today|tonight)\b", "uses urgency; it has to be true"),
]
TELLS = [r"\bunlock\b", r"\belevate\b", r"\bgame[- ]chang", r"\bdive in\b", r"\bin today['’]s (fast|digital|world)", r"\bseamless", r"\bunleash\b", r"\btransform your\b",
         r"\bsay goodbye to\b", r"\blook no further\b", r"\bnot just\b.{1,40}\bit['’]?s\b", r"\btake your .{1,25} to the next level\b", r"\brevolution"]


def flat(v):
    return v if isinstance(v, list) else [v] if v else []


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("copy", nargs="?"); a.add_argument("--brand"); a.add_argument("--facts", help="any text or text file"); a = a.parse_args()
    if a.facts:
        try: t = Path(a.facts).read_text(encoding="utf-8")
        except (OSError, ValueError): t = a.facts
        f = S.check_dates(t); S.report(f) if f else print("No day and date that disagree."); sys.exit(1 if any(l == "FAIL" for l, _ in f) else 0)
    if not a.copy: S.fail("give copy.json, or --facts")
    brand = S.load_brand(a.brand)
    try:
        items = json.loads(Path(a.copy).read_text(encoding="utf-8"))["items"]
    except (json.JSONDecodeError, KeyError) as e:
        S.fail(f"{a.copy} is not the expected shape: {e}")
    proofs = " | ".join(str(p.get("claim", "")) for p in brand.get("proof", []) if p.get("evidence")).lower()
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
                if hard and len(v) > hard:
                    say("FAIL", f"{field} is {len(v)} characters; the limit is {hard}: \"{v[:50]}\"")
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
        backed = proofs + " | " + " | ".join(str(c.get("text", "")) for c in it.get("claims", []) if c.get("proof")).lower()
        for lvl, m in S.check_dates(everything): say(lvl, m)
        if S.PLACEHOLDER.search(everything):
            say("FAIL", f"placeholder left in: \"{S.PLACEHOLDER.search(everything).group(0)}\"")
        for b in brand.get("banned", []):
            if b and re.search(rf"(?<!\w){re.escape(b.lower())}(?!\w)", low):
                say("FAIL", f"uses a word this brand has banned: \"{b}\"")
        for rx, why in RISKY:
            for m in re.finditer(rx, low):
                if m.group(0) not in backed:
                    say("FAIL", f"\"{m.group(0)}\" {why}. Prove it in claims, or cut it.")
        for m in re.finditer(r"(?:₹|rs\.? ?|\$|€|£)?\d[\d,.]*(?: ?%|\+|x\b| ?(?:lakh|crore|k|million|users|customers|students|people|orders|reviews|stars?)\b)", low):
            if m.group(0).strip() not in backed:
                say("WARN", f"the figure \"{m.group(0).strip()}\" has no proof listed in claims")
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
    out = list(dict.fromkeys(out))
    print(f"{len(items)} item(s) read.")
    sys.exit(1 if S.report(out) else 0)


main()
