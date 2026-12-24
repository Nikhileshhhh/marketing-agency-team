#!/usr/bin/env python3
"""The last gate. Nothing goes to the person until this has been run on the finished file and its pictures have been looked at.

  python final_check.py film.mp4 --for reel [--script audio/script.txt] [--language hindi]
  python final_check.py photo.jpg --for post [--original raw.jpg]
Exit code 1 means something must be fixed. The sheet it writes is for your eyes: open it every time.
"""
import argparse, json, math, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M, _see as E
import numpy as np
import cv2
FILM = {"reel": ([(1080, 1920)], 3, 90), "short": ([(1080, 1920)], 3, 180), "tiktok": ([(1080, 1920)], 3, 600), "story": ([(1080, 1920)], 1, 60), "youtube": ([(1920, 1080), (3840, 2160)], 5, 1e5), "square": ([(1080, 1080)], 1, 600), "feed": ([(1080, 1350), (1080, 1080), (1080, 1920)], 1, 600), "any": (None, .5, 1e6)}
PHOTO = {"post": [(1080, 1350), (1080, 1440), (1080, 1080)], "story": [(1080, 1920)], "ad": [(1080, 1350), (1080, 1080), (1080, 1920), (1200, 628)], "any": None}


def same_words(want, got):
    """What share of the script was heard, and which words weren't. Forgives spelling; doesn't forgive missing words."""
    import difflib
    from make_voice import spoken
    n = lambda t: [w for w in re.sub(r"[^a-z0-9' ]", " ", spoken(re.sub(r"\[[^\]]*\]", " ", t)).lower()).split()]; a, b = n(want), n(got); lost = []
    for op, i, j, x, y in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            for k in range(i, j):
                if not any(difflib.SequenceMatcher(None, a[k], w).ratio() > .55 for w in b[max(0, x - 1):y + 1]): lost.append(a[k])
    return 1 - len(lost) / max(1, len(a)), lost, bool(lost) and len(lost) > 1 and a[-len(lost):] == lost


def readable(text, language):
    """Can the speech reader check these words? It knows English only."""
    if language and language.lower() not in ("en", "english"): return False
    L = [c for c in text if c.isalpha()]; return not L or sum(ord(c) > 591 for c in L) < .3 * len(L)


def film(path, kind, script, language, out):
    F = []; bad, look = (lambda m: F.append(("FAIL", m))), (lambda m: F.append(("WARN", m))); ok = []; p = M.probe(path); sizes, lo, hi = FILM[kind]; tl = Path(path).with_suffix(".timeline.json"); tl = json.loads(tl.read_text(encoding="utf-8")) if tl.exists() else {}
    r = M.ff("-xerror", "-i", path, "-f", "null", "-", ok=True); err = (r.stderr or b"").decode(errors="ignore").strip()
    errs = [l for l in err.splitlines() if re.search(r"rror|corrupt|nvalid|missing|partial", l)]
    (bad(f"the file is damaged and doesn't play cleanly to the end: {errs[0][:120] if errs else 'decoding stopped'}") if r.returncode or errs else ok.append("plays to the end"))
    w, h, d = p["w"], p["h"], p["v_duration"]
    if sizes and (w, h) not in sizes: (look if sizes and any(abs(w / h - a / b) < .01 for a, b in sizes) and min(w, h) >= 720 else bad)(f"it is {w}x{h}; {kind} wants {' or '.join(f'{a}x{b}' for a, b in sizes)}")
    else: ok.append(f"{w}x{h}")
    if not lo <= d <= hi: bad(f"it is {d:.1f}s long; {kind} takes {lo:g} to {hi:g}s")
    if not 23 <= p["fps"] <= 61: look(f"{p['fps']:g} frames a second is unusual; use 24, 25, 30 or 60")
    if p["codec"] != "h264" or p["pix"] != "yuv420p": bad(f"video is {p['codec']} {p['pix']}; some phones need h264 yuv420p")
    if p["hdr"]: bad("it is HDR; colours will change between phones. Convert it")
    br = Path(path).stat().st_size * 8 / d / 1e6; floor = 3.2 * w * h / (1080 * 1920)
    if br < floor * .5: look(f"only {br:.1f} Mbit a second; the app will compress it again, so start above {floor:.1f}")
    # picture, frame by frame at small size
    fps = p["fps"]; sw, sh = (160, max(2, round(160 * h / w / 2) * 2)) if w >= h else (max(2, round(160 * w / h / 2) * 2), 160); raw = M.ff("-i", path, "-an", "-vf", f"scale={sw}:{sh}:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-", ok=True).stdout; G = np.frombuffer(raw, "u1"); n = len(G) // (sw * sh); G = G[:n * sw * sh].reshape(n, sh, sw).astype("f4"); mean = G.mean((1, 2)); df = np.r_[9, np.abs(np.diff(G, axis=0)).mean((1, 2))]
    if abs(n / fps - d) > .15: look(f"{n} frames at {fps:g} fps is {n / fps:.2f}s but the file says {d:.2f}s")
    runs = lambda mask: [(a, b) for a, b in zip(*(np.where(np.diff(np.r_[0, mask.astype(int), 0]) == v)[0] for v in (1, -1)))]
    for a, b in runs((mean < 9) & (G.std((1, 2)) < 5)):
        if b - a > .25 * fps: (bad if a == 0 or b < n else look)(f"black picture from {a / fps:.2f}s to {b / fps:.2f}s" + (" (the first frame is the cover in most apps)" if a == 0 else ""))
    still = runs(df < .05); q = max([(b - a) / fps for a, b in still] or [0])
    for a, b in still:
        if (b - a) / fps > 1.6: look(f"nothing moves from {a / fps:.2f}s to {b / fps:.2f}s" + (" (fine for an end card held to be read)" if b >= n - 2 else ""))
    # flashes: the broadcast limit is three light-dark swings in any second over a quarter of the picture
    hist = []; big = np.zeros(n); last = 0
    for i in range(1, n): q = G[i] - G[i - 1]; u, v = float((q > 26).mean()), float((q < -26).mean()); big[i] = 1 if u > .25 and u > 3 * v else -1 if v > .25 and v > 3 * u else 0
    for i, v in enumerate(big):
        if v and v != last: hist.append(i); last = v
    worst = max([sum(0 <= j - i < fps for j in hist) for i in hist] or [0]); cuts = [round(c * fps) for c in tl.get("cuts", [])]
    if worst > 6: bad(f"more than three flashes in one second near {hist[max(range(len(hist)), key=lambda k: sum(0 <= j - hist[k] < fps for j in hist))] / fps:.1f}s; that can cause seizures")
    # one-frame slips: a frame unlike both neighbours while the neighbours agree
    for i in range(2, n - 2):
        if df[i] > 14 and df[i + 1] > 14 and np.abs(G[i + 1] - G[i - 1]).mean() < 5 and not any(abs(i - c) < fps * .3 for c in cuts): bad(f"a single odd frame at {i / fps:.2f}s")
    small = tl.get("clips") and [c for c in tl["clips"] if c["dur"] < .2]
    if small: look(f"{len(small)} shots are shorter than 0.2s; be sure each can be seen")
    # sound
    script_text = Path(script).read_text(encoding="utf-8") if script and Path(script).exists() else script or (tl.get("script", "") if tl.get("speech", True) else "")      # captions with no voice under them are not a script to listen for
    import _studio
    for l, m in _studio.check_dates(script_text or ""): F.append((l, m))
    if not p["audio"]: (bad if script_text else look)("there is no sound track")
    else:
        x = M.load(path); a = M.loudness(x) if len(x) else {"lufs": -99, "peak": -99}; ad = len(x) / M.SR
        if a["lufs"] < -45: bad("the sound track is silent")
        else:
            if a["peak"] > -.9: bad(f"the loudest peak is {a['peak']:.1f} dB; keep it under -1 or phones will crackle")
            if not -16.5 <= a["lufs"] <= -11.5: (bad if not -20 <= a["lufs"] <= -9 else look)(f"loudness is {a['lufs']:.1f} LUFS; aim for -14")
            else: ok.append(f"loudness {a['lufs']:.1f} LUFS, peak {a['peak']:.1f} dB")
            fl = [(i, j) for ch in (0, 1) for i, j in runs(np.abs(x[:, ch]) >= .985) if j - i >= 3]
            if len(fl) > 2: bad(f"the sound is clipped in {len(fl)} places, first at {fl[0][0] / M.SR:.2f}s")
            jump = np.abs(np.diff(x.mean(1))); env = np.sqrt(np.convolve(x.mean(1) ** 2, np.ones(960) / 960, "same"))[1:]; cl = np.where((jump > .22) & (jump > 9 * env))[0]
            if len(cl): look(f"possible click at {cl[0] / M.SR:.2f}s")
            quiet = [(i, j) for i, j in runs(np.sqrt((x[:len(x) // 480 * 480].reshape(-1, 480, 2) ** 2).mean((1, 2))) < 6e-4) if (j - i) * .01 > .6 and j * .01 < ad - .3]
            if quiet: look(f"complete silence from {quiet[0][0] * .01:.1f}s to {quiet[0][1] * .01:.1f}s; add room tone or music")
            side = np.sqrt((x ** 2).mean(0)); 
            if min(side) < .12 * max(side): bad(f"only the {'left' if side[0] > side[1] else 'right'} side has sound")
            mono = x.mean(1); 
            if np.sqrt((mono ** 2).mean()) < .45 * np.sqrt((x ** 2).mean()): bad("the sound mostly disappears on a phone's single speaker")
        if abs(ad - d) > .12: (bad if abs(ad - d) > .5 else look)(f"the sound lasts {ad:.2f}s and the picture {d:.2f}s")
        if script_text and a["lufs"] > -45 and not readable(script_text, language): look("the speech reader knows English only, so these words were NOT checked. Someone who speaks the language has to listen to the whole film once before it goes out")
        elif script_text and a["lufs"] > -45:
            hear = M.listen(x, M.SR)
            if hear is None: look("the speech reader isn't available here, so the words were not checked")
            else:
                got = " ".join(z["w"] for z in hear); s, lost, tail = same_words(script_text, got); ok.append(f"{s:.0%} of the script is heard over the music")
                if tail: bad(f"the last words are missing: {' '.join(lost[-10:])}. The film probably ends before the voice does")
                elif s < .8: bad(f"only {s:.0%} of the script can be made out over the music. Not heard: {', '.join(lost[:10])}. Lower the music")
                elif lost: look(f"check by ear: {', '.join(lost[:8])} (mixed with music, the reader didn't catch {'it' if len(lost) == 1 else 'them'})")
    # a sheet to look at: first frame, both sides of every cut, an even walk through, last frame
    pts = [(0, "FIRST FRAME")] + [(d * k / 11, f"{d * k / 11:.1f}s") for k in range(1, 11)] + [(d - 1.2 / fps, "last")]; rows = [pts]; C = tl.get("cuts", [])[:24]; L = tl.get("transition_len", []) + [0] * 99; K = tl.get("transitions", []) + ["cut"] * 99; row = []
    for i, c in enumerate(C): row += [(c - L[i] / 2 - 1.5 / fps, f"{c:.2f} before"), (c, K[i] or "cut"), (c + L[i] / 2 + 1.5 / fps, "after")]
    rows += [row[i:i + 12] for i in range(0, len(row), 12)]; want = sorted({min(n - 1, max(0, int(round(t * fps)))) for r_ in rows for t, _ in r_}); tw = 150 if h > w else 240; th = round(tw * h / w); sel = "+".join(f"eq(n\\,{i})" for i in want); grab = lambda *z: M.ff("-i", path, "-an", "-vf", f"select='{sel}',scale={tw}:{th}:flags=area", *z, "-pix_fmt", "bgr24", "-f", "rawvideo", "-", ok=True).stdout; b = grab("-fps_mode", "passthrough") or grab("-vsync", "0"); P = np.frombuffer(b, "u1"); P = P[:len(P) // (tw * th * 3) * (tw * th * 3)].reshape(-1, th, tw, 3); pic = dict(zip(want, P)); per = 12 if h > w else 8; rows = [q[i:i + per] for q in rows for i in range(0, len(q), per)]; O = np.full((len(rows) * (th + 24) + 8, per * (tw + 6) + 6, 3), 238, "u1")
    for y, q in enumerate(rows):
        for x_, (t, lab) in enumerate(q):
            im = pic.get(min(n - 1, max(0, int(round(t * fps)))))
            if im is not None: X, Y = 6 + x_ * (tw + 6), 20 + y * (th + 24); O[Y:Y + th, X:X + tw] = im; cv2.putText(O, lab, (X, Y - 5), 0, .38, (30, 30, 30), 1, cv2.LINE_AA)
    M.imwrite(str(out), O); return F, ok


def photo(path, kind, original, out):
    from PIL import Image, ImageOps
    F = []; bad, look = (lambda m: F.append(("FAIL", m))), (lambda m: F.append(("WARN", m))); ok = []; im = Image.open(path); im.load(); w, h = im.size; sizes = PHOTO.get(kind)
    if im.getexif().get(274, 1) != 1: bad("the file relies on a rotation tag; some apps will show it sideways")
    icc = im.info.get("icc_profile")
    if icc and b"sRGB" not in icc and b"s\0R\0G\0B" not in icc: look("the colour profile isn't sRGB; colours can shift online")
    if im.getexif().get_ifd(0x8825): bad("the photo still carries its GPS location. Remove it before publishing")
    if sizes and (w, h) not in sizes: (look if any(abs(w / h - a / b) < .01 for a, b in sizes) and min(w, h) >= 1000 else bad)(f"it is {w}x{h}; {kind} wants {' or '.join(f'{a}x{b}' for a, b in sizes)}")
    elif min(w, h) < 1000: look(f"it is only {w}x{h}")
    else: ok.append(f"{w}x{h}")
    a = np.asarray(im.convert("RGB")); L = a.max(2); full = a.min(2); al = np.asarray(im.convert("RGBA"))[..., 3]; vis = al > 200
    hot = float((full[vis] >= 254).mean()); blk = float((L[vis] <= 2).mean()); sharp = E.sharpness(a[..., ::-1].copy())
    if original:
        o = ImageOps.exif_transpose(Image.open(original)).convert("RGB"); b = np.asarray(o); h0, b0 = float((b.min(2) >= 254).mean()), float((b.max(2) <= 2).mean()); s0 = E.sharpness(b[..., ::-1].copy()); f0, f1 = E.faces(b[..., ::-1].copy()), E.faces(a[..., ::-1].copy())
        if hot > h0 + .03 and (al > 200).all() and hot < .5: bad(f"the edit burnt out {hot - h0:.0%} of the picture to pure white")
        if blk > b0 + .04: bad(f"the edit crushed {blk - b0:.0%} of the picture to pure black")
        if sharp < s0 * .6: look("it is softer than the original")
        if len(f1) < len(f0): look(f"{len(f0)} faces before, {len(f1)} now; check nobody was cut")
        hh = 620; sheet = np.hstack([cv2.resize(b[..., ::-1], (round(hh * b.shape[1] / b.shape[0]), hh), interpolation=cv2.INTER_AREA), np.full((hh, 10, 3), 255, "u1"), cv2.resize(a[..., ::-1], (round(hh * w / h), hh), interpolation=cv2.INTER_AREA)]); M.imwrite(str(out), sheet)
    else: M.imwrite(str(out), cv2.resize(a[..., ::-1], (round(900 * w / h), 900), interpolation=cv2.INTER_AREA))
    for x, y, fw, fh, _ in E.faces(a[..., ::-1].copy()):
        if x < 1 or y < 1 or x + fw > w - 1 or y + fh > h - 1: look("a face touches the edge of the frame")
    flat = cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), (0, 0), 3)
    if Path(path).stat().st_size > 8e6: look(f"{Path(path).stat().st_size / 1e6:.0f} MB; export a JPEG at quality 92")
    return F, ok


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("files", nargs="+"); a.add_argument("--for", dest="kind", default="any"); a.add_argument("--script", help="the voice-over script, as text or a file"); a.add_argument("--language", help="the language spoken in the film, if it isn't English"); a.add_argument("--edit", help=argparse.SUPPRESS); a.add_argument("--original"); a = a.parse_args(); worst = 0
    for f in a.files:
        if not Path(f).exists(): M.fail(f"{f} doesn't exist")
        out = Path(f).with_name(Path(f).stem + "-check.png"); vid = Path(f).suffix.lower() in (".mp4", ".mov", ".webm", ".mkv", ".m4v")
        if vid and a.kind not in FILM or not vid and a.kind not in PHOTO: M.fail(f"--for {a.kind}? Use one of: {', '.join(FILM if vid else PHOTO)}")
        F, ok = film(f, a.kind, a.script, a.language, out) if vid else photo(f, a.kind, a.original, out); n = sum(l == "FAIL" for l, _ in F); worst |= n > 0; print(f"{f}: " + (f"{n} to fix" if n else "nothing to fix") + f", {len(F) - n} to look at. Good: {'; '.join(ok) or '-'}"); [print(f"  {l}  {m}") for l, m in F]; print(f"  Now open {out} and look at it. This check can't see whether the film is any good.")
    sys.exit(worst)


if __name__ == "__main__": main()
