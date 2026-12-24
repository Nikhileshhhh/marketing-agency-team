"""Shared helpers for render_posts.py and render_video.py: browser start-up, brand
variables, and the checks that catch what a tired eye misses at phone size."""
import base64, io, json, os, re, shutil, sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):      # a Windows pipe uses an old code page that has no ₹ and no Hindi
    if hasattr(_s, "reconfigure"): _s.reconfigure(encoding="utf-8", errors="replace")

# TBD, TODO and XX count only in capitals and on their own: "todo" is Spanish for "all", and XXL is a size.
PLACEHOLDER = re.compile(r"(?i:lorem ipsum)|\b(?:TBD|TODO)\b|(?i:\[(?:your|insert|name|brand|price|date|link)[^\]]*\])|(?<![A-Za-z])XX+(?![A-Za-z])%?|(?i:\bexample\.com\b)|<(?i:your|insert|name|brand|price|date|link|phone|address|city)\b[^<>\n]{0,30}>")
MERGE = re.compile(r"\{\{?\s*[A-Za-z_][\w .|'\"-]*\}?\}")      # {first_name}: right in a mailing tool, wrong anywhere else


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def load_brand(path):
    """Read the first ```json block of a brand pack (or a plain .json file)."""
    if not path:
        return {}
    text = Path(path).read_text(encoding="utf-8")
    if path.endswith(".json"):
        return json.loads(text)
    m = re.search(r"```json\s*(.*?)```", text, re.S)
    if not m:
        fail(f"{path} has no ```json block. See assets/brand-pack-template.md.")
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as e:
        fail(f"The json block in {path} does not parse: {e}")


def brand_css(brand):
    rows = [f"--c-{k}:{v};" for k, v in (brand.get("colors") or {}).items() if v]
    for role, f in (brand.get("fonts") or {}).items():
        fam = f.get("family") if isinstance(f, dict) else f
        if fam:
            rows.append(f'--f-{role}:"{fam}";')
        if isinstance(f, dict) and f.get("weight"):
            rows.append(f"--w-{role}:{f['weight']};")
    return ":root{" + "".join(rows) + "}" if rows else ""


def brand_js(css):
    """Apply the brand colours before any script on the page runs, so drawing code can read them."""
    return f"(()=>{{const s=new CSSStyleSheet();s.replaceSync({json.dumps(css)});document.adoptedStyleSheets=[s]}})()"


def open_browser(p, w, h, scale=1):
    """Use Playwright's own Chromium if it is there, else a system Chrome."""
    args = ["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb"]
    tried = []
    for exe in [None] + [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge")] + [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]:
        if exe is not None and (not exe or not os.path.exists(exe)):
            continue
        try:
            b = p.chromium.launch(executable_path=exe, args=args) if exe else p.chromium.launch(args=args)
            c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)
            return b, c.new_page()
        except Exception as e:
            tried.append(str(e).splitlines()[0])
    fail("No browser could start. Install one with: pip install playwright && playwright install chromium\n  " + "\n  ".join(tried))


def need(mod, pip):
    try:
        return __import__(mod)
    except ImportError:
        fail(f"Python package '{pip}' is missing. Install it with: pip install {pip}")


# Runs in the page. Returns every visible piece of text with its box, size and colour.
COLLECT = r"""
(root) => {
  const R = root.getBoundingClientRect(), out = [], fams = {};
  const cv = document.createElement('canvas').getContext('2d');
  const has = f => { if (f in fams) return fams[f];
    const s = 'mwiQ&019 अఆ'; const w = x => { cv.font = '72px ' + x; return cv.measureText(s).width; };
    return fams[f] = ['monospace','serif','sans-serif'].some(g => w(`"${f}",${g}`) !== w(g)); };
  const lacks = (f, t) => [...new Set([...t])].filter(c => { if (/[\s\p{Extended_Pictographic}\p{M}\uFE0F\u200D]/u.test(c)) return false;
    const w = g => { cv.font = `72px "${f}",${g}`; return cv.measureText(c).width; }; return Math.abs(w('monospace') - w('serif')) > 0.5; }).join(' ');
  const generic = /^(serif|sans-serif|monospace|cursive|fantasy|system-ui|ui-[a-z-]+|-apple-system)$/i;
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const n = walk.currentNode, t = n.textContent.replace(/\s+/g,' ').trim(); if (!t) continue;
    const el = n.parentElement, cs = getComputedStyle(el);
    if (['STYLE','SCRIPT','TITLE','DESC'].includes(el.tagName.toUpperCase())) continue;
    let o = 1; for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const s = getComputedStyle(e); o *= +s.opacity; if (s.display === 'none' || s.visibility === 'hidden') o = 0; }
    if (o < 0.35) continue;
    const g = document.createRange(); g.selectNodeContents(n); const b = g.getBoundingClientRect();
    if (b.width < 1 || b.height < 1) continue;
    const svg = el.namespaceURI.includes('svg'); let k = 1;
    if (svg) { const m = el.getScreenCTM && el.getScreenCTM(); if (m) k = Math.hypot(m.a, m.b); }
    else { const w = el.offsetWidth, r = el.getBoundingClientRect(); const tf = cs.display !== 'inline' && w ? r.width / w : 1; k = tf > 0.05 ? tf : 1; }
    const first = cs.fontFamily.split(',')[0].replace(/["']/g,'').trim();
    out.push({ text: t.slice(0,90), x: b.left-R.left, y: b.top-R.top, w: b.width, h: b.height,
      size: parseFloat(cs.fontSize) * k, weight: +cs.fontWeight || 400, color: svg ? (cs.fill === 'none' ? cs.stroke : cs.fill) : cs.color,
      deco: !!el.closest('[data-decor]'), bleed: !!el.closest('[data-bleed]'),
      font: first, fontOk: generic.test(first) || has(first), lacks: generic.test(first) || !has(first) ? '' : lacks(first, t) });
  }
  const imgs = [...root.querySelectorAll('img')].filter(i => !i.complete || !i.naturalWidth).map(i => i.getAttribute('src'));
  return { W: R.width, H: R.height, items: out, broken: imgs };
}"""

HIDE_TEXT = "*{color:transparent!important;-webkit-text-fill-color:transparent!important;-webkit-text-stroke-color:transparent!important;text-shadow:none!important}svg text,svg tspan{fill:transparent!important;stroke:transparent!important}"

# Shares of the frame to keep clear: top, right, bottom, left.
SAFE = {
    "feed": (0.03, 0.04, 0.03, 0.04),
    "story": (0.14, 0.06, 0.20, 0.06),
    "reel": (0.14, 0.13, 0.22, 0.06),       # organic: a working margin, no platform publishes one
    "reel-ad": (0.14, 0.13, 0.35, 0.06),    # Meta's published margins for ads, plus the right-hand buttons
    "none": (0, 0, 0, 0),
}


def _rgb(s):
    n = [float(v) for v in re.findall(r"[\d.]+", s or "")]
    return n[:3] if len(n) >= 3 else None


def _lum(c):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(v / 255) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(a, b):
    a, b = sorted((_lum(a), _lum(b)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def lint(info, bare_png, safe, label):
    """Return [(level, message)] for one frame. bare_png = the same frame with its text hidden."""
    from PIL import Image
    im = Image.open(io.BytesIO(bare_png)).convert("RGB")
    W, H = info["W"], info["H"]
    kx, ky = im.width / W, im.height / H
    unit = min(W, 1080) / 1080 if W < H * 1.2 else W / 1920
    out = check_dates(" ".join(i["text"] for i in info["items"]))
    for src in info["broken"]:
        out.append(("FAIL", f"image did not load: {src}"))
    t, r, b, l = SAFE.get(safe, SAFE["feed"])
    missing = set()
    for it in info["items"]:
        q = f'"{it["text"][:44]}"'
        if PLACEHOLDER.search(it["text"]):
            out.append(("FAIL", f"placeholder text left in: {q}"))
        if not it["fontOk"] and it["font"] not in missing:
            missing.add(it["font"])
            out.append(("FAIL", f'font "{it["font"]}" is not installed or loaded, so a fallback is showing. Use get_font.py.'))
        if it.get("lacks"):
            out.append(("FAIL", f'"{it["font"]}" has no character for: {it["lacks"]} (in {q}). Pick a typeface or subset that has it.'))
        if it["deco"]:
            continue
        size = it["size"] / unit
        if size < 24:
            out.append(("FAIL", f"{q} is {size:.0f}px on a 1080 frame: unreadable on a phone. Use 30 or more."))
        elif size < 30:
            out.append(("WARN", f"{q} is {size:.0f}px on a 1080 frame: small on a phone."))
        x0, y0, x1, y1 = it["x"], it["y"], it["x"] + it["w"], it["y"] + it["h"]
        if not it["bleed"]:
            if x0 < -2 or y0 < -2 or x1 > W + 2 or y1 > H + 2:
                out.append(("FAIL", f"{q} runs off the frame. Mark it data-bleed if that is the idea."))
            elif x0 < W * l - 2 or x1 > W * (1 - r) + 2 or y0 < H * t - 2 or y1 > H * (1 - b) + 2:
                out.append(("WARN", f"{q} sits outside the '{safe}' safe area; the app's buttons may cover it."))
        c = _rgb(it["color"])
        box = (max(0, int(x0 * kx)), max(0, int(y0 * ky)), min(im.width, int(x1 * kx) + 1), min(im.height, int(y1 * ky) + 1))
        if c and box[2] > box[0] + 1 and box[3] > box[1] + 1:
            px = list(im.crop(box).resize((24, 12)).getdata())
            rs = sorted(_ratio(c, p) for p in px)
            low = rs[len(rs) // 10]
            want = 3.0 if size >= 44 or (size >= 34 and it["weight"] >= 700) else 4.5
            if low < want * 0.8:
                out.append(("FAIL", f"{q} has contrast {low:.1f}:1 where it is weakest; it needs {want}:1."))
            elif low < want:
                out.append(("WARN", f"{q} has contrast {low:.1f}:1 where it is weakest; aim for {want}:1."))
    seen, uniq = set(), []
    for e in out:
        if e not in seen:
            seen.add(e)
            uniq.append((e[0], f"[{label}] {e[1]}"))
    return uniq


MONTHS = {m[:3]: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_D, _M = r"(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?", r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DATES = [(rf"\b{_D}\b[,.\s]*(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_M}\b[,.\s]*(\d{{4}})?", (0, 1, 2, 3)), (rf"\b{_D}\b[,.\s]*{_M}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b[,.\s]*(\d{{4}})?", (0, 2, 1, 3)), (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_M}\b[,.\s]*(\d{{4}})?[,.\s]*\(?{_D}\b", (3, 0, 1, 2))]


def check_dates(text, today=None):
    """Weekdays that don't match their dates, and days that don't exist. Nobody forgives a shop that opens on the wrong day."""
    import datetime as dt, re
    today = today or dt.date.today(); out, seen, spans = [], set(), []
    for rx, (d, n, m, y) in _DATES:
        for q in re.finditer(rx, text, re.I):
            g = q.groups()
            if any(q.start() < b and a < q.end() for a, b in spans) or g[d] in ("sun", "sat", "wed", "mon", "fri"): continue      # already read, or an ordinary word ("the sun")
            if d == 3 and re.match(rf"\w*[,.\s]+(?:the\s+)?(?:\d|{_M})", text[q.end():], re.I): continue                       # that weekday belongs to the next date
            spans.append(q.span()); day = next(i for i, x in enumerate(DAYS) if x.startswith(g[d].lower()[:3])); mon = MONTHS[g[m].lower()[:3]]; num = int(g[n]); said = " ".join(q.group(0).split()).strip(" ,.(")
            if (day, mon, num, g[y]) in seen: continue
            seen.add((day, mon, num, g[y]))
            try:
                if g[y]: date = dt.date(int(g[y]), mon, num)
                else: date = dt.date(today.year, mon, num); date = date if date >= today - dt.timedelta(days=60) else dt.date(today.year + 1, mon, num)
            except ValueError: out.append(("FAIL", f'"{said}": there is no such date')); continue
            if date.weekday() != day:
                near = min((date + dt.timedelta(days=k) for k in range(-3, 4)), key=lambda z: (z.weekday() != day, abs((z - date).days))); out.append(("FAIL", f'"{said}": {date.day} {date:%B %Y} is a {DAYS[date.weekday()].capitalize()}. {DAYS[day].capitalize()} is the {near.day}{"th" if 10 < near.day % 100 < 14 else {1: "st", 2: "nd", 3: "rd"}.get(near.day % 10, "th")}. Ask which one is right'))
            elif date < today: out.append(("WARN", f'"{said}" has already passed'))
    return out


def match_copy(frames, spec, whole=True):
    """The words on the pictures against the words that were approved. frames: {name: COLLECT items}. spec: [copy.json, item ids...].
    whole=False (a film seen in stills) looks only for figures nobody approved, because a line may fall between two stills."""
    try: items = json.loads(Path(spec[0]).read_text(encoding="utf-8"))["items"]
    except (OSError, ValueError, KeyError, TypeError) as e: fail(f"{spec[0]} is not the expected shape: {e}")
    ids = [str(x) for x in spec[1:]]; unknown = [x for x in ids if x not in [str(it.get("id")) for it in items]]
    if unknown: fail(f"{spec[0]} has no item {', '.join(unknown)}")
    flat = lambda v: [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]
    words = lambda t: re.findall(r"[₹$€£]?\d(?:[\d,.:]*\d)?[%°+]?|[^\W\d_][\w'’\u0900-\u0dff\u200c\u200d]*", t.lower().replace("’", "'").replace("₹ ", "₹"))
    squash = lambda t: re.sub(r"\s+", "", t.lower().replace("’", "'"))
    on = {n: " ".join(i["text"] for i in its) for n, its in frames.items()}; have = {n: (set(words(t)), squash(t)) for n, t in on.items()}; out, used = [], []
    def missing(line): return min(([w for w in words(line) if w not in ws and w not in sq] for ws, sq in have.values()), key=len, default=[])
    for it in items:
        lines = [l for l in flat(it.get("overlay")) if words(l)]; gaps = [(l, missing(l)) for l in lines]; hit = sum(not g for _, g in gaps)
        if ids and str(it.get("id")) not in ids or not ids and hit * 2 < max(1, len(lines)): continue
        used.append(it)
        if whole: out += [("FAIL" if ids else "WARN", f"[item {it.get('id')}] copy.json says \"{l[:60]}\", but no picture shows all of it. Not found: {', '.join(g[:6])}" + ("" if ids else f". If these pictures aren't item {it.get('id')}, name the ones they are: --copy copy.json 01")) for l, g in gaps if g]
    if not used: return [("WARN", f"none of the items in {spec[0]} match these pictures, so the words were not compared. Name the item: --copy {spec[0]} 01")]
    ok = " ".join(l for it in used for k, v in it.items() if k not in ("id", "platform", "claims") for l in flat(v)); okw, oksq = set(words(ok)), squash(ok)
    def figure(w): m = re.fullmatch(r"([₹$€£]?)(\d[\d,]*(?:\.\d+)?)([%°+]?)", w); return m and ((m[1], m[3]), float(m[2].replace(",", "")))
    known = {}; counting = []
    for w in okw:
        if figure(w): known.setdefault(figure(w)[0], []).append(figure(w)[1])
    for n, its in frames.items():
        extra = [w for i in its if not i["deco"] for w in words(i["text"]) if w not in okw]; num = [w for w in extra if re.search(r"\d", w)]; rest = [w for w in extra if not re.search(r"\d", w) and w not in oksq]
        if not whole:      # in a film a number may be on its way from one approved figure to another: 41° falling to 4°
            q = [w for w in num if figure(w) and len(known.get(figure(w)[0], [])) > 1 and min(known[figure(w)[0]]) < figure(w)[1] < max(known[figure(w)[0]])]; counting += q; num = [w for w in num if w not in q]
        if num: out.append(("FAIL", f"[{n}] shows {', '.join(dict.fromkeys(num))}, which isn't in copy.json. A wrong price or date costs more than any other mistake"))
        if rest and whole: out.append(("WARN", f"[{n}] has words that aren't in copy.json: {', '.join(dict.fromkeys(rest))[:90]}. Add them there, or mark them data-decor"))
    if counting: out.append(("WARN", f"[film] {', '.join(dict.fromkeys(counting))} fall between figures in copy.json. Right if a number is counting; wrong if one of them stands still"))
    return out


def report(findings):
    f = sum(1 for a, _ in findings if a == "FAIL")
    w = len(findings) - f
    for lvl, msg in sorted(findings):
        print(f"  {lvl}  {msg}")
    print(f"Checks: {f} to fix, {w} to look at.")
    return f
