#!/usr/bin/env python3
"""Turn an HTML file of frames into post-ready PNGs, a phone-size contact sheet, and a check report.

Each frame is an element with class "frame":
  <section class="frame" data-name="01-hook" data-w="1080" data-h="1350" data-safe="feed">
data-safe: feed | story | reel | reel-ad | none.  Decorative text: data-decor.  Text meant to run off the edge: data-bleed.

  python render_posts.py posts.html --brand brand-pack.md --copy copy.json 01 --out out/posts

--copy compares the words on the pictures with the approved words of those items (all that fit, if you name none).
"""
import argparse, io, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _studio as S


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("html"); a.add_argument("--out", required=True); a.add_argument("--brand")
    a.add_argument("--copy", nargs="+", metavar=("copy.json", "ID"), help="the approved words, and which items these are")
    a.add_argument("--scale", type=float, default=1, help="2 for print or very large screens")
    a.add_argument("--only", nargs="*", help="render just these data-names")
    a.add_argument("--jpg", action="store_true", help="also write JPEGs for apps that reject PNG")
    a = a.parse_args()
    S.need("PIL", "pillow"); S.need("playwright", "playwright")
    from PIL import Image
    from playwright.sync_api import sync_playwright
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    css = S.brand_css(S.load_brand(a.brand))
    findings, made, seen = [], [], {}
    with sync_playwright() as p:
        br, pg = S.open_browser(p, 1400, 2000, a.scale)
        if css:
            pg.add_init_script(S.brand_js(css))
        pg.goto(Path(a.html).resolve().as_uri(), wait_until="load")
        pg.evaluate("async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode().catch(()=>0)))}")
        frames = pg.query_selector_all(".frame")
        if not frames:
            S.fail('No element with class "frame" was found.')
        # Size and contain every frame first, so nothing from one can appear in another.
        pg.evaluate("""()=>document.querySelectorAll('.frame').forEach(e=>{const {w,h}=e.dataset;
            if(w)e.style.width=w+'px';if(h)e.style.height=h+'px';e.style.overflow='hidden';
            if(getComputedStyle(e).position==='static')e.style.position='relative'})""")
        for i, f in enumerate(frames):
            name = f.get_attribute("data-name") or f"{i+1:02d}"
            if a.only and name not in a.only:
                continue
            f.scroll_into_view_if_needed()
            info = f.evaluate(S.COLLECT)
            png = f.screenshot(type="png")
            tag = pg.add_style_tag(content=S.HIDE_TEXT)
            bare = f.screenshot(type="png")
            tag.evaluate("e=>e.remove()")
            (out / f"{name}.png").write_bytes(png)
            im = Image.open(io.BytesIO(png)).convert("RGB")
            if a.jpg:
                im.save(out / f"{name}.jpg", quality=93)
            made.append((name, im)); seen[name] = info["items"]
            findings += S.lint(info, bare, f.get_attribute("data-safe") or "feed", name)
        br.close()
    if a.copy and not a.only: findings += S.match_copy(seen, a.copy)
    # Contact sheet: each frame at the width it has on a phone, then as a profile-grid thumbnail.
    pw, gap, cols = 390, 24, min(4, len(made))
    hs = [round(im.height * pw / im.width) for _, im in made]
    rows = [hs[i:i + cols] for i in range(0, len(hs), cols)]
    gh = 173
    H = gap + sum(max(r) + gap for r in rows) + gh + gap
    n_grid = len(made)
    Wd = max(gap + cols * (pw + gap), gap + n_grid * (130 + 12))
    sheet = Image.new("RGB", (Wd, H), (205, 205, 205))
    y = gap
    for ri, r in enumerate(rows):
        for ci in range(len(r)):
            im = made[ri * cols + ci][1]
            sheet.paste(im.resize((pw, r[ci]), Image.LANCZOS), (gap + ci * (pw + gap), y))
        y += max(r) + gap
    for i, (_, im) in enumerate(made):
        ar = 3 / 4
        cw, ch = (im.width, round(im.width / ar)) if im.width / im.height < ar else (round(im.height * ar), im.height)
        cw, ch = min(cw, im.width), min(ch, im.height)
        x0, y0 = (im.width - cw) // 2, (im.height - ch) // 2
        sheet.paste(im.crop((x0, y0, x0 + cw, y0 + ch)).resize((130, gh), Image.LANCZOS), (gap + i * 142, y))
    sheet.save(out / "contact-sheet.png")
    print(f"{len(made)} image(s) in {out}. Open contact-sheet.png and look: top rows are phone size, the last row is grid size.")
    sys.exit(1 if S.report(findings) else 0)


main()
