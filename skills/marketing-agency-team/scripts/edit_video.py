#!/usr/bin/env python3
"""Cut real footage (and photos) into a finished film from an edit list. Picture, transitions, colour, captions and sound in one pass.

  python edit_video.py edit.json --out video/final.mp4            the finished film
  python edit_video.py edit.json --out video/final.mp4 --stills   a sheet: middle of every clip and both sides of every cut (seconds, not minutes)
  python edit_video.py edit.json --out video/draft.mp4 --draft    half size, to judge rhythm
  python edit_video.py --help-edit                                every field of edit.json
"""
import argparse, json, math, os, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M, _grade as G, _see as E
import numpy as np
import cv2
cv2.setNumThreads(1)

HELP = """edit.json
{
 "size": [1080,1920], "fps": 30,
 "look": "warm" | "my.cube" | {"contrast":.1,...} | null      applied to everything, after each clip's own fix
 "clips": [ {
    "src": "raw/a.mp4" or a photo,   "in": 2.10, "out": 4.00      seconds in the source   (or "in" + "dur": seconds on screen)
    "speed": 1.0   or  "ramp": [[0,1],[0.4,3.0],[0.8,1]]           ramp: [seconds on screen, speed]; needs "dur"
    "focus": "auto" | [0.6,0.4] | [[0,.3,.5],[1.5,.7,.5]]          what stays in frame when cropping; the last form follows a subject
    "zoom": [1.0,1.1]  or [[0,1],[0.3,1.2]]                       slow push, or keys [seconds, amount]
    "punch": [[0.5,1.12]]    quick zoom that settles, at a time       "shake": [[0.5,24]]   pixels of camera shake at a time
    "rotate": 0, "flip": false, "reverse": false, "stabilise": false, "fit": "cover" | "blur" (whole picture on a blurred copy of itself)
    "fix": "auto" | {"exposure":.3,"contrast":.1,"highlights":-.2,"shadows":.2,"temperature":.1,"tint":0,"saturation":0,"vibrance":.1}
    "match": {"q":...}        a shot's "colour" block from study.py; moves this clip towards that look      "match_strength": .85
    "behind": "page.html" | [{"text":"5 am","x":.06,"y":.4,"size":300,"color":"#E4572E","font":"Shrikhand","at":.8,"in":"wipe"|"rise"|"pop"}]     words painted BEHIND the moving subject; time runs from the start of this clip
    "backdrop": {"color":"#fff"} | {"image":"wall.jpg"} | {"blur":20} | {"dim":.4} | {"tint":"#1F4D3A"} | {"areas":[{"from":0,"to":.62,"tint":"#FFF6E5"},{"from":.62,"to":1,"tint":"#1F4D3A"}]}
                 changes everything but the subject. tint keeps the real light and shadows; areas split the picture by height (0 top, 1 bottom)
    "subject_box": [x0,y0,x1,y1], "keep": "all"|"largest"         help it find the right subject in a crowded picture
    "place": [.55,.62], "subject_size": .45, "shadow": "soft"     with a plain colour or image backdrop: lift the subject out and set it here, this share of the frame high
    "extend": .7, "extend_y": .5                                  a wide clip in a tall frame without cropping hard: the picture fills .7 of the height, centred at .5, and its plain top and bottom edges carry on
    "sharpen": .3, "denoise": 0,  "sound": 1.0 (this clip's own sound, 0 = off), "sound_lead": 0, "sound_tail": 0   seconds it starts early / runs on
    "to": {"type":"whip-left","dur":.3}                           transition INTO THE NEXT clip; leave out for a straight cut
 } ],
 "overlay": "overlay.html",       a page with window.film (as in video-starter.html) and a transparent background, drawn on top
 "captions": {"words":"audio/voice.words.json","at":0,"style":"pop"|"clean"|"karaoke"|"block","y":"auto" (keeps off the subject) or .68,"size":76,"max":4,"color":"#fff","hot":"#ffd400","box":null,"font":"Inter","upper":false},
 "brand": "brand-pack.md", "fonts": "fonts/fonts.css", "safe": "reel",
 "voice": [{"file":"audio/voice.wav","at":0,"gain":0}],
 "music": {"file":"audio/music.wav","gain":0,"under_voice":-15,"from":0},
 "sfx":   [{"name":"whoosh","at":1.9,"gain":0}],                    or "file"; a whoosh peaks on "at", a riser ends on it, the rest start on it
 "auto_sfx": true             a quiet matching sound on every moving transition
 "loudness": -14
}
Transitions: """
TRANS = ["dissolve", "dip-black", "dip-white", "flash", "whip-left", "whip-right", "whip-up", "whip-down", "push-left", "push-right", "push-up", "push-down", "slide-left", "slide-right", "slide-up", "slide-down", "zoom-in", "zoom-out", "spin", "blur", "wipe", "circle", "ink", "blinds", "glitch", "light-leak"]
HELP += ", ".join(TRANS)
AUTO = {"whip": ("whoosh-fast", -13), "push": ("whoosh", -16), "slide": ("swish", -15), "zoom": ("whoosh", -14), "spin": ("whoosh", -14), "glitch": ("glitch", -17), "flash": ("shutter", -16), "circle": ("whoosh", -18), "ink": ("whoosh-deep", -17), "wipe": ("swish", -17), "light": ("whoosh-deep", -19), "blinds": ("swish", -18)}
STILL = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic"}
trap = getattr(np, "trapezoid", None) or np.trapz
clamp = lambda x, a=0., b=1.: min(b, max(a, x))
eo = lambda k: 1 - (1 - k) ** 3
eio = lambda k: 4 * k ** 3 if k < .5 else 1 - (-2 * k + 2) ** 3 / 2


def esc(path): return str(path).replace("\\", "/").replace(":", "\\:")      # Windows drive letters inside a filter


def keys(t, ks, ease=eio):
    if t <= ks[0][0]: return ks[0][1:]
    for a, b in zip(ks, ks[1:]):
        if t <= b[0]: k = ease((t - a[0]) / max(1e-6, b[0] - a[0])); return [x + (y - x) * k for x, y in zip(a[1:], b[1:])]
    return ks[-1][1:]


# ---------- transitions: A is leaving, B is arriving, k runs 0..1 ----------
def smear(f, px, ang=0):
    px = int(abs(px)) | 1
    if px < 3: return f
    if ang == 0: return cv2.blur(f, (px, 1))
    if ang == 90: return cv2.blur(f, (1, px))
    return cv2.blur(f, (px, px))


def shift(A, B, dx, dy, p):
    """Two pictures side by side on one strip, moved by p of a frame."""
    h, w = A.shape[:2]; o = np.empty_like(A)
    if dx: s = int(round(p * w)); X = (A, B) if dx < 0 else (B, A); s = s if dx < 0 else w - s; s = max(0, min(w, s)); o[:, :w - s] = X[0][:, s:]; o[:, w - s:] = X[1][:, :s]
    else: s = int(round(p * h)); X = (A, B) if dy < 0 else (B, A); s = s if dy < 0 else h - s; s = max(0, min(h, s)); o[:h - s] = X[0][s:]; o[h - s:] = X[1][:s]
    return o


def scaled(f, z, rot=0):
    h, w = f.shape[:2]; return cv2.warpAffine(f, cv2.getRotationMatrix2D((w / 2, h / 2), rot, z), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def radial(f, amt, n=7):
    if amt < .004: return f
    s = np.zeros(f.shape, "f4"); q = cv2.resize(f, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA); s = np.zeros(q.shape, "f4")
    for i in range(n): s += scaled(q, 1 + amt * i / n)
    return cv2.resize((s / n).astype("u1"), (f.shape[1], f.shape[0]))


def mixf(A, B, k): return cv2.addWeighted(A, 1 - k, B, k, 0)


_noise = {}
def field(h, w):
    if (h, w) not in _noise:
        r = np.random.default_rng(4); n = sum(cv2.resize(r.random((max(2, h // s), max(2, w // s))).astype("f4"), (w, h), interpolation=cv2.INTER_CUBIC) * g for s, g in ((420, 1), (170, .45), (60, .16))); n = (n - n.min()) / (n.max() - n.min()); q = np.sort(n.ravel()[::97]); _noise[h, w] = np.interp(n, q, np.linspace(0, 1, len(q))).astype("f4")
    return _noise[h, w]


def matte(A, B, m): m = m[..., None]; return (A * (1 - m) + B * m).astype("u1")


def transition(kind, A, B, k, col=(0, 0, 0)):
    h, w = A.shape[:2]; base, _, d = kind.partition("-")
    if kind == "dissolve": return mixf(A, B, eio(k) * .5 + k * .5)
    if kind in ("dip-black", "dip-white"): c = np.full_like(A, 0 if d == "black" else 255); return mixf(A, c, clamp(k * 2.2)) if k < .5 else mixf(c, B, clamp((k - .5) * 2.2))
    if kind == "flash": f = A if k < .35 else B; v = math.exp(-((k - .35) / .16) ** 2) if k < .35 else math.exp(-((k - .35) / .3) ** 2); return cv2.addWeighted(f, 1, np.full_like(f, 255), v * .92, 0)
    if base in ("whip", "push", "slide"):
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[d]; p = eio(k)
        if base == "slide": o = A.copy(); e = eo(k); s = int(round((1 - e) * (w if dx else h))); sh = cv2.addWeighted(A, 1 - .35 * e, A, 0, 0); o = sh; (o.__setitem__((slice(None), slice(s, w)), B[:, :w - s]) if d == "left" else o.__setitem__((slice(None), slice(0, w - s)), B[:, s:]) if d == "right" else o.__setitem__((slice(s, h),), B[:h - s]) if d == "up" else o.__setitem__((slice(0, h - s),), B[s:])); return o
        if base == "whip": p = k ** 3 * 4 if k < .5 else 1 - (1 - k) ** 3 * 4
        v = 12 * min(k, 1 - k) ** 2 if base == "whip" else 0; o = shift(A, B, dx, dy, p); return smear(o, v * (w if dx else h) * .16, 0 if dx else 90) if v else o
    if kind == "zoom-in": p = k * k * 2 if k < .5 else 1 - (1 - k) ** 2 * 2; f = scaled(A, 1 + 1.6 * p) if k < .5 else scaled(B, 1 + .55 * (1 - eo((k - .5) * 2))); return radial(f, .5 * math.sin(math.pi * k) ** 1.5)
    if kind == "zoom-out": f = scaled(A, 1 + .35 * eo(k * 2)) if k < .5 else scaled(B, 1 + 1.3 * (1 - eo((k - .5) * 2))); return radial(f, .42 * math.sin(math.pi * k) ** 1.5)
    if kind == "spin": f = scaled(A, 1 + .8 * k * 2, -70 * (k * 2) ** 2) if k < .5 else scaled(B, 1 + .8 * (1 - eo((k - .5) * 2)), 70 * (1 - eo((k - .5) * 2))); return radial(f, .22 * math.sin(math.pi * k))
    if kind == "blur": r = math.sin(math.pi * k) * w * .045; f = mixf(A, B, clamp((k - .3) / .4)); return cv2.GaussianBlur(f, (0, 0), r) if r > .6 else f
    if kind == "wipe": x = np.linspace(0, 1, w)[None, :] * .82 + np.linspace(0, 1, h)[:, None] * .18; return matte(A, B, np.clip((eio(k) * 1.06 - x) / .015, 0, 1).astype("f4"))
    if kind == "circle": y, x = np.mgrid[0:h, 0:w]; r = np.hypot(x - w / 2, y - h / 2); return matte(A, B, np.clip((eio(k) * np.hypot(w, h) * .52 - r) / 3, 0, 1).astype("f4"))
    if kind == "ink": return matte(A, B, np.clip((k * 1.14 - .02 - field(h, w)) / .035, 0, 1))
    if kind == "blinds": n = 9; x = (np.arange(w) % (w / n)) / (w / n); dl = (np.arange(w) // (w / n)) / n * .4; return matte(A, B, np.repeat(np.clip((eio(np.clip(k, 0, 1)) * 1.45 - dl - x * .98) / .03, 0, 1)[None].astype("f4"), h, 0))
    if kind == "glitch":
        r = np.random.default_rng(int(k * 14) + 3); f = (A if r.random() > k else B).copy(); g = math.sin(math.pi * k)
        for _ in range(int(3 + 11 * g)): y = r.integers(0, h - 8); q = int(r.integers(6, max(8, h // 14))); s = int(r.normal(0, w * .09 * g)); f[y:y + q] = np.roll((B if r.random() < k else A)[y:y + q], s, 1)
        s = int(w * .016 * g) + 1; o = f.copy(); o[:, :, 2] = np.roll(f[:, :, 2], s, 1); o[:, :, 0] = np.roll(f[:, :, 0], -s, 1); return o
    if kind == "light-leak":
        f = mixf(A, B, eio(clamp((k - .25) / .5))); y, x = np.mgrid[0:h:8, 0:w:8]; c = (k * 1.7 - .35) * w; L = np.exp(-((x + y * .35 - c - h * .17) / (w * .36)) ** 2) * math.sin(math.pi * k); L = cv2.resize(L.astype("f4"), (w, h))[..., None]; g = f.astype("f4") / 255; return ((1 - (1 - g) * (1 - np.clip(L * np.array([.28, .62, 1.05], "f4"), 0, 1))) * 255).astype("u1")
    M.fail(f"no transition called '{kind}'. Try: {', '.join(TRANS)}")


# ---------- one clip ----------
class Clip:
    def __init__(s, c, i, ed, base, tmp):
        s.c, s.i, s.tmp, s.base = c, i, tmp, base; s.layer = s.keep_ = s.box = s.flat = None; s.W, s.H = ed["size"]; s.fps = ed["fps"]; s.path = str((base / c["src"]).resolve()) if not os.path.isabs(c["src"]) else c["src"]
        if not os.path.exists(s.path): M.fail(f"clip {i + 1}: {c['src']} doesn't exist")
        s.still = Path(s.path).suffix.lower() in STILL; s.p = M.probe(s.path) if not s.still else None; a = float(c.get("in", 0)); s.a = a
        if "ramp" in c and "dur" not in c: M.fail(f"clip {i + 1}: a ramp needs \"dur\"")
        sp = float(c.get("speed", 1)); s.dur = float(c["dur"]) if "dur" in c else (float(c["out"]) - a) / sp if "out" in c else 3.0 if s.still else (s.p["duration"] - a) / sp
        s.dur = max(1, round(s.dur * s.fps)) / s.fps; s.sp = sp
        if not s.still:
            end = s.src_t(s.dur)
            if end > s.p["v_duration"] + .06: M.fail(f"clip {i + 1}: needs {c['src']} up to {end:.2f}s, but it ends at {s.p['v_duration']:.2f}s")

    def src_t(s, u):
        r = s.c.get("ramp")
        if not r: return s.a + u * s.sp
        if u <= 0: return s.a + u * r[0][1]
        n = max(2, int(u * 240)); q = np.linspace(0, u, n); return s.a + float(trap([keys(x, r)[0] for x in q], q))

    def lut(s, sample):
        """This clip's colour: fix, then match, then the film's look."""
        c, st = s.c, []; f = c.get("fix"); st.append(G.auto(sample) if f == "auto" else f)
        if c.get("match"): x = G.table([z for z in st if z]) ; q = np.clip((sample.reshape(-1, 3) * 32).round().astype(int), 0, 32); st.append(G.matcher(G.stats(x[q[:, 2], q[:, 1], q[:, 0]]), c["match"], c.get("match_strength", .85)))
        lk = s.look; st.append(G.read_cube(lk) if isinstance(lk, str) and lk.endswith(".cube") else lk); st = [z for z in st if z]
        return G.write_cube(G.table(st), f"{s.tmp}/{s.i}-{os.getpid()}.cube") if st else None

    def prepare(s, look, pre, post):
        s.look, c = look, s.c; z = c.get("zoom", 1.0); s.zk = [[0, z]] if not isinstance(z, list) else ([[0, z[0]], [s.dur, z[1]]] if not isinstance(z[0], list) else z); s.lin = isinstance(z, list) and not isinstance(z[0], list)
        zmax = max(k[1] for k in s.zk) * max([1] + [p[1] for p in c.get("punch", [])])
        n0, n1 = -int(math.ceil(pre * s.fps)), int(round(s.dur * s.fps)) + int(math.ceil(post * s.fps)); s.n0 = n0; s.ts = [s.src_t(n / s.fps) for n in range(n0, n1 + 1)]
        s.want = bool(c.get("behind") or c.get("backdrop")); s.mat = s.bd = None
        if s.still:
            from PIL import Image, ImageOps
            im = ImageOps.exif_transpose(Image.open(s.path)).convert("RGB"); a = np.asarray(im)[:, :, ::-1]; k = min(1, max(s.W * zmax * 1.3 / a.shape[1], s.H * zmax * 1.3 / a.shape[0])); a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else a.copy()
            small = cv2.resize(a, (480, max(2, round(480 * a.shape[0] / a.shape[1]))), interpolation=cv2.INTER_AREA); lt = s.lut(small[:, :, ::-1] / 255.)
            if lt: f = G.read_cube(lt); a = (f(a[:, :, ::-1] / 255.)[:, :, ::-1] * 255 + .5).astype("u1")
            s.img = a; s.sw, s.sh = a.shape[1], a.shape[0]; s.track([small], [0])
            if s.want: import edit_image as I, _matte as X; m = I.subject_mask(a, c.get("subject_box"), c.get("keep", "all")); s.mat = m; s.bd = X.Backdrop(c["backdrop"], [a], [m], s.base, (s.W, s.H)) if c.get("backdrop") else None
            return s
        lo, hi = max(0, min(s.ts)), min(s.p["v_duration"], max(s.ts)); s.sf = min(60, s.p["fps"] or 30); plan = Path(f"{s.tmp}/plan{s.i}.json")
        if plan.exists(): q = json.loads(plan.read_text(encoding="utf-8")); s.path_xy, s.why, lt = q["xy"], q["why"], q["lut"]
        else:
            samp = s.small(lo, hi)
            if not len(samp): M.fail(f"clip {s.i + 1}: couldn't read any picture from {c['src']}")
            lt = s.lut(samp[::max(1, len(samp) // 6), ::3, ::3, ::-1].reshape(-1, 3) / 255.); f = c.get("focus", "auto")
            if f != "auto": s.path_xy = [[0, *f]] if not isinstance(f[0], list) else f; s.why = "given"
            else:
                view = min(1, (s.W / s.H) / (s.p["w"] / s.p["h"]) / zmax); xy, s.why = E.follow(samp, 12, view); src = np.array([lo + k[0] for k in xy]); scr = np.interp(src, *zip(*sorted(zip(s.ts, [n / s.fps for n in range(n0, n1 + 1)])))); s.path_xy = [[float(t), k[1], k[2]] for t, k in zip(scr, xy)]
                if c.get("reverse"): s.path_xy = [[s.dur - k[0], *k[1:]] for k in s.path_xy[::-1]]
            plan.write_text(json.dumps({"xy": s.path_xy, "why": s.why, "lut": lt}), encoding="utf-8")
        sw, sh = s.p["w"], s.p["h"]; k = max(s.W * zmax / sw, s.H * zmax / sh); k = min(1, k); vf = []
        if s.p["hdr"]: vf.append(M.HDR_FIX)
        vf.append(f"fps={s.sf}")
        if c.get("stabilise") and not M.has_filter("vidstabdetect"): print(f"  WARN  clip {s.i + 1}: this ffmpeg can't stabilise; used as filmed")
        elif c.get("stabilise"):
            trf = f"{s.tmp}/{s.i}.trf"
            if not os.path.exists(trf): M.ff("-ss", f"{lo:.3f}", "-t", f"{hi - lo + .2:.3f}", "-i", s.path, "-vf", ",".join(vf + [f"vidstabdetect=shakiness=6:accuracy=12:result='{esc(trf)}'"]), "-f", "null", "-")
            vf.append(f"vidstabtransform=input='{esc(trf)}':smoothing={int(s.sf * .6)}:optzoom=1:interpol=bicubic")
        if c.get("denoise"): vf.append(f"hqdn3d={4 * c['denoise']:.2f}")
        s.sw, s.sh = (int(round(sw * k / 2)) * 2, int(round(sh * k / 2)) * 2); mat = "bt709" if sh >= 720 else "bt601"; vf.append(f"scale={s.sw}:{s.sh}:flags=lanczos:in_color_matrix={'auto' if s.p.get('tagged') else mat}:out_range=pc")
        vf.append("format=gbrp")
        s.vf_lut = lt
        if s.want:
            import _matte as X
            s.mat = X.Matte(s.path, s.p, lo, hi, c.get("subject_box"), c.get("keep", "all"), lt)
            if c.get("backdrop"):
                sm = s.small(lo, hi, 480)[::max(1, int((hi - lo) * 12 / 8))]; f = G.read_cube(lt) if lt else None; sm = [(f(x[..., ::-1] / 255.)[..., ::-1] * 255).astype("u1") if f else x for x in sm]; s.bd = X.Backdrop(c["backdrop"], sm, [cv2.resize(s.mat.A[int(np.argmin([abs(t - (lo + i * max(1, int((hi - lo) * 12 / 8)) / 12)) for t in s.mat.T]))], (x.shape[1], x.shape[0])) / 255. for i, x in enumerate(sm)], s.base, (s.W, s.H))
        if lt: vf.append(f"lut3d=file='{esc(lt)}':interp=tetrahedral")
        s.cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{lo:.4f}", "-i", s.path, "-t", f"{hi - lo + .25:.4f}", "-an", "-vf", ",".join(vf), "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]; s.lo = lo; s.proc = None; s.pos = -1; s.last = s.prev = None; s.slow = s.sf * min([s.sp] + [r[1] for r in c.get("ramp", [])]) < s.fps * .92; s.bank = None
        return s

    def small(s, lo, hi, w=256):
        """The stretch of footage this clip uses, small, for finding the subject and measuring the light."""
        h = max(2, round(w * s.p["h"] / s.p["w"] / 2) * 2); r = M.ff("-ss", f"{lo:.3f}", "-t", f"{max(.12, hi - lo):.3f}", "-i", s.path, "-an", "-vf", (M.HDR_FIX + "," if s.p["hdr"] else "") + f"fps=12,scale={w}:{h}:flags=area", "-pix_fmt", "bgr24", "-f", "rawvideo", "-", ok=True); n = len(r.stdout) // (w * h * 3); return np.frombuffer(r.stdout[:n * w * h * 3], "u1").reshape(n, h, w, 3)

    def track(s, samp, at):
        f = s.c.get("focus", "auto")
        if f != "auto": s.path_xy = [[0, *f]] if not isinstance(f[0], list) else f; s.why = "given"; return
        x, y, s.why = E.subject(samp[0]); s.path_xy = [[0, x, y]]

    def raw(s, n):
        """The source picture for output frame n (may be before or after the clip's own edges)."""
        if s.still: return s.img
        t = min(max(s.ts[min(max(n - s.n0, 0), len(s.ts) - 1)] - s.lo, 0), 1e9)
        if s.c.get("reverse"):
            if s.bank is None:
                s.open(); s.bank = []
                while (f := s.read()) is not None: s.bank.append(cv2.imencode(".jpg", f, [1, 97])[1])      # packed, so a long reverse doesn't fill the memory
            if not s.bank: return None
            return cv2.imdecode(s.bank[int(clamp(round((max(s.ts) - s.lo - t) * s.sf), 0, len(s.bank) - 1))], 1)
        q = t * s.sf; i = int(q + (1e-3 if s.slow else .5)); f = q - i if s.slow else 0
        if s.proc is None: s.open()
        while s.pos < i + (1 if f > .04 else 0):
            x = s.read()
            if x is None: break
            s.prev, s.last = s.last, x; s.pos += 1
        if s.slow and f > .04 and s.prev is not None and s.pos == i + 1: return s.between(s.prev, s.last, f)
        return s.last if s.pos <= i or s.prev is None else s.prev

    def between(s, a, b, f):
        """A new in-between frame, for smooth slow motion."""
        if f > .96: return b
        k = 384 / a.shape[1]; g = [cv2.cvtColor(cv2.resize(x, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY) for x in (a, b)]
        if not hasattr(s, "dis"): s.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST); s.fk = None
        if s.fk != s.pos: s.fl = [cv2.resize(s.dis.calc(*p, None), (a.shape[1], a.shape[0])) / k for p in ((g[0], g[1]), (g[1], g[0]))]; s.fk = s.pos
        h, w = a.shape[:2]; y, x = np.mgrid[0:h, 0:w].astype("f4"); A = cv2.remap(a, x - s.fl[0][..., 0] * f, y - s.fl[0][..., 1] * f, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); B = cv2.remap(b, x - s.fl[1][..., 0] * (1 - f), y - s.fl[1][..., 1] * (1 - f), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return cv2.addWeighted(A, 1 - f, B, f, 0)

    def open(s): s.proc = subprocess.Popen(s.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=1 << 24)

    def read(s):
        b = s.proc.stdout.read(s.sw * s.sh * 3); return np.frombuffer(b, "u1").reshape(s.sh, s.sw, 3) if len(b) == s.sw * s.sh * 3 else None

    def frame(s, n):
        c, u = s.c, n / s.fps; f = s.raw(n)
        if f is None: return np.zeros((s.H, s.W, 3), "u1")
        z = keys(u, s.zk, (lambda k: k) if s.lin else eio)[0]
        for t, a in c.get("punch", []):
            if u >= t: z *= 1 + (a - 1) * (min(1, (u - t) / .07)) * math.exp(-max(0, u - t - .07) * 5.5)
        rot = c.get("rotate", 0); ox = oy = 0
        for t, a in c.get("shake", []):
            if 0 <= u - t < .6: d = a * math.exp(-(u - t) * 8); ox += d * math.sin((u - t) * 71); oy += d * math.cos((u - t) * 83); rot += d * .02 * math.sin((u - t) * 60)
        al = bg = None
        if s.want:
            if s.still and s.keep_: al, bg, f = s.keep_
            else: al = s.mat if s.still else s.mat.at(round(s.ts[min(max(n - s.n0, 0), len(s.ts) - 1)], 4) if not c.get("reverse") else round(max(s.ts) - (s.ts[min(max(n - s.n0, 0), len(s.ts) - 1)] - min(s.ts)), 4), f)
            if not s.keep_: import edit_image as I; bg = s.bd.paint(f, al) if s.bd else f; f = I.clean_edge(f, al); s.keep_ = (al, bg, f) if s.still else None      # and take the old background's colour out of the edges
        h, w = f.shape[:2]
        if c.get("flip"): f = f[:, ::-1].copy(); al = None if al is None else al[:, ::-1].copy(); bg = None if bg is None else bg[:, ::-1].copy()
        if c.get("fit") == "blur" and al is None:
            k = max(s.W / w, s.H / h); q = cv2.GaussianBlur(cv2.resize(f, (s.W // 6, s.H // 6)) if abs(w / h - s.W / s.H) < .02 else cv2.resize(f[:, max(0, int(w / 2 - s.W / k / 2)):int(w / 2 + s.W / k / 2)][max(0, int(h / 2 - s.H / k / 2)):int(h / 2 + s.H / k / 2)], (s.W // 6, s.H // 6), interpolation=cv2.INTER_AREA), (0, 0), 9); o = (cv2.resize(q, (s.W, s.H)) * .62).astype("u1"); k = min(s.W / w, s.H / h) * z; T = np.float32([[k, 0, s.W / 2 - w * k / 2 + ox], [0, k, s.H / 2 - h * k / 2 + oy]]); return cv2.warpAffine(f, T, (s.W, s.H), dst=o, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT)
        x, y = keys(u, s.path_xy, lambda q: q); x = 1 - x if c.get("flip") else x; put = c.get("place"); ext = None if put else c.get("extend"); spare = 1 + abs(math.radians(rot)) * 1.2 + (abs(ox) + abs(oy)) / s.W
        if put:                                                             # the subject alone, set down where the layout wants it
            if s.box is None:
                m = al if s.still else s.mat.A[len(s.mat.A) // 2] / 255.; ys, xs = np.where(m > .5); s.box = (.3, .3, .7, .7) if not len(ys) else (xs.min() / m.shape[1], ys.min() / m.shape[0], (xs.max() + 1) / m.shape[1], (ys.max() + 1) / m.shape[0])
            x0, y0, x1, y1 = s.box; x0, x1 = (1 - x1, 1 - x0) if c.get("flip") and not s.still else (x0, x1); k = min(c.get("subject_size", .5) * s.H / ((y1 - y0) * h), .94 * s.W / ((x1 - x0) * w)) * z; cx = (x0 + x1) / 2 * w - (put[0] - .5) * s.W / k; cy = (y0 + y1) / 2 * h - (put[1] - .5) * s.H / k
        elif ext:                                                           # the picture is shorter than the frame; its edges carry on above and below
            k = max(ext * s.H / h, s.W / w) * z * spare; cx = clamp(x * w, s.W / k / 2, w - s.W / k / 2); ey = c.get("extend_y", .5); cy = h / 2 + (.5 - ey) * s.H / k
        else: k = max(s.W / w, s.H / h) * z * spare; cx = clamp(x * w, s.W / k / 2, w - s.W / k / 2); cy = clamp(y * h, s.H / k / 2, h - s.H / k / 2)
        a = math.radians(rot); ca, sa = math.cos(a) * k, math.sin(a) * k; T = np.float32([[ca, sa, s.W / 2 - ca * cx - sa * cy + ox], [-sa, ca, s.H / 2 + sa * cx - ca * cy + oy]]); fl = cv2.INTER_CUBIC if k > 1.02 else cv2.INTER_LINEAR; warp = lambda q, bm=cv2.BORDER_REPLICATE if ext else cv2.BORDER_REFLECT_101: cv2.warpAffine(q, T, (s.W, s.H), flags=fl, borderMode=bm)
        o = warp(f)
        if ext: top, bot = s.H / 2 - cy * k, s.H / 2 + (h - cy) * k; o = carry(o, top, bot)
        if al is not None:
            B = warp(bg) if s.bd is not None else o; B = carry(B, top, bot) if ext and s.bd is not None else B
            if s.bd is not None and s.bd.img is not None: B = s.bd.img
            elif put: B = s.flat if s.flat is not None else np.full_like(o, 0); s.flat = B = X_flat(s.bd.b["color"], s.W, s.H) if s.flat is None else B
            L = s.layer.at(n / s.fps) if s.layer else None
            if L is not None: B = lay(B.copy(), shrink(L, s.layer.size, (s.W, s.H)))
            A = cv2.warpAffine(al.astype("f4"), T, (s.W, s.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)[..., None]; q = np.clip(A, 0, 1)
            if c.get("shadow"): j = 6; e = cv2.resize(q[..., 0], (s.W // j, s.H // j), interpolation=cv2.INTER_AREA); e = sum(g * cv2.GaussianBlur(cv2.warpAffine(e, np.float32([[1, 0, s.W * d / j], [0, 1, s.W * d * 1.5 / j]]), (e.shape[1], e.shape[0])), (0, 0), s.W * r / j) for d, r, g in ((.012, .012, .34), (.03, .045, .3))); B = (B * (1 - np.clip(cv2.resize(e, (s.W, s.H)), 0, .75)[..., None])).astype("u1")
            if L is not None: y_, x_, _, inv = shrink(L, s.layer.size, (s.W, s.H)); s.hid = float(((1 - inv) * q[y_, x_]).sum() / max(1., (1 - inv).sum()))
            o = (B * (1 - q) + o * q + .5).astype("u1")
        sh = c.get("sharpen", .25 if k > 1.15 else 0)
        if sh: o = cv2.addWeighted(o, 1 + sh, cv2.GaussianBlur(o, (0, 0), 1.4), -sh, 0)
        return o

    def close(s):
        if getattr(s, "proc", None): s.proc.kill(); s.proc.wait(); s.proc = None
        s.bank = None; s.pos = -1; s.last = s.prev = None


def X_flat(color, W, H):
    import _matte as X
    return np.full((H, W, 3), X.hexc(color), "u1")


def carry(o, top, bot):
    """Smooths the stretched edges above and below a picture into a plain, even surface."""
    H, W = o.shape[:2]; t, b = int(max(0, math.ceil(top))), int(min(H, math.floor(bot)))
    for y0, y1, r in ((0, t, slice(t, min(H, t + 6))), (b, H, slice(max(0, b - 6), b))):
        if y1 - y0 > 1: row = cv2.GaussianBlur(np.repeat(o[r].mean(0, keepdims=True).astype("f4"), 3, 0), (0, 0), W * .05)[1]; g = np.random.default_rng(5).normal(0, 1.1, (y1 - y0, W, 1)); o[y0:y1] = np.clip(row[None] + g, 0, 255)
    for y in (t, b):                                      # no visible seam
        if 12 < y < H - 12: k = np.linspace(0, 1, 24, dtype="f4")[:, None, None]; q = o[y - 12:y + 12].astype("f4"); o[y - 12:y + 12] = q * .4 + .6 * (q[:1] * (1 - k) + q[-1:] * k)
    return o


def shrink(im, full, size):
    """Artwork drawn at full size, for a frame that may be a half-size draft."""
    if tuple(full) == tuple(size): return im
    y, x, c, inv = im; C, V = np.zeros((full[1], full[0], 3), "f4"), np.ones((full[1], full[0], 1), "f4"); C[y, x] = c; V[y, x] = 1 if inv is None else inv; V[y, x] = 0 if inv is None else inv; return slice(0, size[1]), slice(0, size[0]), cv2.resize(C, tuple(size), interpolation=cv2.INTER_AREA), cv2.resize(V, tuple(size), interpolation=cv2.INTER_AREA)[..., None]


# ---------- words and graphics on top ----------
CAPTION_PAGE = r"""<!doctype html><meta charset=utf-8>%(fonts)s<style>*{margin:0;padding:0;box-sizing:border-box}html,body{width:%(W)dpx;height:%(H)dpx;background:transparent!important;overflow:hidden}
#c{position:absolute;left:%(L)dpx;right:%(R)dpx;top:%(Y)dpx;transform:translateY(-50%%);text-align:center;font-family:%(font)s;font-weight:800;font-size:%(size)dpx;line-height:1.12;letter-spacing:-.01em;color:%(color)s;%(shadow)s}
#c span{display:inline-block;margin:0 .13em;%(tt)s}#c.b>div{display:inline;background:%(box)s;padding:.12em .3em;border-radius:.18em;-webkit-box-decoration-break:clone;box-decoration-break:clone;line-height:1.5}</style><div id=c class="%(cls)s"></div><script>
const G=%(groups)s,ST='%(style)s',HOT='%(hot)s',c=document.getElementById('c');const eo=k=>1-Math.pow(1-Math.min(1,Math.max(0,k)),3);let cur=-1;
window.film={width:%(W)d,height:%(H)d,fps:30,duration:9999,safe:'%(safe)s',
key(t){const i=G.findIndex(g=>t>=g.a&&t<g.b);if(i<0)return'';const g=G[i],w=g.w.findIndex((x,j)=>t>=x.a&&(j==g.w.length-1||t<g.w[j+1].a)),e=Math.min(6,Math.floor((t-g.a)*30)),f=w<0?0:Math.min(5,Math.floor((t-g.w[w].a)*30));return i+'/'+w+'/'+e+'/'+(ST=='clean'||ST=='block'?0:f)},
seek(t){const i=G.findIndex(g=>t>=g.a&&t<g.b);if(i<0){c.style.visibility='hidden';return}const g=G[i];if(i!=cur){c.innerHTML='<div>'+g.w.map(x=>'<span></span>').join(' ')+'</div>';[...c.querySelectorAll('span')].forEach((s,j)=>s.textContent=g.w[j].w);cur=i}c.style.visibility='visible';
const e=eo((t-g.a)/.16);c.style.transform=`translateY(-50%%) scale(${ST=='pop'?.86+.14*e:1}) translateY(${ST=='clean'||ST=='block'?(1-e)*14:0}px)`;c.style.opacity=ST=='pop'?1:e;
[...c.querySelectorAll('span')].forEach((s,j)=>{const x=g.w[j],n=j+1<g.w.length?g.w[j+1].a:g.b,on=t>=x.a&&t<n,k=eo((t-x.a)/.12);if(ST=='pop'){s.style.color=on?HOT:'';s.style.transform=on?`scale(${1+.1*Math.sin(Math.PI*Math.min(1,(t-x.a)/.2))+.04})`:''}else if(ST=='karaoke'){s.style.opacity=t>=x.a-.03?1:.42;s.style.color=on?HOT:''}})}};film.seek(0)</script>"""


def groups(words, at, most, hold=.35):
    """Break speech into short lines where a person would breathe, evenly, so no word is left alone."""
    ph, cur = [], []
    for i, w in enumerate(words):
        cur.append({"w": w["w"], "a": w["a"] + at, "b": w["b"] + at}); nx = words[i + 1] if i + 1 < len(words) else None
        if not nx or w["w"][-1:] in ".?!" or w["w"][-1:] in ",;:" and len(cur) > 1 or nx["a"] - w["b"] > .32 or nx.get("line") != w.get("line"): ph.append(cur); cur = []
    g = []
    for p in ph:
        n = max(math.ceil(len(p) / most), math.ceil(sum(len(x["w"]) + 1 for x in p) / 18)); n = min(n, len(p)); c = [round(len(p) * k / n) for k in range(n + 1)]; g += [p[x:y] for x, y in zip(c, c[1:]) if y > x]
    out = [{"a": x[0]["a"] - .03, "b": x[-1]["b"] + hold, "w": x} for x in g]
    for a, b in zip(out, out[1:]): a["b"] = min(a["b"], b["a"])
    return [{**q, "a": max(0, q["a"])} for q in out if q["b"] > q["a"]]


class Layer:
    """A web page used as transparent artwork over the film."""
    def __init__(s, p, src, W, H, css, html=None, scale=1):
        import _studio as S
        s.S = S; s.size = (W, H); s.br, s.pg = S.open_browser(p, W, H); s.pg.set_viewport_size({"width": W, "height": H})
        if css: s.pg.add_init_script(S.brand_js(css))
        s.pg.goto(Path(src).resolve().as_uri(), wait_until="load"); s.pg.evaluate("async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode().catch(()=>0)));document.documentElement.style.background='transparent';document.body.style.background='transparent'}")
        if not s.pg.evaluate("()=>!!(window.film&&film.seek)"): M.fail(f"{src}: window.film with seek(t) is missing")
        s.cdp = s.pg.context.new_cdp_session(s.pg); s.cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}}); s.k = None; s.im = None; s.keyed = s.pg.evaluate("()=>!!film.key")

    def at(s, t):
        if s.keyed:
            k = s.pg.evaluate("t=>film.key(t)", t)
            if k == s.k: return s.im
            s.k = k
            if k == "": s.im = None; return None
        s.pg.evaluate("t=>{film.seek(t);return new Promise(r=>requestAnimationFrame(()=>r()))}", t); import base64
        a = cv2.imdecode(np.frombuffer(base64.b64decode(s.cdp.send("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True})["data"]), "u1"), cv2.IMREAD_UNCHANGED)
        if a.shape[2] == 3 or not a[..., 3].any(): s.im = None if a.shape[2] == 4 else (slice(0, a.shape[0]), slice(0, a.shape[1]), a, None); return s.im
        ys, xs = np.where(a[..., 3].any(1))[0], np.where(a[..., 3].any(0))[0]; r = (slice(ys[0], ys[-1] + 1), slice(xs[0], xs[-1] + 1)); q = a[r]; al = q[..., 3:].astype("f4") / 255; s.im = (*r, q[..., :3].astype("f4") * al, 1 - al); return s.im


def lay(f, im):
    if im is None: return f
    y, x, c, inv = im
    if inv is None: return c.copy()
    f = f.copy() if not f.flags.writeable else f; f[y, x] = (f[y, x] * inv + c + .5).astype("u1"); return f


# ---------- the film ----------
CLIP_KEYS = {"src", "in", "out", "dur", "speed", "ramp", "focus", "zoom", "punch", "shake", "rotate", "flip", "reverse", "stabilise", "fit", "fix", "match", "match_strength", "sharpen", "denoise", "sound", "speech", "clean", "sound_lead", "sound_tail", "to", "slot", "note", "behind", "backdrop", "subject_box", "keep", "extend", "extend_y", "place", "subject_size", "shadow"}
FILM_KEYS = {"size", "fps", "look", "clips", "overlay", "captions", "brand", "fonts", "safe", "voice", "music", "sfx", "auto_sfx", "loudness", "note"}


class Film:
    def check(s, ed):
        """Say what's wrong in words before any work starts."""
        if not isinstance(ed, dict) or not ed.get("clips"): M.fail("the edit has no clips")
        odd = [k for k in ed if k not in FILM_KEYS] + [f"clip {i + 1}: {k}" for i, c in enumerate(ed["clips"]) for k in c if k not in CLIP_KEYS]
        if odd: M.fail(f"not understood: {', '.join(odd[:6])}. See --help-edit for the names")
        for i, c in enumerate(ed["clips"]):
            if "src" not in c: M.fail(f"clip {i + 1} has no src")
            if isinstance(c.get("behind"), str) and not (s.base / c["behind"]).exists(): M.fail(f"clip {i + 1}: {c['behind']} doesn't exist")
            if c.get("place") and not set(c.get("backdrop") or {}) & {"color", "image"}: M.fail(f"clip {i + 1}: place needs a backdrop with a colour or an image")
            for l in c["behind"] if isinstance(c.get("behind"), list) else []:
                if not {"text", "x", "y", "size"} <= set(l): M.fail(f"clip {i + 1}: words behind need text, x, y and size")
        for k, v in [("voice", v) for v in ed.get("voice", [])] + ([("music", ed["music"])] if ed.get("music") else []) + [("sfx", v) for v in ed.get("sfx", []) if "file" in v]:
            if not (s.base / v["file"]).exists(): M.fail(f"{k}: {v['file']} doesn't exist")
        for k in ("overlay", "brand", "fonts"):
            if ed.get(k) and not (s.base / ed[k]).exists(): M.fail(f"{k}: {ed[k]} doesn't exist")

    def __init__(s, path, tmp, draft=False):
        import copy
        s.base = Path(path).resolve().parent; ed = M.read_json(path); s.check(ed); ed.setdefault("size", [1080, 1920]); ed.setdefault("fps", 30); s.full = list(ed["size"]); s.ed, s.tmp, s.draft = ed, tmp, draft
        if draft: ed = s.ed = copy.deepcopy(ed); ed["size"] = [int(v / 4) * 2 for v in ed["size"]]
        s.fps = ed["fps"]; s.W, s.H = ed["size"]; s.clips = [Clip(c, i, ed, s.base, tmp) for i, c in enumerate(ed["clips"])]; t = 0; s.at, s.tr = [], []
        for i, c in enumerate(s.clips):
            s.at.append(t); t += c.dur; tr = c.c.get("to")
            if tr and i + 1 < len(s.clips):
                tr = {"type": tr} if isinstance(tr, str) else dict(tr); tr.setdefault("dur", .3 if tr["type"].split("-")[0] in ("whip", "flash", "glitch", "zoom") else .5)
                if tr["type"] not in TRANS: M.fail(f"clip {i + 1}: no transition called '{tr['type']}'. Try: {', '.join(TRANS)}")
                m = min(c.dur, s.clips[i + 1].dur) * .9; tr["dur"] = min(tr["dur"], m); s.tr.append(tr)
            else: s.tr.append(None)
        s.dur = t; s.n = int(round(t * s.fps)); s.cuts = [round(a, 4) for a in s.at[1:]]; lk = ed.get("look"); s.look = str(s.base / lk) if isinstance(lk, str) and lk.endswith(".cube") else lk
        if isinstance(s.look, str) and not s.look.endswith(".cube") and s.look not in G.LOOKS: M.fail(f"no look called '{s.look}'. Try: {', '.join(G.LOOKS)}")

    @property
    def draws(s): return bool(s.ed.get("overlay") or s.ed.get("captions") or any(c.c.get("behind") for c in s.clips))

    def layers(s, p):
        import _studio as S, _matte as X
        s.pages = []; css_ = S.brand_css(S.load_brand(str(s.base / s.ed["brand"]))) if s.ed.get("brand") else ""; W, H = s.full
        for i, c in enumerate(s.clips):
            b = c.c.get("behind")
            if not b: continue
            if isinstance(b, str): f = s.base / b
            else: f = Path(s.tmp) / f"behind{i}-{os.getpid()}.html"; f.write_text(X.WORDS_PAGE % dict(W=W, H=H, lines=json.dumps(b, ensure_ascii=False), fonts=f'<link rel=stylesheet href="{(s.base / s.ed["fonts"]).resolve().as_uri()}">' if s.ed.get("fonts") else ""), encoding="utf-8")
            c.layer = Layer(p, f, W, H, css_); s.pages.append(c.layer); r = c.layer.pg.evaluate("()=>{film.seek(Math.max(3,film.duration>50?3:film.duration-.05));const o=[...document.querySelectorAll('body *')].filter(e=>e.children.length==0&&e.textContent.trim()&&!['SCRIPT','STYLE'].includes(e.tagName)).map(e=>{const g=document.createRange();g.selectNodeContents(e);const b=g.getBoundingClientRect();return[e.textContent.trim().slice(0,24),b.left,b.right,b.top,b.bottom]});film.seek(0);return o}"); c.off = [f'the words behind "{t}" run off the frame ({int(max(-x0, x1 - W))} px); make them about {max(5, int(100 - 100 * W * .94 / max(1, x1 - x0)))}% smaller' for t, x0, x1, y0, y1 in r if x0 < -W * .03 or x1 > W * 1.01]
        ed, L = s.ed, []; css = S.brand_css(S.load_brand(str(s.base / ed["brand"]))) if ed.get("brand") else ""; W, H = s.full
        if ed.get("overlay"): L.append(Layer(p, s.base / ed["overlay"], W, H, css))
        c = ed.get("captions")
        if c:
            words = M.read_json(s.base / c["words"]) if isinstance(c["words"], str) else c["words"]; st = c.get("style", "pop"); box = c.get("box") or ("rgba(0,0,0,.72)" if st == "block" else "transparent"); fam = c.get("font"); fam = f'"{fam}",sans-serif' if fam else "var(--f-display,Inter),Inter,Arial,sans-serif"
            fonts = f'<link rel=stylesheet href="{(s.base / ed["fonts"]).resolve().as_uri()}">' if ed.get("fonts") else ""; k = W / 1080
            pg = CAPTION_PAGE % dict(fonts=fonts, W=W, H=H, L=int(W * .07), R=int(W * .13), Y=int(H * s.caption_y(words, c)), font=fam, size=int(c.get("size", 76) * k), color=c.get("color", "#fff"), hot=c.get("hot", "#ffd400"), box=box, cls="b" if box != "transparent" else "", tt="text-transform:uppercase" if c.get("upper") else "",
                shadow="" if box != "transparent" else f"text-shadow:0 0 {int(14 * k)}px rgba(0,0,0,.55),0 {int(3 * k)}px {int(5 * k)}px rgba(0,0,0,.6);-webkit-text-stroke:{max(1, int(9 * k))}px rgba(0,0,0,.88);paint-order:stroke fill", groups=json.dumps(groups(words, c.get("at", 0), c.get("max", 4)), ensure_ascii=False), style=st, safe=ed.get("safe", "reel"))
            f = Path(s.tmp) / f"captions-{os.getpid()}.html"; f.write_text(pg, encoding="utf-8"); L.append(Layer(p, f, W, H, css))
        return L

    def caption_y(s, words, c):
        """Where the words sit: low if that's clear, higher if the subject is down there."""
        y = c.get("y", "auto")
        if y != "auto": return y
        P = []
        for i, k in enumerate(s.clips):
            k = s.open_clip(i); h, w = k.sh, k.sw; z = max(q[1] for q in k.zk); f = max(s.W / w, s.H / h) * z
            for w_ in words:
                u = (w_["a"] + w_["b"]) / 2 + c.get("at", 0) - s.at[i]
                if 0 <= u < k.dur: _, v = keys(u, k.path_xy, lambda q: q); cy = clamp(v * h, s.H / f / 2, h - s.H / f / 2); P.append((v * h - cy) * f / s.H + .5)
        opts = [.7, .62, .76, .34, .28] if s.H > s.W else [.82, .74, .2]
        if not P: return opts[0]
        gap = lambda o: float(np.mean([min(.2, abs(o - p)) for p in P])); return next((o for o in opts if gap(o) > .17), max(opts, key=gap))

    def open_clip(s, i):
        c = s.clips[i]
        if not hasattr(c, "ts"): c.prepare(s.look, s.tr[i - 1]["dur"] / 2 if i and s.tr[i - 1] else 0, s.tr[i]["dur"] / 2 if s.tr[i] else 0)
        return c

    def picture(s, n):
        t = n / s.fps; i = max(k for k, a in enumerate(s.at) if a <= t + 1e-6)
        for j in (i - 1, i):
            if 0 <= j < len(s.tr) and s.tr[j]:
                d, c = s.tr[j]["dur"], s.at[j + 1]
                if c - d / 2 <= t + 1e-6 < c + d / 2: k = (t - c + d / 2) / d; A = s.open_clip(j).frame(n - round(s.at[j] * s.fps)); B = s.open_clip(j + 1).frame(n - round(s.at[j + 1] * s.fps)); return transition(s.tr[j]["type"], A, B, clamp(k))
        for j in range(i - 1): s.clips[j].close()
        return s.open_clip(i).frame(n - round(s.at[i] * s.fps))


def part(job):
    path, tmp, draft, a, b, out = job
    from playwright.sync_api import sync_playwright
    F = Film(path, tmp, draft); pw = sync_playwright().start() if F.draws else None; L = F.layers(pw) if pw else []
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{F.W}x{F.H}", "-r", str(F.fps), "-i", "-", "-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24" if draft else "17", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", out], stdin=subprocess.PIPE)
    for n in range(a, b):
        f = F.picture(n)
        for l in L:
            im = l.at(n / F.fps)
            if im is not None and draft: g = cv2.resize(f, tuple(F.full)); f = cv2.resize(lay(g, im), (F.W, F.H), interpolation=cv2.INTER_AREA)
            else: f = lay(f, im)
        enc.stdin.write(f.tobytes())
    enc.stdin.close(); r = enc.wait(); [c.close() for c in F.clips]
    if pw: [l.br.close() for l in L + F.pages]; pw.stop()
    if r: M.fail("the encoder stopped")
    return out


# ---------- sound ----------
def mixdown(F, out):
    import make_sound as Z
    ed, SR = F.ed, M.SR; N = int(F.dur * SR); mix = np.zeros((N, 2)); voice = np.zeros((N, 2)); clips = np.zeros((N, 2)); log = []
    def put(b, x, at, g=1.): Z.put(b, x, at, g)
    for c, t in zip(F.clips, F.at):
        g = float(c.c.get("sound", 0 if ed.get("music") or ed.get("voice") else 1))
        if c.still or not c.p["audio"] or g <= 0 or c.c.get("reverse"): continue
        le, ta = float(c.c.get("sound_lead", 0)), float(c.c.get("sound_tail", 0)); r = c.c.get("ramp"); d = c.src_t(c.dur) - c.a; src = c.path
        if c.c.get("clean"):
            import make_voice as V, hashlib
            src = f"{F.tmp}/clean-{hashlib.md5(c.path.encode()).hexdigest()[:10]}.wav"
            if not os.path.exists(src): V.cleaned(c.path, src)
        x = M.load(src, start=c.a - le * c.sp, dur=d + (le + ta) * c.sp)
        if not len(x): continue
        rate = d / c.dur
        if abs(rate - 1) > .01: y = M.ff("-f", "f32le", "-ar", SR, "-ac", 2, "-i", "-", "-af", (f"rubberband=tempo={clamp(rate, .1, 10):.4f}" if M.has_filter("rubberband") else f"atempo={rate:.4f}") if .5 <= rate <= 2 else f"asetrate={SR * rate:.0f},aresample={SR}", "-ac", 2, "-f", "f32le", "-", inp=x.astype("<f4").tobytes()).stdout; x = np.frombuffer(y, "<f4").reshape(-1, 2).copy()
        q = min(len(x) // 2, int(.025 * SR)); w = np.sin(np.linspace(0, np.pi / 2, q))[:, None]; x[:q] *= w; x[-q:] *= w[::-1]; put(voice if c.c.get("speech") else clips, x, t - le, g)
    for v in ed.get("voice", []):
        x = M.load(str(F.base / v["file"])); at = float(v.get("at", 0)); put(voice, x, at, M.db(v.get("gain", 0))); over = at + len(x) / SR - F.dur
        if over > .15: log.append(("WARN", f"{v['file']} runs {over:.1f}s past the end of the film, so its last words are cut off. Make the clips longer or the script shorter"))
    # Where someone is speaking the music steps back, a little early, and returns slowly.
    e = np.sqrt(np.convolve((voice ** 2).mean(1)[::48], np.ones(60) / 60, "same")); talk = (e > .008).astype("f8"); fr = SR // 48; k = int(.35 * fr); talk = np.convolve(talk, np.ones(2 * k + 1), "same") > 0; g = np.zeros(len(talk)); v = 0.
    for i, z in enumerate(np.roll(talk, -int(.05 * fr))): v += ((1. if z else 0.) - v) * (1 - math.exp(-1 / (fr * (.07 if z else .4)))); g[i] = v
    duck = np.interp(np.arange(N) / 48, np.arange(len(g)), g); m = ed.get("music")
    if m:
        x = M.load(str(F.base / m["file"]), start=float(m.get("from", 0)) or None); L = M.loudness(x)["lufs"]; x = x * M.db(-19 - L + m.get("gain", 0)); b = np.zeros((N, 2)); put(b, x, float(m.get("at", 0)))
        if len(x) < N - SR * .5: log.append(("WARN", f"the music is {len(x) / SR:.1f}s but the film is {F.dur:.1f}s"))
        und = float(m.get("under_voice", -15)); mix += b * M.db(duck * (und + 3))[:, None]
        q = int(.02 * SR); mix[:q] *= np.linspace(0, 1, q)[:, None]
    fx = [dict(z) for z in ed.get("sfx", [])]
    if ed.get("auto_sfx"):
        for tr, c in zip(F.tr, F.cuts + [0]):
            if tr and tr["type"].split("-")[0] in AUTO: n, g = AUTO[tr["type"].split("-")[0]]; fx.append({"name": n, "at": c, "gain": g + 12, "auto": True})
    BASE = {"impact": -8, "boom": -8, "hit": -9, "slam": -9, "riser": -15, "riser-short": -15, "reverse": -15, "ding": -16, "bell": -17, "sparkle": -18, "chime": -17, "success": -16, "tick": -17, "click": -15, "tap": -12, "wrong": -17, "coin": -18}
    marks = []
    for j, z in enumerate(fx):
        x = M.load(str(F.base / z["file"])) if z.get("file") else Z.sfx(z["name"], z.get("seed", j + 1)); n = z.get("name", ""); env = np.abs(x).max(1); pk = int(np.convolve(env, np.ones(480) / 480, "same").argmax()) / SR
        lead = pk if n.startswith(("whoosh", "swish")) or n == "page" else len(x) / SR if n.startswith("riser") or n == "reverse" else 0.; lead = float(z.get("lead", lead)); put(clips, x, float(z["at"]) - lead, M.db((0 if n in Z.LEVEL else BASE.get(n, -12)) + z.get("gain", 0)) * 1.0); marks.append((round(float(z["at"]), 3), n or z["file"]))
    mix += voice + clips; q = min(N // 4, int(.03 * SR)); mix[-q:] *= np.linspace(1, 0, q)[:, None]; tgt = float(ed.get("loudness", -14))
    if np.abs(mix).max() < 1e-5: M.save(out, mix); return {"silent": True, "sfx": marks, "log": log}
    x = mix.astype("f4")
    for _ in range(3):   # level, then a true limiter, until the number a platform measures is right
        L = M.loudness(x)
        if L["lufs"] < -60 or abs(L["lufs"] - tgt) < .25 and L["peak"] <= -1.2: break
        x = M.limit(x * M.db(clamp(tgt - L["lufs"], -24, 24)))
    M.save(out, x); return {"silent": False, "sfx": marks, "log": log, "speech": bool(np.abs(voice).max() > .01), **M.loudness(x)}


def sheet(F, out):
    """The middle of every clip, then the frames on both sides of every cut."""
    from playwright.sync_api import sync_playwright
    import _studio as S
    P, find = [], []; pts = [(a + c.dur / 2, f"{i + 1}") for i, (a, c) in enumerate(zip(F.at, F.clips))]
    for i, c in enumerate(F.cuts): d = (F.tr[i] or {}).get("dur", 0); pts += [(c - d / 2 - 1.5 / F.fps, f"{i + 1}|{i + 2} before"), (c + (.5 / F.fps if not d else 0), f"{(F.tr[i] or {}).get('type', 'cut')}"), (c + d / 2 + 1 / F.fps, "after")]
    pts = [(clamp(t, 0, F.dur - 1 / F.fps), l) for t, l in [(0, "first frame")] + pts + [(F.dur, "last frame")]]; pw = sync_playwright().start() if F.draws else None; L = F.layers(pw) if pw else []; got = {}
    for t, l in sorted(set(pts)):
        n = int(t * F.fps + 1e-6); bare = F.picture(n)
        for c in F.clips:
            if getattr(c, "hid", 0) > .42: find.append(("WARN", f"[{t:.2f}s] the subject hides {c.hid:.0%} of the words behind it; move them, or repeat them in front"))
            c.hid = 0; c.close()
        f = bare.copy()
        for y in L:
            im = y.at(n / F.fps)
            if im is not None:
                f = lay(f, im); info = y.pg.evaluate_handle("document.documentElement").evaluate(S.COLLECT); info["W"], info["H"] = F.full; info["broken"] = info.get("broken", []); ok, b = cv2.imencode(".png", cv2.resize(bare, tuple(F.full))); outl = F.ed.get("captions") and y is L[-1]
                find += [z for z in S.lint(info, b.tobytes(), F.ed.get("safe", "reel"), f"{t:.2f}s") if not (outl and "contrast" in z[1])]
        got[(t, l)] = f
    find += [("FAIL", f"[0.00s] clip {c.i + 1}: {m}") for c in F.clips for m in getattr(c, "off", [])]
    if pw: [y.br.close() for y in L + F.pages]; pw.stop()
    tw = 216 if F.H >= F.W else 340; th = round(tw * F.H / F.W); order = [pts[0]] + pts[1:1 + len(F.clips)] + [pts[-1]]; rows = [order[i:i + 8] for i in range(0, len(order), 8)]; cut = pts[1 + len(F.clips):-1]; rows += [cut[i:i + 6] for i in range(0, len(cut), 6)]
    im = np.full((len(rows) * (th + 26) + 6, 8 * (tw + 8) + 8, 3), 205, "u1")
    for r, row in enumerate(rows):
        for q, (t, l) in enumerate(row): x, y = 8 + q * (tw + 8), 22 + r * (th + 26); im[y:y + th, x:x + tw] = cv2.resize(got[(t, l)], (tw, th), interpolation=cv2.INTER_AREA); cv2.putText(im, f"{l} {t:.2f}s", (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, .42, (20, 20, 20), 1, cv2.LINE_AA)
    M.imwrite(str(out), im); return find


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("edit", nargs="?"); a.add_argument("--out"); a.add_argument("--stills", action="store_true"); a.add_argument("--draft", action="store_true"); a.add_argument("--sound-only", action="store_true", help="keep the picture already in --out, remake the sound"); a.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2)); a.add_argument("--help-edit", action="store_true"); a = a.parse_args()
    if a.help_edit: print(HELP); return
    if not a.edit or not a.out: M.fail("give edit.json and --out")
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        F = Film(a.edit, tmp, a.draft); print(f"{F.dur:.2f}s, {len(F.clips)} clips, average {F.dur / len(F.clips):.2f}s, {F.full[0]}x{F.full[1]} at {F.fps}")
        if a.stills:
            f = sheet(F, out.with_name(out.stem + "-stills.png")); g = {}
            for lv, m in f: at, b = m[1:].split("] ", 1); g.setdefault((lv, b), []).append(at)
            print(f"Stills: {out.with_name(out.stem + '-stills.png')}"); import _studio as S; sys.exit(1 if S.report([(lv, f"[{', '.join(t[:5])}] {b}") for (lv, b), t in g.items()]) else 0)
        snd = f"{tmp}/mix.wav"; info = mixdown(F, snd)
        if a.sound_only: vid = str(out) + ".old.mp4"; os.replace(out, vid)
        else:
            [F.open_clip(i) for i in range(len(F.clips))]; w = max(1, min(a.workers, F.n // 45 or 1)); c = [round(F.n * i / w) for i in range(w + 1)]; jobs = [(a.edit, tmp, a.draft, c[i], c[i + 1], f"{tmp}/p{i}.mp4") for i in range(w)]
            if w == 1: parts = [part(jobs[0])]
            else:
                import multiprocessing as mp
                with ProcessPoolExecutor(w, mp_context=mp.get_context("spawn")) as ex: parts = list(ex.map(part, jobs))
            Path(tmp, "l.txt").write_text("".join(f"file '{Path(p).name}'\n" for p in parts), encoding="utf-8"); vid = f"{tmp}/v.mp4"; M.ff("-f", "concat", "-safe", 0, "-i", f"{tmp}/l.txt", "-c", "copy", vid)
        M.ff("-i", vid, "-i", snd, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-t", f"{F.dur:.4f}", "-movflags", "+faststart", out)
        if a.sound_only: os.unlink(vid)
        tl = {"duration": round(F.dur, 3), "size": F.ed["size"], "fps": F.fps, "clips": [{"at": round(t, 3), "dur": round(c.dur, 3), "src": c.c["src"], "in": c.a, "framed_on": getattr(c, "why", None)} for t, c in zip(F.at, F.clips)], "cuts": F.cuts, "transitions": [t and t["type"] for t in F.tr][:-1], "transition_len": [t and round(t["dur"], 3) or 0 for t in F.tr][:-1], "sfx": info["sfx"], "loudness_target": F.ed.get("loudness", -14), "speech": info.get("speech", False), "script": " ".join(w["w"] for w in M.read_json(F.base / F.ed["captions"]["words"])) if isinstance((F.ed.get("captions") or {}).get("words"), str) else ""}
        out.with_suffix(".timeline.json").write_text(json.dumps(tl, indent=1), encoding="utf-8"); print(f"Film: {out}  " + ("no sound" if info["silent"] else f"sound {info['lufs']:.1f} LUFS, peak {info['peak']:.1f} dB, {len(info['sfx'])} effects")); [print(f"  {l}  {m}") for l, m in info["log"]]
        print("Now run final_check.py on it.")


if __name__ == "__main__":
    main()
