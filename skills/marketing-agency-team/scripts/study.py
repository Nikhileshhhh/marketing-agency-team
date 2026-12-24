#!/usr/bin/env python3
"""Watch a video the way an editor does, and write down what it does.

  python study.py reference.mp4 --out study                       every shot, cut, transition, camera move, the colour, the beat, the words
  python study.py raw1.mp4 raw2.mp4 photo.jpg --raw --out study   raw footage: the best moments, the faults, and a sheet to look at
  python study.py --match study/reference.json --with study/raw.json --out edit.json     first draft of an edit with the reference's rhythm
  python study.py --tighten talk.mp4 --out edit.json              someone talking: pauses and ums out, straight into an edit list
  python study.py --compare reference.mp4 mine.mp4 --out study    how close the result came, cut by cut
"""
import argparse, json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M, _grade as G, _see as E
import numpy as np
import cv2
STILL = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic"}
r3 = lambda x: round(float(x), 3)


def frames(path, p, fps, start=0, dur=None, budget=4.5e8):
    """The film, small, as one block of frames (BGR)."""
    d = dur or p["v_duration"]; n = max(1, d * fps); a = p["w"] / p["h"]; long = min(256, max(96, math.sqrt(budget / n / 3 * max(a, 1 / a)))); w, h = (long, long / a) if a >= 1 else (long * a, long); w, h = int(w / 2) * 2, int(h / 2) * 2
    vf = ([M.HDR_FIX] if p["hdr"] else []) + [f"fps={fps}", f"scale={w}:{h}:flags=area"]; r = M.ff("-ss", start, "-i", path, *(["-t", d] if dur else []), "-an", "-vf", ",".join(vf), "-pix_fmt", "bgr24", "-f", "rawvideo", "-", ok=True); b = np.frombuffer(r.stdout, "u1"); k = len(b) // (w * h * 3)
    if not k: M.fail(f"{path}: no picture could be read")
    return b[:k * w * h * 3].reshape(k, h, w, 3)


# ---------- cuts and transitions ----------
_sift = None
def alike(a, b):
    """Is this the same place seen by the same camera? Counts matching details between two frames."""
    global _sift; _sift = _sift or cv2.SIFT_create(300, contrastThreshold=.02); q = [_sift.detectAndCompute(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), None) for x in (a, b)]
    if any(d is None or len(k) < 8 for k, d in q): return 0
    m = cv2.BFMatcher().knnMatch(q[0][1], q[1][1], k=2); m = [x[0] for x in m if len(x) == 2 and x[0].distance < .72 * x[1].distance]
    if len(m) < 6: return len(m)
    H, ok = cv2.estimateAffinePartial2D(np.float32([q[0][0][x.queryIdx].pt for x in m]), np.float32([q[1][0][x.trainIdx].pt for x in m]), ransacReprojThreshold=4); return int(ok.sum()) if ok is not None else 0


def signature(F):
    g = np.stack([cv2.GaussianBlur(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (64, 64), interpolation=cv2.INTER_AREA), (0, 0), 1) for f in F]).astype("f4") / 255; H = []
    for f in F: q = cv2.cvtColor(cv2.resize(f, (48, 48), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB); h = cv2.calcHist([q], [0, 1, 2], None, [8, 12, 12], [0, 256, 64, 192, 64, 192]); h = cv2.GaussianBlur(h.reshape(8, -1), (3, 3), 0).ravel(); H.append(np.sqrt(h / max(h.sum(), 1e-6)))
    return g, np.array(H)


def apart(g, H, i, j):
    a, b = g[i], g[j]; a, b = a - a.mean(), b - b.mean(); n = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-3)); return .5 * (1 - n) / 1. * .8 + .6 * math.sqrt(max(0, 1 - float((H[i] * H[j]).sum()))) + .5 * abs(float(g[i].mean() - g[j].mean()))


def transitions(F, fps):
    """Every change of shot: middle, length and kind."""
    from edit_video import transition
    N = len(F); g, H = signature(F); d = np.r_[0, np.abs(np.diff(g, axis=0)).mean((1, 2))]; step = np.r_[0, [apart(g, H, i - 1, i) for i in range(1, N)]]; out = []
    med = lambda i, r=9: float(np.median(np.r_[d[max(1, i - r):i], d[i + 1:i + r + 1]])) if N > 2 else 0
    for i in range(1, N):                                                   # straight cuts: one frame unlike the last, calm on both sides
        nb = max([d[j] for j in (i - 2, i - 1, i + 1, i + 2) if 1 <= j < N] or [0]); ns = max([step[j] for j in (i - 2, i - 1, i + 1, i + 2) if 1 <= j < N] or [0])
        if d[i] > .012 and d[i] > 3.2 * med(i) and d[i] > 2 * nb and step[i] > .05 and step[i] > 2 * ns:
            same = alike(F[i - 1], F[i]) if step[i] < .5 else 0
            if step[i] > .22 or same < 25 or d[i] > 8 * med(i) + .01: out.append({"at": i, "len": 0, "type": "cut", "jump": same >= 25})
    for k, c in enumerate(out):                                             # a straight switch hidden inside a rush (zoom, spin, flash): busy or blurred frames hugging the cut
        i = c["at"]; lo = out[k - 1]["at"] if k else 0; hi = out[k + 1]["at"] - 1 if k + 1 < len(out) else N - 1; r = round(.34 * fps); s, e = max(lo, i - r), min(hi, i + r)
        if i - s < 4 or e - i < 4: continue
        b0, b1 = np.median(d[max(lo + 1, s - 6):s + 3]), np.median(d[e - 2:min(hi, e + 6) + 1]); pre, post = d[i - 3:i].mean() / max(b0, .004), d[i + 1:i + 4].mean() / max(b1, .004); sh = [float(np.abs(np.diff(g[z], axis=1)).mean() + np.abs(np.diff(g[z], axis=0)).mean()) for z in (s, i - 1, i, e)]; wh = [(g[z] > .9).mean() for z in (s, i, e)]
        if max(pre, post) > 1.5 or min(sh[1] / sh[0], sh[2] / sh[3]) < .75 or wh[1] > max(wh[0], wh[2]) + .35:
            t = name(F, g, H, d, s, e, lo, hi, fps, transition)
            if t and t["len"] and t["type"].split("-")[0] in ("zoom", "spin", "flash", "whip", "blur", "glitch", "dip") and t["_err"] < .8 * t["_cut"] and abs(t["at"] - i) <= .2 * fps: c.update(t); c.pop("jump", None)
    hard = [c["at"] for c in out]; near = lambda i, r: any(abs(i - h) <= r for h in hard); w = max(2, round(.24 * fps)); D = np.zeros(N)
    for i in range(1, N - 1):
        a, b = max(0, i - w), min(N - 1, i + w)
        if not any(a < h <= b for h in hard): D[i] = apart(g, H, a, b)
    i = 1
    while i < N - 1:                                                        # everything gradual: the picture before and after are different places
        if D[i] < .24: i += 1; continue
        j = i
        while j < N - 1 and D[j] >= .24: j += 1
        A_, B_ = min(i + w - 2, (i + j) // 2 - 2), max(j - w + 1, (i + j) // 2 + 2); q = [(A_, B_)]     # the pictures start to differ w frames early and stop w frames late, so this is the change itself
        c = (A_ + B_) // 2; lo, hi = max([0] + [h for h in hard if h <= c]), min([N - 1] + [h - 1 for h in hard if h > c])

        def look_at(s, e):
            s, e = max(s, lo), min(e, hi)
            if e - s < 3: return None
            u, v = max(lo, s - 5), min(hi, e + 5); look = max(math.sqrt(max(0, 1 - float((H[x] * H[y]).sum()))) for x, y in ((s, e), (u, v))); kept = float((np.abs(g[s] - g[e]) < .04).mean()); calm = max(np.median(np.r_[d[max(lo + 1, s - 10):s + 2], d[e - 1:min(hi, e + 10) + 1]]), .003); rush = d[s + 1:e + 1].max() / calm
            if kept > .5 or look < .2 or look < .33 and rush < 18 or apart(g, H, s, e) < .2 or alike(F[s], F[e]) >= 10: return None    # most of the frame or its colours stayed: something moved through one shot, it isn't a new one
            t = name(F, g, H, d, s, e, lo, hi, fps, transition); return None if t is None or t["type"].split("-")[0] not in ("whip", "zoom", "spin", "flash", "glitch", "dip") and (look < .33 or t["_err"] > .56 * t["_cut"]) else t
        whole = look_at(A_ - 1, B_ + 1)
        if not whole or not whole["_whole"]: whole = look_at(A_ - 5, B_ + 5) or whole      # slow fades start before they show
        if B_ - A_ <= .42 * fps or whole and whole["_err"] < .3 * whole["_cut"]: out += [whole] if whole else []
        else:                                                               # long: maybe two changes close together. Try a window at each place and keep the best fits that don't overlap
            C = [t for t in [whole] + [look_at(k - r, k + r) for k in range(A_ + 3, B_ - 1, 3) for r in (w - 1, w + 3)] if t]; C.sort(key=lambda t: t["_err"] / max(t["_cut"], .05) + .25 * (not t["_whole"]) - .12 * min(1, t["len"] / .4)); got = []
            for t in C:
                if all(abs(t["at"] - q["at"]) >= max(5, .55 * fps * (t["len"] + q["len"]) / 1.1) for q in got) and (not got or t["_err"] < .75 * t["_cut"]): got.append(t)
            out += got
        i = j + 1
    out = sorted(out, key=lambda o: o["at"]); keep = []
    for o in out:
        if keep and o["at"] - keep[-1]["at"] < max(2, .07 * fps, (o["len"] + keep[-1]["len"]) * fps * .6 if o["len"] or keep[-1]["type"] in ("flash", "dip-white", "dip-black") else 0): continue
        keep.append(o)
    return keep, d


def variants(transition):
    """Each kind of transition, plus the ways other editing apps draw the same idea."""
    from edit_video import scaled, mixf, TRANS
    V = [(k, lambda A, B, k_, k=k: transition(k, A, B, k_)) for k in TRANS if k not in ("ink", "glitch")]; ez = lambda k: k * k * (3 - 2 * k)
    def soft(ang, w_):
        def f(A, B, k): h, w = A.shape[:2]; y, x = np.mgrid[0:h, 0:w]; u = (x / w - .5) * math.cos(ang) + (y / h - .5) * math.sin(ang); m = np.clip((k * (1 + w_) - w_ / 2 - .5 - u) / w_ + .5, 0, 1)[..., None]; return (A * (1 - m) + B * m).astype("u1")
        return f
    def clock(A, B, k): h, w = A.shape[:2]; y, x = np.mgrid[0:h, 0:w]; m = (((np.arctan2(x - w / 2, h / 2 - y) / (2 * np.pi)) % 1) < k)[..., None]; return np.where(m, B, A)
    def hole(A, B, k): h, w = A.shape[:2]; y, x = np.mgrid[0:h, 0:w]; m = (np.hypot(x - w / 2, y - h / 2) > (1 - k) * np.hypot(w, h) / 2)[..., None]; return np.where(m, B, A)
    V += [("wipe", soft(a, q)) for a in (0, np.pi / 2, np.pi, -np.pi / 2) for q in (.03, .45)] + [("wipe", clock), ("circle", hole), ("zoom-in", lambda A, B, k: mixf(scaled(A, 1 + 2.2 * k * k), B, max(0, (k - .5) * 2))), ("zoom-in", lambda A, B, k: scaled(A, 1 + 3 * k) if k < .5 else scaled(B, .5 + .5 * k)), ("zoom-out", lambda A, B, k: mixf(A, scaled(B, 1 + 1.5 * (1 - k)), min(1, 2 * k)))]
    V += [("blur", lambda A, B, k: cv2.blur(mixf(A, B, ez(k)), (int(A.shape[1] * .7 * math.sin(math.pi * k)) | 1, 1))), ("dissolve", lambda A, B, k: mixf(A, B, k))]
    V += [(f"{q}-{d}", lambda A, B, k, q=q, d=d: transition(f"push-{d}", A, B, ez(k)) if q == "push" else transition(f"slide-{d}", A, B, 1 - (1 - k) ** (1 / 3))) for q in ("push", "slide") for d in ("left", "right", "up", "down")]
    return V


def name(F, g, H, d, s, e, lo, hi, fps, transition, pas=1, tag=None):
    """Make every known transition from the picture before and the picture after, and see which one the film really looks like."""
    h, w = F.shape[1:3]; lum = g.mean((1, 2)); sz = (96, max(16, round(96 * h / w))) if w >= h else (max(16, round(96 * w / h)), 96); crop = lambda z: cv2.resize(z, sz, interpolation=cv2.INTER_AREA)
    def feel(z): y = cv2.cvtColor(z, cv2.COLOR_BGR2GRAY).astype("f4"); return np.concatenate([cv2.GaussianBlur(z, (0, 0), 1.2).astype("f4").ravel() / 60, 1.1 * np.log1p(cv2.blur(np.abs(cv2.Sobel(y, 5, 1, 0)), (9, 9))).ravel(), 1.1 * np.log1p(cv2.blur(np.abs(cv2.Sobel(y, 5, 0, 1)), (9, 9))).ravel()])
    T = list(range(s, e + 1)); A, B = crop(F[s]), crop(F[e]); real = np.stack([feel(crop(F[i])) for i in T]); fa, fb = feel(A), feel(B); ks = np.linspace(.03, .97, 16); res = []
    top, low = max(lum[s], lum[e]), min(lum[s], lum[e]); white = float((g[s:e + 1] > .88).mean((1, 2)).max()); no = {k for k, bad in (("dip-black", lum[s:e + 1].min() > .45 * low + .02), ("flash", lum[s:e + 1].max() < top + .12 or white < .35), ("dip-white", lum[s:e + 1].max() < top + .12 or white < .35)) if bad}
    for kind, fn in variants(transition):
        if kind in no: continue
        fk = np.stack([fa] + [feel(fn(A, B, float(k))) for k in ks] + [fb]); C = np.stack([np.abs(real - f).mean(1) for f in fk], 1); P = np.full(C.shape, 1e9); P[0] = C[0]; P[0, 1:] += .15; bk = np.zeros(C.shape, int)
        for i in range(1, len(C)):                                          # the transition only runs forwards, and not in one jump
            for j in range(C.shape[1]):
                q = P[i - 1, max(0, j - 6):j + 1]; m = int(np.argmin(q)); P[i, j] = q[m] + C[i, j]; bk[i, j] = max(0, j - 6) + m
        path = [C.shape[1] - 1]
        for i in range(len(C) - 1, 0, -1): path.append(int(bk[i, path[-1]]))
        gap = np.abs(fa - fb).mean() + 1e-6; far_ = np.array([min(np.abs(f - fa).mean(), np.abs(f - fb).mean()) / gap > .1 for f in fk]); kk = np.r_[0, ks, 1]
        path = np.array(path[::-1]); on = np.where(far_[path])[0]; half = np.where(kk[path] >= .5)[0]; res.append((float(P[-1, -1] / len(C)), kind, on, int(half[0]) if len(half) else len(T) // 2))
    cut = min(float(np.r_[np.abs(real[:i] - fa).mean(1), np.abs(real[i:] - fb).mean(1)].mean()) for i in range(1, len(T))); res.sort(key=lambda z: z[0]); v, kind, on, half = res[0]
    if not len(on): return None
    a, b = s + int(on[0]), s + int(on[-1]); at = s + half
    if pas == 1 and b - a >= 2:                                             # again, from the frames right beside it, so movement inside the shots matters less
        t = name(F, g, H, d, max(lo, a - 3), min(hi, b + 3), lo, hi, fps, transition, 2)
        if t: return {**t, "_whole": bool(on[0] > 0 and on[-1] < len(T) - 1)}
    # pixels that each switch once from one picture to the other, in no shape we know: a torn or inky edge
    G_ = np.stack([crop(F[i]).astype("f4") for i in T]); da, db = np.abs(G_ - A.astype("f4")).mean(3), np.abs(G_ - B.astype("f4")).mean(3); far = np.abs(A.astype("f4") - B).mean(2) > 26
    rel = np.minimum(da, db) / np.maximum(np.abs(A.astype("f4") - B).mean(2), 1)
    if far.mean() > .2:
        ca, cb = np.cumsum(da, 0), np.cumsum(db[::-1], 0)[::-1]; free = np.minimum.reduce([ca[i - 1] + cb[i] for i in range(1, len(T))]) / len(T); edge = float((rel[:, far] > .32).mean()); mids = [i for i in range(len(T)) if .15 < float((db[i] < da[i])[far].mean()) < .85]
        if len(mids) >= 2 and edge < .12 and kind not in ("wipe", "circle", "blinds") and not kind.startswith(("push", "slide", "whip")) and float(free[far].mean()) < 11: kind = "ink"
        elif len(mids) >= 2 and edge < .1 and kind in ("wipe", "circle", "blinds") and v > .16 and float(free[far].mean()) < 7: kind = "ink"
    side = np.array([float(np.abs(f - fa).mean() - np.abs(f - fb).mean()) for f in real]); side = np.sign(np.where(np.abs(side) < .15 * np.abs(fa - fb).mean(), 0, side)); side = side[side != 0]; flips = int((np.diff(side) != 0).sum()); split = lambda f: float(np.abs((q := f[..., 2].astype("f4") - f[..., 0]) - cv2.blur(q, (15, 1))).mean()); m = list(range(a, b + 1)); ch = float(np.median([split(F[i]) for i in m])) / max(split(F[s]), split(F[e]), .5)
    if (flips >= 3 or (ch > 1.35 and v > .7 * cut) or (v > .78 * cut and v > .28 and b - a > 2)) and kind not in ("flash", "dip-black", "dip-white"): kind = "glitch"
    if kind == "dip-white" and (b - a) / fps < .3: kind = "flash"
    if cut < v * 1.06 and cut < .1: return {"at": at, "len": 0, "type": "cut"}
    other = [z for z in res if z[1].split("-")[0] != kind.split("-")[0]]; return {"at": at, "len": r3((b - a + 1) / fps), "type": kind, "sure": r3(clamp01((other[0][0] - v) / max(v, .02) * 2)) if other else 1, "next_best": [z[1] for z in other[:2]], "_err": r3(v), "_cut": r3(cut), "_whole": bool(on[0] > 0 and on[-1] < len(T) - 1), "_flips": flips, "_split": r3(ch)}


clamp01 = lambda x: max(0., min(1., x))
_dis = None
def flow(a, b):
    global _dis; _dis = _dis or cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST); return _dis.calc(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), None)


# ---------- one shot ----------
def camera(F, fps):
    """How the camera moves over a shot: pan and tilt in screen widths a second, zoom in % a second, shake, and how much moves in the picture."""
    n, h, w = F.shape[:3]
    if n < 3: return {"pan": 0, "tilt": 0, "zoom": 0, "shake": 0, "action": 0, "move": "still"}
    st = max(1, round(fps / 15)); P, act = [], []; y, x = np.mgrid[0:h:8, 0:w:8]; pts = np.float32(np.stack([x.ravel(), y.ravel()], 1))
    for i in range(0, n - st, st):
        f = flow(F[i], F[i + st])[::8, ::8].reshape(-1, 2); T, ok = cv2.estimateAffinePartial2D(pts, pts + f, ransacReprojThreshold=1.2, maxIters=300)
        if T is None: continue
        z = math.hypot(T[0, 0], T[1, 0]); c = T @ np.array([w / 2, h / 2, 1]) - np.array([w / 2, h / 2]); P.append((c[0] / w, c[1] / h, z - 1, math.atan2(T[1, 0], T[0, 0]))); act.append(np.hypot(*(f - (pts @ T[:, :2].T + T[:, 2] - pts)).T).mean() / w)
    if not P: return {"pan": 0, "tilt": 0, "zoom": 0, "shake": 0, "action": 0, "move": "still"}
    P = np.array(P); k = fps / st; v = np.median(P, 0) * k; s = P - np.stack([np.convolve(np.pad(P[:, j], 3, "edge"), np.ones(7) / 7, "valid") for j in range(4)], 1); shake = float(np.hypot(s[:, 0], s[:, 1]).mean() * k + np.abs(s[:, 3]).mean() * k * .5)
    mv = "push in" if v[2] > .025 else "pull out" if v[2] < -.025 else ""; pan = "" if abs(v[0]) < .05 else "pan right" if v[0] < 0 else "pan left"; tilt = "" if abs(v[1]) < .05 else "tilt down" if v[1] < 0 else "tilt up"; lab = " + ".join(z for z in (mv, pan, tilt) if z) or ("handheld" if shake > .06 else "still")
    return {"pan": r3(v[0]), "tilt": r3(v[1]), "zoom": r3(v[2]), "shake": r3(shake), "action": r3(np.mean(act) * k), "move": lab}


def big(path, p, t, w=960):
    r = M.ff("-ss", f"{max(0, min(t, p['v_duration'] - .05)):.3f}", "-i", path, "-frames:v", 1, "-vf", (M.HDR_FIX + "," if p["hdr"] else "") + f"scale='min({w},iw)':-2", "-f", "image2pipe", "-c:v", "png", "-", ok=True); return cv2.imdecode(np.frombuffer(r.stdout, "u1"), 1) if r.stdout else None


def framing(im):
    f = E.faces(im, .75); h = im.shape[0]
    if not f: return {"faces": 0, "size": None}
    t = max(v[3] for v in f) / h; return {"faces": len(f), "size": "close-up" if t > .32 else "medium" if t > .14 else "wide"}


# ---------- sound ----------
def beats(x, sr=M.SR):
    """Tempo and beats: rises in energy across the spectrum, the period that explains them best, then the path of beats through them."""
    y = x.mean(1); hop, win = 480, 2048; n = (len(y) - win) // hop
    if n < 200: return None
    W = np.hanning(win); S = np.stack([np.abs(np.fft.rfft(y[i * hop:i * hop + win] * W)) for i in range(n)]); fq = np.fft.rfftfreq(win, 1 / sr); ed = np.geomspace(35, 12000, 33); B = np.stack([S[:, (fq >= a) & (fq < max(b, a + 24))].mean(1) if ((fq >= a) & (fq < max(b, a + 24))).any() else np.zeros(n) for a, b in zip(ed, ed[1:])], 1); B = np.log1p(300 * B / (B.max() + 1e-9)); o = np.maximum(0, np.diff(B, axis=0, prepend=B[:1])); lo = o[:, :9].mean(1); o = o.mean(1) + .8 * lo; o = np.maximum(0, o - np.convolve(o, np.ones(41) / 41, "same")); o = o / (o.std() + 1e-9); fr = sr / hop
    if o.max() < 2.5: return None
    lags = np.arange(int(fr * 60 / 190), int(fr * 60 / 58) + 1); ac = np.array([(o[l:] * o[:-l]).mean() for l in lags]); two = np.array([(o[2 * l:] * o[:-2 * l]).mean() if 2 * l < n - 50 else 0 for l in lags]); half = np.array([(o[int(round(l / 2)):] * o[:n - int(round(l / 2))]).mean() for l in lags]); pr = np.exp(-.5 * (np.log2(fr * 60 / lags / 115) / .75) ** 2); sc = (ac + .5 * two + .25 * half) * pr; l = lags[int(np.argmax(sc))]; best = None
    for per in np.arange(l - 1.5, l + 1.51, .05):                      # settle the tempo exactly over the whole piece
        ph = np.arange(0, per, 1.); v = [o[np.clip((q + per * np.arange(int((n - q) / per))).round().astype(int), 0, n - 1)].mean() for q in ph]
        if best is None or max(v) > best[0]: best = (max(v), per)
    per = best[1]; C = o.copy(); back = -np.ones(n, int)
    for i in range(int(per * .5), n):
        a, b = max(0, int(i - per * 1.6)), max(1, int(i - per * .6)); j = np.arange(a, b); q = C[a:b] - 140 * (np.log((i - j) / per)) ** 2 * .5; k = int(np.argmax(q))
        if q[k] > 0: C[i] += q[k]; back[i] = a + k
    i = int(n - per + np.argmax(C[int(n - per):])); bt = []
    while i >= 0: bt.append(i); i = back[i]
    bt = np.array(bt[::-1]); t = bt / fr + win / 2 / sr - .012; clear = float(o[bt].mean() / (o.mean() + 1e-9)); reg = np.polyfit(np.arange(len(t)), t, 1) if len(t) > 3 else (per / fr, 0); return {"bpm": round(60 / reg[0], 1), "beats": [r3(v) for v in t], "clear": round(clear, 1), "steady": bool(len(t) > 3 and np.abs(t - np.polyval(reg, np.arange(len(t)))).max() < .06)}


def curve(x, sr=M.SR, hop=.25): n = int(hop * sr); return [round(float(20 * np.log10(np.sqrt((x[i:i + n] ** 2).mean()) + 1e-5)), 1) for i in range(0, max(1, len(x) - n // 2), n)]


def sound(path, p, words=True):
    if not p["audio"]: return None
    x = M.load(path)
    if len(x) < M.SR // 4 or np.abs(x).max() < 1e-3: return {"silent": True}
    b = beats(x); c = curve(x); w = M.listen(x, M.SR) if words else []; jumps = [r3(i * .25) for i in range(4, len(c)) if c[i] - np.mean(c[i - 4:i]) > 6 and c[i] > -30]; talk = sum(z["b"] - z["a"] for z in w); wt = " ".join(z["w"] for z in w)
    return {**{k: round(v, 1) for k, v in M.loudness(x).items() if isinstance(v, (int, float))}, "tempo": b if b and b["clear"] > 1.6 else None, "energy": c, "lifts": [j for i, j in enumerate(jumps) if not i or j - jumps[i - 1] > 1], "words": w, "talking": r3(talk / (len(x) / M.SR)), "words_per_minute": round(len(w) / max(1, (w[-1]["b"] - w[0]["a"])) * 60) if len(w) > 6 else None, "said": wt}


# ---------- pictures to look at ----------
def tiles(rows, path, tw):
    """rows: lists of (picture, label, colour)."""
    th = max(round(tw * im.shape[0] / im.shape[1]) for r in rows for im, *_ in r if im is not None); n = max(len(r) for r in rows); O = np.full((len(rows) * (th + 24) + 8, n * (tw + 6) + 6, 3), 236, "u1")
    for y, r in enumerate(rows):
        for x, (im, lab, col) in enumerate(r):
            X, Y = 6 + x * (tw + 6), 20 + y * (th + 24)
            if im is not None: q = cv2.resize(im, (tw, round(tw * im.shape[0] / im.shape[1])), interpolation=cv2.INTER_AREA)[:th]; O[Y:Y + q.shape[0], X:X + tw] = q
            cv2.putText(O, lab, (X, Y - 5), cv2.FONT_HERSHEY_SIMPLEX, .4, col, 1, cv2.LINE_AA)
    M.imwrite(str(path), O); return str(path)


def study(path, out=None, words=True, quiet=False):
    p = M.probe(path); fps = min(30, p["fps"] or 30); F = frames(path, p, fps); N = len(F); tl = Path(path).with_suffix(".timeline.json"); tl = json.loads(tl.read_text(encoding="utf-8")) if tl.exists() and quiet else None
    if tl and abs(tl["duration"] - p["v_duration"]) < .1: g, _ = signature(F); act = np.r_[0, np.abs(np.diff(g, axis=0)).mean((1, 2))]; tr = [{"at": int(round(c * fps)), "len": l, "type": k or "cut"} for c, k, l in zip(tl["cuts"], tl["transitions"], tl["transition_len"])]     # a film we cut ourselves: its own list is exact
    else: tr, act = transitions(F, fps)
    dur = p["v_duration"] or N / fps; ed = [0] + [t["at"] for t in tr] + [N]; S = []
    for i, (a, b) in enumerate(zip(ed, ed[1:])):
        la = tr[i - 1]["len"] * fps / 2 if i else 0; lb = tr[i]["len"] * fps / 2 if i < len(tr) else 0; q0, q1 = int(min(a + la, b - 1)), int(max(b - lb, a + la + 1)); mid = (q0 + q1) / 2 / fps; im = big(path, p, mid); im = F[int(mid * fps)] if im is None else im; k = F[q0:q1][::max(1, (q1 - q0) // 6)]; x, y, why = E.subject(im, None)
        S.append({"n": i + 1, "start": r3(a / fps), "end": r3(b / fps if i < len(tr) else dur), "len": r3((b - a) / fps), **camera(F[q0:q1], fps), **framing(im), "subject": [r3(x), r3(y), why], "sharp": round(E.sharpness(im), 1), "colour": G.stats(k[..., ::-1]), "to": None if i == len(tr) else {"type": tr[i]["type"], "dur": tr[i]["len"], **({"sure": tr[i]["sure"]} if "sure" in tr[i] else {}), **({"jump": True} if tr[i].get("jump") else {})}, "_im": im})
    a = sound(path, p, words); L = np.array([s["len"] for s in S]); cuts = [s["end"] for s in S[:-1]]; R = {"file": str(path), "duration": r3(dur), "size": [p["w"], p["h"]], "fps": r3(p["fps"]), "shots": S, "cuts": cuts, "average_shot": r3(L.mean()), "median_shot": r3(np.median(L)), "first_3s_cuts": sum(c < 3 for c in cuts), "colour": G.stats(F[::max(1, N // 40), ::2, ::2, ::-1]), "transitions": {k: sum((s["to"] or {}).get("type") == k for s in S) for k in sorted({s["to"]["type"] for s in S if s["to"]})}, "sound": a}
    if a and a.get("tempo") and cuts: B = np.array(a["tempo"]["beats"]); o = [float(np.abs(B - c).min()) for c in cuts]; h = 60 / a["tempo"]["bpm"]; R["cuts_on_beat"] = r3(np.mean([v < .08 for v in o])); R["chance_on_beat"] = r3(min(1, .16 / h))
    if out:
        o = Path(out); o.mkdir(parents=True, exist_ok=True); st = Path(path).stem; wide = p["w"] > p["h"]; tw, per = (300, 5) if wide else (190, 8); T = [(s["_im"], f"{s['n']}  {s['start']:.2f}-{s['end']:.2f}  {s['move'][:14]}", (30, 30, 30)) for s in S]; R["sheet"] = tiles([T[i:i + per] for i in range(0, len(T), per)], o / f"{st}-shots.png", tw)
        q = [t for t in tr if t["len"]]
        if q: tiles([[(F[int(np.clip(t["at"] + z * t["len"] * fps, 0, N - 1))], f"{t['at'] / fps:.2f}s {t['type']}" if z == -.6 else "", (0, 0, 180)) for z in (-.6, -.35, -.15, 0, .15, .35, .6)] for t in q], o / f"{st}-transitions.png", 170 if wide else 110)
        board(R, act, fps, o / f"{st}-timeline.png")
    for s in S: s.pop("_im")
    if out: (o / f"{st}.json").write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")
    if not quiet: tell(R, out, path)
    return R


def board(R, act, fps, path):
    """One strip: shots, movement, loudness, beats and words against time."""
    W, H = 1500, 330; O = np.full((H, W, 3), 250, "u1"); d = R["duration"]; X = lambda t: int(10 + t / d * (W - 20)); col = [(214, 196, 170), (190, 214, 196)]
    for s in R["shots"]: cv2.rectangle(O, (X(s["start"]), 24), (X(s["end"]) - 1, 64), col[s["n"] % 2], -1); cv2.putText(O, str(s["n"]), (X(s["start"]) + 3, 50), 0, .42, (40, 40, 40), 1, cv2.LINE_AA)
    for s in R["shots"][:-1]:
        t = s["to"]
        if t["type"] != "cut": cv2.putText(O, t["type"], (X(s["end"]) - 14, 18), 0, .36, (0, 0, 190), 1, cv2.LINE_AA)
    a = np.convolve(act, np.ones(5) / 5, "same"); a = a / (np.percentile(a, 97) + 1e-6); cv2.polylines(O, [np.int32([(X(i / fps), 136 - 60 * min(1, v)) for i, v in enumerate(a)])], False, (180, 90, 30), 1, cv2.LINE_AA); cv2.putText(O, "movement", (12, 84), 0, .36, (180, 90, 30), 1, cv2.LINE_AA); s = R["sound"] or {}
    if s.get("energy"): e = np.clip((np.array(s["energy"]) + 48) / 42, 0, 1); cv2.polylines(O, [np.int32([(X(i * .25 + .12), 222 - 70 * v) for i, v in enumerate(e)])], False, (40, 120, 40), 2, cv2.LINE_AA); cv2.putText(O, "loudness", (12, 150), 0, .36, (40, 120, 40), 1, cv2.LINE_AA)
    for b in (s.get("tempo") or {}).get("beats", []): cv2.line(O, (X(b), 226), (X(b), 236), (120, 120, 120), 1)
    last = [0, 0, 0]
    for w in s.get("words", []):
        r = min(range(3), key=lambda i: last[i])
        if last[r] < X(w["a"]): cv2.putText(O, w["w"], (X(w["a"]), 256 + 16 * r), 0, .38, (60, 40, 120), 1, cv2.LINE_AA); last[r] = X(w["a"]) + 8 * len(w["w"]) + 6
    for i in range(0, int(d) + 1, max(1, int(d / 20))): cv2.putText(O, f"{i}s", (X(i), H - 8), 0, .36, (110, 110, 110), 1, cv2.LINE_AA)
    M.imwrite(str(path), O)


def tell(R, out, path):
    s = R["sound"] or {}; print(f"{Path(path).name}: {R['duration']:.2f}s, {R['size'][0]}x{R['size'][1]} at {R['fps']:g} fps. {len(R['shots'])} shots, average {R['average_shot']:.2f}s, middle {R['median_shot']:.2f}s, {R['first_3s_cuts']} cuts in the first 3 seconds.")
    for z in R["shots"]: t = z["to"]; print(f"  {z['n']:>2}  {z['start']:6.2f}-{z['end']:6.2f}  {z['len']:5.2f}s  {z['move']:<20} {(z['size'] or ('people' if z['faces'] else '')):<9} light {z['colour']['bright']:>4.0f}  colour {z['colour']['colour']:>3.0f}  warmth {z['colour']['warmth']:>+4.0f}  " + ("" if not t else "-> " + ("jump cut" if t.get("jump") else t["type"]) + (f" {t['dur']:.2f}s" if t["dur"] else "") + (f"  (check by eye; could be {t['type']})" if t.get("sure", 1) < .12 else "")))
    if not s: print("  No sound.")
    elif s.get("silent"): print("  The sound track is silent.")
    else:
        print(f"  Sound: {s['lufs']} LUFS, peak {s['peak']} dB." + (f" Music near {s['tempo']['bpm']} bpm" + (", steady" if s["tempo"]["steady"] else ", drifting or live") + "." if s["tempo"] else " No clear beat.") + (f" {R['cuts_on_beat']:.0%} of cuts land on a beat (chance alone would give {R['chance_on_beat']:.0%})." if "cuts_on_beat" in R else "") + (f" Lifts at {s['lifts'][:8]}." if s["lifts"] else ""))
        if s["words"]: print(f"  Heard ({s['words_per_minute'] or '?'} words a minute; over music this can be wrong): {s['said'][:400]}")
    if out: print(f"  Look at: {R['sheet']}" + (f", {Path(out) / (Path(path).stem + '-transitions.png')}" if any(z["to"] and z["to"]["dur"] for z in R["shots"]) else "") + f", {Path(out) / (Path(path).stem + '-timeline.png')}")


# ---------- raw footage ----------
def raw(paths, out, words=True):
    o = Path(out); o.mkdir(parents=True, exist_ok=True); all_, rep = [], []
    for path in paths:
        st = Path(path).stem
        if Path(path).suffix.lower() in STILL:
            im = M.imread(str(path))
            if im is None: print(f"{path}: couldn't be opened"); continue
            x, y, why = E.subject(im); all_.append({"src": str(path), "photo": True, "in": 0, "len": 99, "score": 70, "colour": G.stats(cv2.resize(im, (240, 240))[..., ::-1]), "subject": [r3(x), r3(y), why], **framing(im), "action": 0, "move": "still", "shake": 0, "pan": 0, "tilt": 0, "zoom": 0, "flags": [], "size_px": [im.shape[1], im.shape[0]]}); print(f"{Path(path).name}: photo {im.shape[1]}x{im.shape[0]}"); continue
        p = M.probe(path); fps = min(12, p["fps"] or 12); F = frames(path, p, fps, budget=3e8); N = len(F); tr, _ = transitions(F, fps) if N > 6 else ([], 0); ed = [0] + [t["at"] for t in tr] + [N]; w = max(4, round(1.5 * fps)); hop = max(2, round(.5 * fps)); Q = []
        g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in F]; sh = np.array([np.percentile(np.abs(cv2.Laplacian(x.astype("f4"), 5)), 97) for x in g]); lu = np.array([x.mean() for x in g]) / 255; cl = np.array([(x > 251).mean() for x in g]); top = np.percentile(sh, 90) + 1e-3; act = np.r_[0, [np.abs(a.astype("f4") - b).mean() / 255 for a, b in zip(g, g[1:])]]
        H_, W_ = F.shape[1:3]; yy, xx = np.mgrid[0:H_, 0:W_]; cw = np.exp(-(((xx / W_ - .5) / .3) ** 2 + ((yy / H_ - .5) / .36) ** 2)); cw = cw / cw.sum(); usual = np.median(F[::max(1, N // 60)], 0).astype("f4")
        here = np.array([float((cw * (np.abs(f.astype("f4") - usual).max(2) > 26)).sum()) for f in F]); hot = max(.05, float(np.percentile(here, 92)))      # is something in the middle that isn't usually there?
        for a, b in zip(ed, ed[1:]):
            for i in range(a, max(a + 1, b - w + 1), hop):
                j = min(b, i + w)
                if j - i < 4: continue
                c = camera(F[i:j], fps); s = float(sh[i:j].mean() / top); l = float(lu[i:j].mean()); fl = []
                if s < .45: fl.append("soft")
                if c["shake"] > .16: fl.append("shaky")
                if l < .12: fl.append("dark")
                if cl[i:j].mean() > .16: fl.append("blown out")
                Q.append({"i": i, "j": j, "score": 24 * clamp01(s) + 16 * (1 - clamp01(c["shake"] / .25)) + 10 * clamp01(1 - abs(l - .46) / .4) + 12 * clamp01(c["action"] / .06 + abs(c["zoom"]) * 3 + abs(c["pan"]) * 1.2) + 26 * clamp01(float(here[i:j].mean()) / hot) + 4 * (not fl), **c, "flags": fl, "light": l})
        dl = p["v_duration"]; T = []; used = []
        for q in sorted(Q, key=lambda z: -z["score"]):                     # the best moments, spread out, one look per place
            if len(used) >= max(4, min(14, int(dl / 3))): break
            if any(abs(q["i"] - u["i"]) < w * .95 for u in used): continue
            used.append(q)
        for q in sorted(used, key=lambda z: z["i"]):
            m = (q["i"] + q["j"]) / 2 / fps; im = big(path, p, m); im = F[int(m * fps)] if im is None else im; x, y, why = E.subject(im, cv2.resize(F[max(0, int(m * fps) - 2)], (im.shape[1], im.shape[0]))); f = framing(im); lo = max(e for e in ed if e <= q["i"]); hi = min(e for e in ed if e >= q["j"]); r = {"src": str(path), "in": r3(q["i"] / fps), "out": r3(q["j"] / fps), "room": [r3(lo / fps), r3(min(hi / fps, dl))], "score": round(q["score"] + (8 if f["faces"] else 0)), **{k: q[k] for k in ("pan", "tilt", "zoom", "shake", "action", "move", "flags")}, **f, "subject": [r3(x), r3(y), why], "colour": G.stats(F[q["i"]:q["j"]:3, ..., ::-1])}; all_.append(r); T.append((im, f"{len(all_) - 1}: {r['in']:.1f}s {r['score']} {' '.join(q['flags']) or q['move']}"[:34], (0, 0, 190) if q["flags"] else (30, 30, 30)))
        a = sound(path, p, words) if p["audio"] else None; wd = p["w"] > p["h"]; per, tw = (5, 300) if wd else (7, 200)
        if T: tiles([T[i:i + per] for i in range(0, len(T), per)], o / f"{st}-moments.png", tw)
        bad = [f"{k} {np.mean([k in q['flags'] for q in Q]):.0%}" for k in ("soft", "shaky", "dark", "blown out") if Q and np.mean([k in q["flags"] for q in Q]) > .15]; info = {"src": str(path), "duration": r3(dl), "size": [p["w"], p["h"]], "fps": r3(p["fps"]), "hdr": bool(p["hdr"]), "rotated": p["rotation"], "faults": bad, "words": (a or {}).get("words", []), "said": (a or {}).get("said", ""), "sound": None if not a or a.get("silent") else {"lufs": a["lufs"], "peak": a["peak"]}}; rep.append(info)
        print(f"{Path(path).name}: {dl:.1f}s, {p['w']}x{p['h']} at {p['fps']:g} fps" + (", HDR (will be converted)" if p["hdr"] else "") + (f", {len(tr)} cuts already in it" if tr else "") + (f". Watch for: {', '.join(bad)}" if bad else "") + f". {len(T)} moments: {o / (st + '-moments.png')}" + (f"\n    says: {info['said'][:300]}" if info["said"] else ""))
        if min(p["w"], p["h"]) < 700: print(f"    small picture ({p['w']}x{p['h']}): cropping it to a tall frame will look soft")
    (o / "raw.json").write_text(json.dumps({"files": rep, "moments": all_}, indent=1, ensure_ascii=False), encoding="utf-8"); print(f"Moments: {o / 'raw.json'} ({len(all_)}). Look at each sheet and note what is happening in each before choosing.")


# ---------- the reference's shape, filled with the raw footage ----------
def match(ref, rawf, out, size=None, music=None, bpm_words=True):
    R, W = M.read_json(ref), M.read_json(rawf); Q = W["moments"]; base = Path(out).resolve().parent; base.mkdir(parents=True, exist_ok=True)
    if not Q: M.fail("no usable moments in the raw footage")
    small = {f["src"]: min(f["size"]) < 700 for f in W["files"]}; B = M.read_json(music)["beats"] if music else None; used, clips = [], []; sz = size or ([1080, 1920] if R["size"][0] < R["size"][1] else [1920, 1080] if R["size"][0] > R["size"][1] else [1080, 1080]); act = sorted(z["action"] for z in R["shots"]); qa = sorted(q["action"] for q in Q); rank = lambda v, s: np.searchsorted(s, v) / max(1, len(s)); n = len(R["shots"]); t = 0.
    ends = [s["end"] for s in R["shots"]]
    if B: e2 = [float(min(B, key=lambda b: abs(b - e))) if min(abs(b - e) for b in B) < .2 else e for e in ends[:-1]] + [ends[-1]]; ends = e2 if all(b - a > .15 for a, b in zip([0] + e2, e2)) else ends
    for i, (s, e) in enumerate(zip(R["shots"], ends)):
        d = e - t; t = e; best = None
        for k, q in enumerate(Q):
            tail = (s["to"] or {}).get("dur", 0) / 2; need = d + .1; av = 99 if q.get("photo") else q["room"][1] - q["room"][0]; c = q["score"] / 100 * 1.6
            if not q.get("photo") and av < need + tail: c -= 1.2 * (need + tail - av)
            c -= .7 * abs(rank(q["action"], qa) - rank(s["action"], act)); c += .5 * (q["size"] == s["size"] and s["size"] is not None) - .25 * (bool(q["faces"]) != bool(s["faces"])) - .15 * abs(q["colour"]["bright"] - s["colour"]["bright"]) / 40
            for a, b in ((q["pan"], s["pan"]), (q["tilt"], s["tilt"])): c += .2 * (a * b > .002) - .15 * (a * b < -.002)
            c -= .3 * len(q["flags"]); c -= 1.1 * sum(u == k for u in used) + .5 * (bool(used) and used[-1] == k); c -= .35 * bool(clips and clips[-1]["src"] == q["src"] and len({z["src"] for z in Q}) > 1); c += .35 * (q["score"] / 100) * (i in (0, n - 1))
            if best is None or c > best[0]: best = (c, k)
        k = best[1]; q = Q[k]; again = sum(u == k for u in used); used.append(k); m = {"src": q["src"], "slot": i + 1, "dur": r3(d), "focus": "auto", "sharpen": .2}
        if not q.get("photo"):
            tl = (s["to"] or {}).get("dur", 0) / 2; hd = clips[-1].get("to", {}).get("dur", 0) / 2 if clips else 0; lo, hi = q["room"]; c = (q["in"] + q["out"]) / 2 + again * d * 1.05; a = max(lo + hd, min(c - d / 2, hi - d - tl - .08)); sp = 1.
            if hi - lo < d + hd + tl + .1: sp = max(.4, (hi - lo - .1) / (d + hd + tl)); a = lo + hd * sp
            m["in"] = r3(max(0, a)); m.update({"speed": r3(sp)} if sp < 1 else {}); m.update({"stabilise": True} if q["shake"] > .1 else {})
        z = s["zoom"] * d
        if abs(s["zoom"]) > .025 and abs(q["zoom"]) < .02: m["zoom"] = [1.0, r3(1 + min(.35, z))] if z > 0 else [r3(1 + min(.35, -z)), 1.0]     # the reference's push, if the footage hasn't one of its own
        elif q.get("photo"): m["zoom"] = [1.0, r3(1 + min(.12, .04 * d + .03))]
        m["match"] = {k: R["colour"][k] for k in ("mean", "std", "q")}; m["match_strength"] = .7; m.update({"denoise": .6} if not q.get("photo") and small.get(q["src"]) else {})
        if s["to"] and s["to"]["type"] != "cut": m["to"] = {"type": s["to"]["type"], "dur": max(.1, s["to"]["dur"])}
        import os
        m["src"] = os.path.relpath(Path(m["src"]).resolve(), base); clips.append(m)
    a = R["sound"] or {}; tp = a.get("tempo"); E_ = {"size": sz, "fps": 30, "clips": clips, "auto_sfx": True, "music": {"file": "audio/music.wav"}}; Path(out).write_text(json.dumps(E_, indent=1), encoding="utf-8"); hits = [e for s, e in zip(R["shots"], ends) if s["to"] and s["to"]["type"] != "cut"][:3] or a.get("lifts", [])[:2]
    print(f"Draft edit: {out}. {n} shots, {ends[-1]:.2f}s, using {len(set(used))} of {len(Q)} moments.")
    for m, k in zip(clips, used): print(f"  {m['slot']:>2}  {m['dur']:5.2f}s  moment {k:<3} {Path(m['src']).name[:32]:<32} from {m.get('in', 0):6.2f}  {(m.get('to') or {}).get('type', 'cut')}")
    if len(set(used)) < len(used): print("  Some moments are used twice because there isn't enough different footage. Ask for more, or drop shots.")
    print("Before rendering: open the moments sheets and swap clips so the story makes sense. This draft matches rhythm, movement and colour; it can't tell what a shot means.")
    if tp: print(f"Music with the same pulse, newly made: python make_sound.py music --style <style> --bpm {tp['bpm']} --length {ends[-1]:.2f}" + (f" --hits {','.join('%.2f' % h for h in hits)}" if hits else "") + " --out audio/music.wav\nThen run --match again with --music audio/music.beats.json so the cuts sit on its beats.")
    return E_


def true_edges(words, x, sr=M.SR):
    """The speech reader runs each word up to the next one. Find where the voice really starts and stops."""
    h = sr // 100; y = x.mean(1) if x.ndim > 1 else x; e = 20 * np.log10(np.sqrt((y[:len(y) // h * h].reshape(-1, h) ** 2).mean(1)) + 1e-6); e = np.convolve(e, np.ones(3) / 3, "same"); lim = max(np.percentile(e, 95) - 34, np.percentile(e, 6) + 9); on = e > lim; out = []
    for i, w in enumerate(words):
        a, b = int(w["a"] * 100), int(w["b"] * 100); a0 = max(int(words[i - 1]["a"] * 100) + 8 if i else 0, a - 12); k = np.where(on[a0:max(b, a + 2)])[0]
        if not len(k): out.append(dict(w)); continue
        g = np.split(k, np.where(np.diff(k) > 16)[0] + 1); near = min(g, key=lambda q: abs(a0 + q[0] - a)) if len(g) > 1 else g[0]; q = near if len(g) == 1 or a0 + near[-1] > a + 5 else g[-1]; st, en = (a0 + q[0]) / 100, (a0 + q[-1] + 1) / 100; out.append({**w, "a": round(max(st, w["a"] - .12), 3), "b": round(max(en, st + .06), 3)})
    for u, v in zip(out, out[1:]): v["a"] = max(v["a"], u["a"] + .04); u["b"] = min(u["b"], v["a"])
    return out


def tighten(path, out, gap=.32, pad=.09, keep_um=False, size=None):
    """Someone talking: keep the sentences, lose the waiting."""
    p = M.probe(path)
    if not p["audio"]: M.fail("there's no sound in this file, so there's no speech to work from")
    import make_voice as V, tempfile, os
    with tempfile.TemporaryDirectory() as tmp: V.cleaned(path, f"{tmp}/v.wav"); x = M.load(f"{tmp}/v.wav")
    W = M.listen(x, M.SR)
    if W is None: M.fail("the speech reader isn't available here, so pauses can't be found by their words")
    W = true_edges(W, x); um = {"um", "uh", "umm", "uhh", "erm", "hmm", "mm", "mhm", "ah", "er"}; short = {"yes", "no", "now", "hey", "hi", "go", "why", "wow", "ok", "so", "see", "one", "two", "six", "ten", "yep", "nope", "try", "buy", "eat", "new", "hot", "big", "fun", "boom", "stop", "wait", "look", "done", "free"}; key = lambda w: w["w"].lower().strip(".,?!")
    alone = lambda i: (i == 0 or W[i]["a"] - W[i - 1]["b"] > .3) and (i == len(W) - 1 or W[i + 1]["a"] - W[i]["b"] > .3) and len(key(W[i])) <= 3 and W[i]["b"] - W[i]["a"] < .8 and key(W[i]) not in short      # an "um" on its own is often misheard as some odd syllable
    K = [w for i, w in enumerate(W) if keep_um or key(w) not in um and not alone(i)]; gone = [w for w in W if w not in K]
    if len(K) < 3: M.fail("hardly any speech was heard")
    seg = []
    for w in K:
        cut = seg and (w["a"] - seg[-1][1] > gap or any(seg[-1][1] - .01 <= u["a"] <= w["a"] for u in gone))
        if not seg or cut: seg.append([w["a"], w["b"], [w]])
        else: seg[-1][1] = w["b"]; seg[-1][2].append(w)
    clips, words, t = [], [], 0.
    for i, (a, b, ws) in enumerate(seg):
        a0 = max(a - pad, seg[i - 1][1] + .01 if i else 0, 0); b0 = min(b + pad + .05, (seg[i + 1][0] - .01) if i + 1 < len(seg) else p["v_duration"], p["v_duration"]); d = round((b0 - a0) * 30) / 30; clips.append({"src": os.path.relpath(Path(path).resolve(), Path(out).resolve().parent), "in": r3(a0), "dur": r3(d), "sound": 1.0, "speech": True, "clean": True, **({"zoom": 1.12} if i % 2 else {})}); words += [{"w": w["w"], "a": r3(w["a"] - a0 + t), "b": r3(min(w["b"] - a0, d) + t), "line": i} for w in ws]; t += d
    o = Path(out); o.parent.mkdir(parents=True, exist_ok=True); wf = o.with_name(o.stem + ".words.json"); wf.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8"); sz = size or ([1080, 1920] if p["h"] >= p["w"] else [1920, 1080]); o.write_text(json.dumps({"size": sz, "fps": 30, "clips": clips, "captions": {"words": wf.name, "style": "pop"}}, indent=1), encoding="utf-8"); gone_ = ": " + ", ".join("%s at %.1fs" % (w["w"], w["a"]) for w in gone) if gone else ""; print(f"{out}: {p['v_duration']:.1f}s down to {t:.1f}s in {len(clips)} pieces; {len(gone)} hesitations removed{gone_}. Alternate pieces are framed 12% closer to hide the joins.\nSaid: {' '.join(w['w'] for w in words)}\nRead that through: cut repeated starts and anything off the point before rendering.")


def compare(a, b, out):
    A, B = study(a, out, words=False, quiet=True), study(b, out, words=False, quiet=True); o = Path(out); ca, cb = A["cuts"], B["cuts"]; pa, pb = M.probe(a), M.probe(b); rows, L = [], []; off = [min(((abs(x - y), y) for y in cb), default=(9, 0)) for x in ca]; hit = [v for v, _ in off if v <= .12]; ta = [s["to"]["type"] for s in A["shots"][:-1]]; tb = {c: s["to"]["type"] for c, s in zip(cb, B["shots"][:-1])}; okt = sum(v <= .12 and tb[y].split("-")[0] == t.split("-")[0] for (v, y), t in zip(off, ta)); n = max(len(ca), len(cb), 1)
    mv = lambda R: np.interp(np.linspace(0, 1, 40), [((s["start"] + s["end"]) / 2) / R["duration"] for s in R["shots"]], [s["action"] + abs(s["pan"]) * .3 + abs(s["tilt"]) * .3 + abs(s["zoom"]) for s in R["shots"]]); xa, xb = mv(A), mv(B); cor = float(np.corrcoef(xa, xb)[0, 1]) if xa.std() > 1e-6 and xb.std() > 1e-6 else 0; dl = float(np.linalg.norm(np.array(A["colour"]["mean"]) - B["colour"]["mean"])); sa, sb = A["sound"] or {}, B["sound"] or {}
    say = lambda k, x, y, ok: L.append((k, x, y, "ok" if ok else "LOOK" if ok is False else "eye")); eye = lambda q: True if q else None; say("length", f"{A['duration']:.2f}s", f"{B['duration']:.2f}s", abs(A["duration"] - B["duration"]) < .3); say("shots", len(A["shots"]), len(B["shots"]), abs(len(ca) - len(cb)) <= max(0, len(ca) // 12)); say("cuts in the same place (within 0.12s)", len(ca), len(hit), len(hit) >= .9 * len(ca)); say("typical miss", "", f"{np.median([v for v, _ in off]) * 1000:.0f} ms" if off else "-", not off or np.median([v for v, _ in off]) < .07); say("same kind of transition", len(ta), okt, okt >= .85 * len(ta)); say("light, 0 to 100", A["colour"]["bright"], B["colour"]["bright"], eye(abs(A["colour"]["bright"] - B["colour"]["bright"]) < 9)); say("contrast", A["colour"]["contrast"], B["colour"]["contrast"], eye(abs(A["colour"]["contrast"] - B["colour"]["contrast"]) < 14)); say("colour strength", A["colour"]["colour"], B["colour"]["colour"], eye(abs(A["colour"]["colour"] - B["colour"]["colour"]) < 7)); say("overall colour distance", "0", f"{dl:.1f}", eye(dl < 9))
    if sa.get("tempo") and sb.get("tempo"): q = sb["tempo"]["bpm"] / sa["tempo"]["bpm"]; say("tempo", sa["tempo"]["bpm"], sb["tempo"]["bpm"], min(abs(q - 1), abs(q - 2), abs(q - .5)) < .04); say("cuts on the beat", f"{A.get('cuts_on_beat', 0):.0%}", f"{B.get('cuts_on_beat', 0):.0%}", B.get("cuts_on_beat", 0) >= A.get("cuts_on_beat", 0) - .12)
    if sa.get("lufs") and sb.get("lufs"): say("loudness", sa["lufs"], sb["lufs"], True)
    print(f"{'':<40}{'reference':>12}{'yours':>12}"); [print(f"{k:<40}{str(x):>12}{str(y):>12}  {z}") for k, x, y, z in L]; print(f"{'movement rises and falls together':<40}{'':>12}{cor:>12.2f}  (1 = exactly, 0 = unrelated)"); print("LOOK = fix it. eye = depends on what was filmed; judge it on the side-by-side picture.")
    m = max(4, min(16, len(A["shots"]))); ts = [((s["start"] + s["end"]) / 2) / A["duration"] for s in A["shots"]]; ts = ts if len(ts) <= 16 else list(np.linspace(.02, .98, 16)); T = [[(big(q, pq, t * R["duration"], 480), f"{'ref' if R is A else 'yours'} {t * R['duration']:.2f}s", (30, 30, 30)) for t in ts] for q, pq, R in ((a, pa, A), (b, pb, B))]; per = 8; rows = [r[i:i + per] for i in range(0, len(ts), per) for r in T]; f = tiles(rows, o / "compare.png", 180 if pa["h"] > pa["w"] else 230); print(f"Side by side: {f}")
    for (v, y), x, t in zip(off, ca, ta):
        if v > .12: print(f"  the cut at {x:.2f}s has no partner (nearest {y:.2f}s)")
        elif tb[y].split('-')[0] != t.split('-')[0]: print(f"  at {x:.2f}s the reference uses {t}, yours reads as {tb[y]}")
    A.pop("sheet", 0); json.dump({"rows": L, "movement": r3(cor)}, open(o / "compare.json", "w", encoding="utf-8"), indent=1)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("files", nargs="*"); a.add_argument("--out", default="study"); a.add_argument("--raw", action="store_true"); a.add_argument("--match"); a.add_argument("--with", dest="w"); a.add_argument("--music", help="the .beats.json of the new music"); a.add_argument("--size", help="1080x1920"); a.add_argument("--tighten"); a.add_argument("--keep-um", action="store_true"); a.add_argument("--compare", nargs=2); a.add_argument("--no-words", action="store_true", help="nobody speaks in it: skip the speech reader, and its 105 MB download"); a = a.parse_args()
    for f in a.files + [x for x in [a.match, a.w, a.music, a.tighten] + (a.compare or []) if x]:
        if not Path(f).exists(): M.fail(f"{f} doesn't exist")
    if a.match: match(a.match, a.w or M.fail("--match needs --with raw.json"), a.out, [int(v) for v in a.size.split("x")] if a.size else None, a.music)
    elif a.tighten: tighten(a.tighten, a.out, keep_um=a.keep_um, size=[int(v) for v in a.size.split("x")] if a.size else None)
    elif a.compare: compare(*a.compare, a.out)
    elif not a.files: M.fail("give a video to study")
    elif a.raw: raw(a.files, a.out, not a.no_words)
    else:
        for f in a.files:
            if Path(f).suffix.lower() in STILL: M.fail(f"{Path(f).name} is a photo. Use edit_image.py --look for one photo, or --raw to list it with footage")
            study(f, a.out, not a.no_words)


if __name__ == "__main__": main()
