#!/usr/bin/env python3
"""Film an HTML page into an MP4, frame by frame, so every render is identical.

The page defines:  window.film = { width:1080, height:1920, fps:30, duration:18, safe:'reel', seek(t){ ...draw time t... } }
Nothing may run on a clock: seek(t) alone decides what is on screen at second t.

  python render_video.py film.html --brand brand-pack.md --out out/reel.mp4
  python render_video.py film.html --out out/reel.mp4 --stills-only        # quick look before the full render
  python render_video.py film.html --out out/reel.mp4 --audio voice.mp3    # your own or licensed sound
"""
import argparse, base64, io, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _studio as S


def boot(p, a, css, scale=1.0):
    br, pg = S.open_browser(p, 1080, 1920, scale)
    if css:
        pg.add_init_script(S.brand_js(css))
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(Path(a.html).resolve().as_uri(), wait_until="load")
    pg.evaluate("async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode().catch(()=>0)))}")
    f = pg.evaluate("()=>window.film&&typeof film.seek==='function'?{w:film.width,h:film.height,fps:film.fps||30,d:film.duration,safe:film.safe||'reel'}:null")
    if errs or not f:
        S.fail("The page did not start: " + ("; ".join(errs) or "window.film with seek(t) is missing."))
    pg.set_viewport_size({"width": f["w"], "height": f["h"]})
    return br, pg, f, errs


def segment(job):
    a, css, lo, hi, path, fps, scale = job
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br, pg, f, errs = boot(p, a, css)
        cdp = pg.context.new_cdp_session(pg)
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-",
                               "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2:in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
                               "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", path],
                              stdin=subprocess.PIPE)
        for i in range(lo, hi):
            pg.evaluate("t=>{film.seek(t);return new Promise(r=>requestAnimationFrame(()=>r()))}", i / fps)
            shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 93, "optimizeForSpeed": True,
                                                       "clip": {"x": 0, "y": 0, "width": f["w"], "height": f["h"], "scale": scale}})
            ff.stdin.write(base64.b64decode(shot["data"]))
        ff.stdin.close()
        if ff.wait():
            S.fail("ffmpeg could not write the video.")
        br.close()
        if errs:
            S.fail("The page threw an error while filming: " + errs[0])


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("html"); a.add_argument("--out", required=True); a.add_argument("--brand")
    a.add_argument("--copy", nargs="+", metavar=("copy.json", "ID"), help="the approved words: finds prices, dates and figures in the stills that aren't in them")
    a.add_argument("--audio", help="voice or music file you have the right to use")
    a.add_argument("--stills-only", action="store_true"); a.add_argument("--stills", type=int, default=8)
    a.add_argument("--at", type=float, nargs="*", help="exact seconds for the stills")
    a.add_argument("--draft", action="store_true", help="half size and half the frame rate")
    a.add_argument("--workers", type=int, default=2)
    a = a.parse_args()
    S.need("PIL", "pillow"); S.need("playwright", "playwright")
    if not a.stills_only and not shutil.which("ffmpeg"):
        S.fail("ffmpeg is missing. Install it (macOS: brew install ffmpeg; Windows: winget install ffmpeg; Linux: apt install ffmpeg).")
    from PIL import Image, ImageDraw
    from playwright.sync_api import sync_playwright
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    css = S.brand_css(S.load_brand(a.brand))
    findings, thumbs, seen = [], [], {}
    with sync_playwright() as p:
        br, pg, f, _ = boot(p, a, css)
        # Stills: the first frame, one second in, then evenly to the end. The first two decide the scroll.
        n = max(4, a.stills)
        times = a.at or sorted({0.0, min(1.0, f["d"] / 4), *[round(f["d"] * (k + 0.5) / (n - 2), 2) for k in range(n - 2)]})
        for t in times:
            pg.evaluate("t=>{film.seek(t)}", t)
            info = pg.evaluate_handle("document.documentElement").evaluate(S.COLLECT)
            info["W"], info["H"] = f["w"], f["h"]; seen[f"{t:g}s"] = info["items"]
            png = pg.screenshot(type="png")
            tag = pg.add_style_tag(content=S.HIDE_TEXT); bare = pg.screenshot(type="png"); tag.evaluate("e=>e.remove()")
            findings += S.lint(info, bare, f["safe"], f"{t:g}s")
            im = Image.open(io.BytesIO(png)).convert("RGB")
            tw = 270 if f["h"] > f["w"] else 420
            im = im.resize((tw, round(im.height * tw / im.width)), Image.LANCZOS)
            T, R, B, L = S.SAFE.get(f["safe"], S.SAFE["none"])
            g = im.copy(); d = ImageDraw.Draw(g)
            d.rectangle([im.width * L, im.height * T, im.width * (1 - R), im.height * (1 - B)], outline=(255, 0, 160), width=1)
            d.rectangle([0, 0, 58, 20], fill=(0, 0, 0)); d.text((6, 4), f"{t:g}s", fill=(255, 255, 255))
            thumbs.append(g)
        br.close()
    if a.copy: findings += S.match_copy(seen, a.copy, whole=False)
    # The same message at several moments is one problem, so say it once with its times.
    group = {}
    for lvl, m in findings:
        at, body = re.match(r"\[(.*?)\] (.*)", m, re.S).groups()
        group.setdefault((lvl, body), []).append(at)
    findings = [(lvl, f"[{', '.join(ts[:6])}{' ...' if len(ts) > 6 else ''}] {body}") for (lvl, body), ts in group.items()]
    cols = min(len(thumbs), 6 if f["h"] > f["w"] else 3)
    rows = -(-len(thumbs) // cols); tw, th = thumbs[0].size
    sheet = Image.new("RGB", (cols * (tw + 12) + 12, rows * (th + 12) + 12), (205, 205, 205))
    for i, im in enumerate(thumbs):
        sheet.paste(im, (12 + (i % cols) * (tw + 12), 12 + (i // cols) * (th + 12)))
    sp = out.with_name(out.stem + "-stills.png"); sheet.save(sp)
    print(f"Stills: {sp} (pink line = area the app leaves clear)")
    if not a.stills_only:
        fps = f["fps"] / 2 if a.draft else f["fps"]
        total = round(f["d"] * fps); k = max(1, min(a.workers, total // 30 or 1))
        cut = [round(total * i / k) for i in range(k + 1)]
        with tempfile.TemporaryDirectory() as tmp:
            parts = [f"{tmp}/{i}.mp4" for i in range(k)]
            with ThreadPoolExecutor(k) as ex:
                list(ex.map(segment, [(a, css, cut[i], cut[i + 1], parts[i], fps, 0.5 if a.draft else 1.0) for i in range(k)]))
            Path(tmp, "l.txt").write_text("".join(f"file '{Path(x).name}'\n" for x in parts), encoding="utf-8")
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"{tmp}/l.txt"]
            if a.audio:
                cmd += ["-i", a.audio, "-map", "0:v", "-map", "1:a", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,apad"]
            else:
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a"]
            cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", str(total / fps), "-movflags", "+faststart", str(out)]
            if subprocess.run(cmd).returncode:
                S.fail("ffmpeg could not join the video.")
        print(f"Video: {out} ({total / fps:g}s, {fps:g} fps, {'with sound' if a.audio else 'silent: add a track in the app or with --audio'})")
    sys.exit(1 if S.report(findings) else 0)


main()
