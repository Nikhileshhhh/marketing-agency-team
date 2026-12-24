#!/usr/bin/env python3
"""Edit a photo: light, colour, crop, retouch, cut out, new background, remove things, place artwork, upscale.

  python edit_image.py --look photo.jpg                          read the photo first: what it is, what's wrong, a plan to start from
  python edit_image.py photo.jpg --do edit.json --out out.jpg     carry out the edit (writes out-before-after.png too)
  python edit_image.py photo.jpg --auto --size 1080x1350 --out out.jpg
  python edit_image.py --help-edit                               every step edit.json can hold
"""
import argparse, json, math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M, _grade as G, _see as E
import numpy as np
import cv2
HELP = """edit.json is a list of steps, done in order. Places are 0..1 of the picture (x across, y down) as it is at that step.
 {"do":"straighten"}  or {"do":"straighten","angle":1.8}
 {"do":"perspective","corners":[[.1,.1],[.9,.12],[.92,.9],[.08,.88]]}      top-left, top-right, bottom-right, bottom-left: squares up a page, screen or shopfront
 {"do":"heal","boxes":[[x0,y0,x1,y1],...], "spots":[[x,y,r],...], "polygons":[[[x,y],...]], "mask":"mask.png"}      takes something away and fills in what was behind it
 {"do":"tone","auto":true} or {"exposure":.3,"contrast":.1,"highlights":-.3,"shadows":.3,"temperature":.1,"tint":0,"saturation":0,"vibrance":.15}
      add "where":"subject" | "background" | "faces" | [x0,y0,x1,y1] to work on one part, softly
 {"do":"white","at":[x,y]}               something in the picture that should be neutral white or grey
 {"do":"look","name":"warm"}             clean punchy warm golden cool matte film teal-orange noir bright, or "cube":"my.cube", "strength":.8
 {"do":"match","to":"reference.jpg","strength":.7}                          that photo's light and colour treatment
 {"do":"cutout"}                         keeps the subject, clears the rest ("feather":1, "keep":"largest" | "all", "box":[x0,y0,x1,y1] where the subject is)
 {"do":"background","color":"#f4ead8" | "image":"wall.jpg" | "gradient":["#fff","#e8dcc8"] | "blur":18,  "shadow":"soft"|"contact"|"none", "light_match":true}
 {"do":"backdrop","tint":"#1F4D3A"} or "areas":[{"from":0,"to":.6,"tint":"#FFF6E5"},{"from":.6,"to":1,"tint":"#1F4D3A"}], or "dim":.4      recolours what's behind the subject and keeps its real light and shadow
 {"do":"crop","size":[1080,1350],"focus":"auto"|[x,y],"fill":.62,"room":"top"}    fill: how much of the height the subject takes (after a cutout); room: leave space for words
 {"do":"extend","size":[1080,1920]}      more background round the picture, for a plain wall, table or sky
 {"do":"place","image":"label.png","corners":[[..4 points..]],"opacity":.95,"shade":true}     puts artwork onto a surface, keeping its light and shadow
 {"do":"sharpen","amount":.5}   {"do":"denoise","amount":.4}   {"do":"upscale","to":2000}   {"do":"dehaze","amount":.4}   {"do":"grain","amount":.2}   {"do":"vignette","amount":.2}
 {"do":"soften_skin","amount":.3}        evens blotches lightly and keeps pores; never changes a face's shape
 {"do":"redeye","at":[[x,y,r]]}   {"do":"flip"}   {"do":"rotate","quarter_turns":1}"""


def hexc(s): s = s.lstrip("#"); s = "".join(c * 2 for c in s) if len(s) == 3 else s; return tuple(int(s[i:i + 2], 16) for i in (4, 2, 0))      # BGR


def read(path):
    """A photo as BGR and its transparency, upright and in ordinary colours."""
    from PIL import Image, ImageOps, ImageCms
    import io
    try: im = Image.open(path); im.load()
    except Exception:
        if Path(path).suffix.lower() in (".heic", ".heif"):
            M.pip("pillow_heif", "pillow-heif"); import pillow_heif; pillow_heif.register_heif_opener(); im = Image.open(path); im.load()
        else: M.fail(f"{path} couldn't be opened as a photo")
    icc = im.info.get("icc_profile"); im = ImageOps.exif_transpose(im); al = None
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info: im = im.convert("RGBA"); al = np.asarray(im)[..., 3]; im = im.convert("RGB")
    if icc:
        try: im = ImageCms.profileToProfile(im if im.mode in ("RGB", "CMYK", "L") else im.convert("RGB"), ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB")
        except Exception: pass
    a = np.asarray(im.convert("RGB"))[..., ::-1].copy(); return a, (al.copy() if al is not None and al.min() < 250 else None)


def write(path, a, al=None):
    from PIL import Image, ImageCms
    ic = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes(); rgb = a[..., ::-1]; path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    if al is not None and path.suffix.lower() in (".jpg", ".jpeg"): M.fail("this picture has a clear background, which a .jpg can't hold. Use .png, or add a background step")
    im = Image.fromarray(np.dstack([rgb, al]) if al is not None else rgb); im.save(path, **({"quality": 94, "subsampling": 0, "optimize": True} if path.suffix.lower() in (".jpg", ".jpeg") else {}), icc_profile=ic)


# ---------- the subject ----------
_net = {}
def session(name):
    p = M.model(name)
    if not p: return None
    if name not in _net:
        M.pip("onnxruntime", "onnxruntime"); import onnxruntime as ort
        o = ort.SessionOptions(); o.log_severity_level = 3; _net[name] = ort.InferenceSession(str(p), o, providers=["CPUExecutionProvider"])
    return _net[name]


def guided(I, p, r, eps):
    """Fits a soft mask to the picture's own edges, so hair and leaves survive."""
    b = lambda x: cv2.boxFilter(x, -1, (r, r)); mI, mp = b(I), b(p); a = (b(I * p) - mI * mp) / (b(I * I) - mI * mI + eps); return b(a) * I + b(mp - a * mI)


def subject_mask(a, box=None, keep="all"):
    h, w = a.shape[:2]; s = session("cutout")
    if s is None: M.fail("the cut-out model isn't available here, so the subject can't be separated. Say so, and offer crop, light and colour edits instead")
    x0, y0, x1, y1 = [int(v) for v in (box[0] * w, box[1] * h, box[2] * w, box[3] * h)] if box else (0, 0, w, h); q = a[y0:y1, x0:x1]; i = s.get_inputs()[0]; z = cv2.resize(q, (1024, 1024), interpolation=cv2.INTER_AREA if q.shape[0] > 1024 else cv2.INTER_LINEAR)[..., ::-1].astype("f4"); z = z / max(z.max(), 1) - .5; m = s.run(None, {i.name: z.transpose(2, 0, 1)[None]})[0][0, 0]; m = (m - m.min()) / (m.max() - m.min() + 1e-6); m = cv2.resize(m, (q.shape[1], q.shape[0]), interpolation=cv2.INTER_CUBIC); g = cv2.cvtColor(q, cv2.COLOR_BGR2GRAY).astype("f4") / 255; r = max(5, round(min(q.shape[:2]) / 130) | 1); f = np.clip(guided(g, m.astype("f4"), r, 2e-4), 0, 1); m = np.where((m > .97) | (m < .03), m, f); m = np.clip((m - .08) / .84, 0, 1); M_ = np.zeros((h, w), "f4"); M_[y0:y1, x0:x1] = m
    n, lab, st, _ = cv2.connectedComponentsWithStats((M_ > .5).astype("u1"))
    if n > 1:
        big = st[1:, 4].max(); ok = [k for k in range(1, n) if st[k, 4] >= (big if keep == "largest" else big * .03)]; near = cv2.dilate(np.isin(lab, ok).astype("u1"), np.ones((r * 2 + 1,) * 2)); M_ = M_ * near
    return M_


def clean_edge(a, m):
    """Takes the old background's colour out of half-clear edge pixels."""
    q = (m > .95).astype("f4"); k = max(9, round(min(a.shape[:2]) / 60) | 1); F = a.astype("f4"); num = cv2.blur(F * q[..., None], (k, k)); den = cv2.blur(q, (k, k)); ok = den > .01; near = np.where(ok[..., None], num / np.maximum(den, .01)[..., None], F); e = ((m > .02) & (m < .95) & ok)[..., None]; return np.clip(np.where(e, F * m[..., None] + near * (1 - m[..., None]), F), 0, 255).astype("u1")


# ---------- steps ----------
def region(a, where, S):
    h, w = a.shape[:2]
    if isinstance(where, list): m = np.zeros((h, w), "f4"); m[int(where[1] * h):int(where[3] * h), int(where[0] * w):int(where[2] * w)] = 1; return cv2.GaussianBlur(m, (0, 0), min(h, w) * .03)
    if where == "faces":
        m = np.zeros((h, w), "f4")
        for x, y, fw, fh, _ in E.faces(a): cv2.ellipse(m, (int(x + fw / 2), int(y + fh / 2)), (int(fw * .75), int(fh * .8)), 0, 0, 360, 1, -1)
        return cv2.GaussianBlur(m, (0, 0), max(4, min(h, w) * .03))
    m = subject_mask(a) if S.get("alpha") is None else S["alpha"].astype("f4") / 255; m = cv2.GaussianBlur(m, (0, 0), max(1, min(h, w) / 500)); return m if where == "subject" else 1 - m


def lut(a, T):
    """One 3-D table over a whole photo, in strips."""
    n = T.shape[0]; out = np.empty_like(a); T = T.astype("f4")
    for y in range(0, a.shape[0], 512):
        x = a[y:y + 512].astype("f4") * ((n - 1) / 255); i = np.minimum(x.astype("i4"), n - 2); d = x - i; b, g, r = (i[..., k] for k in range(3)); db, dg, dr = (d[..., k:k + 1] for k in range(3)); o = 0
        for p in (0, 1):
            for q in (0, 1):
                for s in (0, 1): o = o + (db if p else 1 - db) * (dg if q else 1 - dg) * (dr if s else 1 - dr) * T[b + p, g + q, r + s]
        out[y:y + 512] = np.clip(o[..., ::-1] * 255 + .5, 0, 255)
    return out


def blend(a, b, m): m = m[..., None]; return np.clip(a * (1 - m) + b * m + .5, 0, 255).astype("u1")
small = lambda a, n=400: cv2.resize(a, None, fx=min(1, n / max(a.shape[:2])), fy=min(1, n / max(a.shape[:2])), interpolation=cv2.INTER_AREA)[..., ::-1]


def tilt(a):
    """How far off level the picture is. Upright edges tell the truth: walls, doors and poles lean evenly either side of the middle when the camera is level, so what counts is the lean at the centre. A horizon is used only when there are no uprights."""
    q = small(a, 1100)[..., ::-1].copy(); g = cv2.cvtColor(q, cv2.COLOR_BGR2GRAY); h, w = g.shape
    try: L = cv2.createLineSegmentDetector().detect(g)[0]
    except Exception: L = cv2.HoughLinesP(cv2.Canny(g, 60, 160), 1, np.pi / 720, 70, minLineLength=min(h, w) // 12, maxLineGap=6)
    if L is None: return 0, 0
    L = L.reshape(-1, 4).astype("f8"); dx, dy = L[:, 2] - L[:, 0], L[:, 3] - L[:, 1]; n = np.hypot(dx, dy); t = np.degrees(np.arctan2(dy, dx)); k = n > min(h, w) * .07; mx, my, n, t = ((L[:, 0] + L[:, 2]) / 2 / w - .5)[k], ((L[:, 1] + L[:, 3]) / 2 / h - .5)[k], n[k], t[k]; up = (t + 180) % 180 - 90; v = np.abs(up) < 14; side = (t + 90) % 180 - 90; z = np.abs(side) < 10; rng = np.random.default_rng(0)
    if v.sum() >= 4:
        x, y, W = mx[v], up[v], n[v]; best = (0, 0, 0)
        for _ in range(400):                                                # lean at the centre + how fast it changes across the frame
            i, j = rng.choice(len(x), 2, replace=False, p=W / W.sum())
            if abs(x[i] - x[j]) < .12: continue
            m = (y[j] - y[i]) / (x[j] - x[i]); c = y[i] - m * x[i]
            if abs(m) > 40 or abs(c) > 10: continue
            f = float((W * np.exp(-.5 * ((y - c - m * x) / .7) ** 2)).sum()); best = max(best, (f, c, m))
        f, c, m = best
        if f > 0:
            r = np.exp(-.5 * ((y - c - m * x) / .7) ** 2) * W; A = np.stack([np.ones_like(x), x], 1); c, m = np.linalg.lstsq(A * r[:, None], y * r, rcond=None)[0]; sp = np.average(np.abs(x), weights=r) if r.sum() else 0; return round(float(c), 2), round(float(min(1, f / W.sum()) * min(1, f / (1.2 * h)) * min(1, sp / .1)), 2)
    if z.any(): x = np.linspace(-9, 9, 361); d = (n[z][None] * np.exp(-.5 * ((x[:, None] - side[z][None]) / .3) ** 2)).sum(1); i = int(d.argmax()); return round(float(x[i]), 2), round(float(min(1, d[i] / n[z].sum()) * min(1, d[i] / (.7 * w))), 2)
    return 0, 0


def rotated(a, ang, al=None):
    h, w = a.shape[:2]; t = math.radians(abs(ang)); c, s = math.cos(t), math.sin(t); k = max(c + s * h / w, c + s * w / h); R = cv2.getRotationMatrix2D((w / 2, h / 2), ang, k); f = lambda q: cv2.warpAffine(q, R, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101); return f(a), None if al is None else f(al)


def heal(a, m):
    """Fill a hole with what should be behind it. Works at full size on the area around each hole."""
    s = session("heal"); m = (m > 0).astype("u1"); h, w = m.shape; out = a.copy(); r = max(3, round(min(h, w) / 220)); m = cv2.dilate(m, np.ones((2 * r + 1,) * 2)); n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(m, np.ones((4 * r + 1,) * 2)))
    for k in range(1, n):
        x, y, bw, bh, _ = st[k]; side = int(min(max(bw, bh) * 2.4 + 60, max(h, w))); side = max(side, 256); cx, cy = x + bw // 2, y + bh // 2; x0, y0 = max(0, min(w - side, cx - side // 2)), max(0, min(h - side, cy - side // 2)); x1, y1 = min(w, x0 + side), min(h, y0 + side); q, qm = out[y0:y1, x0:x1], (m & (lab == k))[y0:y1, x0:x1]
        if s is not None:
            z, zm = cv2.resize(q, (512, 512), interpolation=cv2.INTER_AREA if side > 512 else cv2.INTER_CUBIC), (cv2.resize(qm * 255, (512, 512), interpolation=cv2.INTER_LINEAR) > 10).astype("f4"); I = s.get_inputs(); f = {}
            for i in I: f[i.name] = zm[None, None] if (i.shape[1] == 1 or "mask" in i.name) else (z[..., ::-1].astype("f4") / 255).transpose(2, 0, 1)[None]
            o = s.run(None, f)[0][0].transpose(1, 2, 0)[..., ::-1]; o = o * 255 if o.max() <= 2 else o; o = cv2.resize(np.clip(o, 0, 255).astype("f4"), (q.shape[1], q.shape[0]), interpolation=cv2.INTER_CUBIC)
            if side > 560:                                                  # large areas come back smooth: give them the grain of their surroundings
                ring = (cv2.dilate(qm, np.ones((41, 41))) - qm) > 0; hp = q.astype("f4") - cv2.GaussianBlur(q, (0, 0), 1.6); sd = float(np.median(np.abs(hp[ring]))) * 1.48 if ring.any() else 0; have = float(np.median(np.abs((o - cv2.GaussianBlur(o, (0, 0), 1.6))[qm > 0]))) * 1.48 if qm.any() else sd; o = o + (cv2.GaussianBlur(np.random.default_rng(1).normal(0, 1, q.shape[:2]).astype("f4"), (0, 0), .7) * 1.5 * math.sqrt(max(0, sd * sd - have * have)))[..., None]
        else: o = cv2.inpaint(q, qm, 5, cv2.INPAINT_TELEA).astype("f4")
        e = cv2.GaussianBlur(qm.astype("f4"), (0, 0), max(1, r * .6)); e = np.maximum(e, 0) * (cv2.dilate(qm, np.ones((3, 3))) > 0) if r < 3 else np.clip(e * 1.6, 0, 1); out[y0:y1, x0:x1] = blend(q, o, np.where(qm > 0, np.maximum(e, .999), e))
    return out


def crop(a, al, size, focus="auto", fill=None, room=None):
    h, w = a.shape[:2]; W, H = size; R = W / H
    if fill and al is not None:                                             # a cut-out: place the subject deliberately on a clear page
        ys, xs = np.where(al > 40); q, qa = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1], al[ys.min():ys.max() + 1, xs.min():xs.max() + 1]; k = min(fill * H / q.shape[0], .86 * W / q.shape[1]); q, qa = (cv2.resize(z, (max(1, round(q.shape[1] * k)), max(1, round(q.shape[0] * k))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC) for z in (q, qa)); O, A = np.zeros((H, W, 3), "u1"), np.zeros((H, W), "u1"); cy = {"top": .62, "bottom": .4}.get(room, .52); y, x = int(np.clip(H * cy - q.shape[0] / 2, 0, H - q.shape[0])), (W - q.shape[1]) // 2; O[y:y + q.shape[0], x:x + q.shape[1]] = q; A[y:y + q.shape[0], x:x + q.shape[1]] = qa; return O, A, k
    cw, ch = (h * R, h) if w / h > R else (w, w / R); f = E.faces(a) if focus == "auto" else []
    if focus == "auto":
        fx, fy, why = E.subject(a)
        if f and ch < h: top = min(v[1] for v in f); fy = min(fy, (top - .12 * ch + ch / 2) / h) if fy * h - ch / 2 > top - .12 * ch else fy
    else: fx, fy = focus
    fy += {"top": -.12, "bottom": .12}.get(room, 0) * ch / h; x0, y0 = np.clip(fx * w - cw / 2, 0, w - cw), np.clip(fy * h - ch / 2, 0, h - ch)
    if f:                                                                   # nobody loses the side of their head
        l, r = min(v[0] for v in f), max(v[0] + v[2] for v in f)
        if r - l < cw * .94: x0 = float(np.clip(x0, max(0, r + .04 * cw - cw), min(w - cw, max(0, l - .04 * cw))))
        else: print(f"  WARN  the faces span more than the crop is wide; someone will be cut off. Use a wider shape")
    q = (slice(int(y0), int(y0 + ch)), slice(int(x0), int(x0 + cw))); k = W / cw; it = cv2.INTER_AREA if k < 1 else cv2.INTER_LANCZOS4; return cv2.resize(a[q], (W, H), interpolation=it), None if al is None else cv2.resize(al[q], (W, H), interpolation=it), k


def shadow(m, kind):
    """A believable shadow from the cut-out's own outline: dark where it touches, wide and faint further out."""
    h, w = m.shape; ys, xs = np.where(m > .5)
    if not len(ys) or kind == "none": return np.zeros((h, w), "f4")
    b, x0, x1, hh = ys.max(), xs.min(), xs.max(), ys.max() - ys.min(); foot = m[max(0, b - int(.1 * hh)):b + 1].max(0); O = np.zeros((h, w), "f4"); t = max(3, int(.035 * hh)); cy = min(h - 1, b - int(.012 * hh)); fx = np.where(foot > .5)[0]; c, hw = (fx.min() + fx.max()) / 2, max(6, (fx.max() - fx.min()) / 2)
    cv2.ellipse(O, (int(c), int(cy)), (int(hw * 1.02), max(2, int(t * .55))), 0, 0, 360, 1, -1); con = cv2.GaussianBlur(O, (0, 0), max(1.5, t * .5)) * .62
    if kind == "contact": return np.clip(con, 0, 1)
    O2 = np.zeros((h, w), "f4"); cv2.ellipse(O2, (int(c + hw * .06), int(cy + t * .6)), (int(hw * 1.25), max(3, int(t * 2.1))), 0, 0, 360, 1, -1); return np.clip(con + cv2.GaussianBlur(O2, (0, 0), max(4, t * 2.2)) * .3, 0, 1)


def step(a, S, s, base):
    h, w = a.shape[:2]; d = s["do"]; al = S.get("alpha"); note = ""
    if d == "tone":
        k = {x: v for x, v in s.items() if x not in ("do", "where", "auto", "strength")}
        if s.get("auto"): src = small(a); src = src if al is None else src[cv2.resize(al, src.shape[1::-1]) > 128]; k = {**G.auto(src, s.get("strength", 1)), **k}; note = "auto: " + ", ".join(f"{x} {v}" for x, v in k.items() if v and x != "wb")
        b = lut(a, G.table([k])); a = blend(a, b, region(a, s["where"], S)) if s.get("where") else b
    elif d == "white":
        x, y = int(s["at"][0] * w), int(s["at"][1] * h); r = max(3, min(h, w) // 100); p = G.lin(a[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1][..., ::-1].reshape(-1, 3) / 255.).mean(0); wb = np.clip((p @ G.LUMA) / np.maximum(p, 1e-4), .5, 2); wb = wb / (wb @ G.LUMA); a = lut(a, G.table([{"wb": wb.tolist()}]))
    elif d == "look": f = G.read_cube(base / s["cube"]) if s.get("cube") else None; (M.fail(f"no look called {s.get('name')}. Try: {', '.join(G.LOOKS)}") if not f and s.get("name") not in G.LOOKS else 0); b = lut(a, G.table([f or s["name"]])); a = cv2.addWeighted(b, s.get("strength", 1), a, 1 - s.get("strength", 1), 0)
    elif d == "match": r, ra = read(base / s["to"]); a = lut(a, G.table([G.matcher(G.stats(small(a)), G.stats(small(r)), s.get("strength", .7))]))
    elif d == "straighten":
        ang, sure = (s["angle"], 1) if "angle" in s else tilt(a)
        if "angle" in s or abs(ang) > .25 and sure > .4: a, S["alpha"] = rotated(a, ang, al); note = f"turned {ang} degrees"
        else: note = "level enough, or no clear upright to judge by; left alone. Give an angle if it still looks off"
    elif d == "perspective":
        c = np.float32(s["corners"]) * [w, h]; n = lambda i, j: float(np.linalg.norm(c[i] - c[j])); W, H = s.get("size", [round(max(n(0, 1), n(3, 2))), round(max(n(0, 3), n(1, 2)))]); a = cv2.warpPerspective(a, cv2.getPerspectiveTransform(c.astype("f4"), np.float32([[0, 0], [W, 0], [W, H], [0, H]])), (int(W), int(H)), flags=cv2.INTER_CUBIC); S["alpha"] = None
    elif d == "heal":
        m = np.zeros((h, w), "u1")
        for x0, y0, x1, y1 in s.get("boxes", []): m[int(y0 * h):int(math.ceil(y1 * h)), int(x0 * w):int(math.ceil(x1 * w))] = 1
        for x, y, r in s.get("spots", []): cv2.circle(m, (int(x * w), int(y * h)), max(1, int(r * min(h, w))), 1, -1)
        for p in s.get("polygons", []): cv2.fillPoly(m, [np.int32(np.array(p) * [w, h])], 1)
        if s.get("mask"): m |= (cv2.resize(cv2.imread(str(base / s["mask"]), 0), (w, h)) > 127).astype("u1")
        if not m.any(): M.fail("heal: nothing was marked")
        if m.mean() > .35: note = f"WARN  that hole is {m.mean():.0%} of the picture; what fills it is invented"
        a = heal(a, m)
    elif d == "cutout": m = subject_mask(a, s.get("box"), s.get("keep", "all")); m = cv2.GaussianBlur(m, (0, 0), s["feather"]) if s.get("feather") else m; a = clean_edge(a, m); S["alpha"] = (m * 255 + .5).astype("u1"); note = f"subject covers {(m > .5).mean():.0%}, soft edge {((m > .05) & (m < .95)).mean():.1%}"
    elif d == "background":
        if al is None: m = subject_mask(a); F = clean_edge(a, m) if "blur" not in s else a
        else: m, F = al.astype("f4") / 255, a
        if "color" in s: B = np.full_like(a, hexc(s["color"]))
        elif "gradient" in s: c0, c1 = (np.array(hexc(c), "f4") for c in s["gradient"]); k = np.linspace(0, 1, h)[:, None, None]; B = (c0 * (1 - k) + c1 * k + np.random.default_rng(1).uniform(-.5, .5, (h, w, 1)) + .5).clip(0, 255).astype("u1"); B = np.broadcast_to(B, a.shape).copy()
        elif "image" in s: q, _ = read(base / s["image"]); B = crop(q, None, [w, h], s.get("focus", [.5, .5]))[0]; B = cv2.GaussianBlur(B, (0, 0), s["soften"]) if s.get("soften") else B
        elif "blur" in s:
            wt = 1 - cv2.dilate(m, np.ones((9, 9))); r = float(s["blur"]) * min(h, w) / 1080; X = a.astype("f4") * wt[..., None]; B = (cv2.GaussianBlur(X, (0, 0), r) / np.maximum(cv2.GaussianBlur(wt, (0, 0), r), 1e-3)[..., None]).clip(0, 255).astype("u1")
        else: M.fail("background: give color, gradient, image or blur")
        if s.get("light_match") and "image" in s: f0 = G.stats(small(F)[cv2.resize(m, small(F).shape[1::-1]) > .5]); F = lut(F, G.table([G.matcher(f0, G.stats(small(B)), .4)]))
        sh = shadow(m, s.get("shadow", "none" if "blur" in s else "soft")); tint = (B.astype("f4") / 255) ** 1.7 * B * .42; a = blend(blend(B, tint, sh * (1 - m)), F, m); S["alpha"] = None
    elif d == "backdrop":
        import _matte as X
        m = subject_mask(a, s.get("subject_box"), s.get("keep", "all")) if al is None else al.astype("f4") / 255; B = X.Backdrop({k: v for k, v in s.items() if k != "do"}, [a], [m], base, (w, h)).paint(a, m); a = blend(B, clean_edge(a, m), m); S["alpha"] = None
    elif d == "crop": a, S["alpha"], k = crop(a, al, s["size"], s.get("focus", "auto"), s.get("fill"), s.get("room")); note = f"WARN  enlarged {k:.1f} times; it will look soft" if k > 1.6 else ""
    elif d == "extend":
        W, H = s["size"]; k = min(W / w, H / h); q = cv2.resize(a, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC); y, x = (H - q.shape[0]) // 2, (W - q.shape[1]) // 2; O = cv2.copyMakeBorder(q, y, H - q.shape[0] - y, x, W - q.shape[1] - x, cv2.BORDER_REFLECT_101 if max(y, x) < min(q.shape[:2]) else cv2.BORDER_REPLICATE); m = np.ones((H, W), "u1"); m[y + 2:y + q.shape[0] - 2, x + 2:x + q.shape[1] - 2] = 0; z = 512 / max(H, W); sm, mm = cv2.resize(O, None, fx=z, fy=z, interpolation=cv2.INTER_AREA), None; mm = cv2.resize(m, sm.shape[1::-1], interpolation=cv2.INTER_NEAREST); lo = cv2.resize(heal(sm, mm), (W, H), interpolation=cv2.INTER_CUBIC); g = np.random.default_rng(2).normal(0, 1, (H, W, 1)); hp = q.astype("f4") - cv2.GaussianBlur(q, (0, 0), 1.6); sd = float(np.percentile(np.abs(hp), 50)); a = blend(O, np.clip(lo + g * sd * 1.2, 0, 255), cv2.GaussianBlur(m.astype("f4"), (0, 0), 3)); a[y + 6:y + q.shape[0] - 6, x + 6:x + q.shape[1] - 6] = q[6:-6, 6:-6]; S["alpha"] = None; note = f"{m.mean():.0%} of the picture is new. Look at it closely: this only suits plain surroundings"
    elif d == "place":
        q, qa = read(base / s["image"]); qa = np.full(q.shape[:2], 255, "u1") if qa is None else qa; c = (np.float32(s["corners"]) * [w, h]).astype("f4"); P = cv2.getPerspectiveTransform(np.float32([[0, 0], [q.shape[1], 0], [q.shape[1], q.shape[0]], [0, q.shape[0]]]), c); sc = np.sqrt(abs(cv2.contourArea(c)) / (q.shape[0] * q.shape[1])); q = cv2.GaussianBlur(q, (0, 0), .35 / sc) if sc < .6 else q; W_ = cv2.warpPerspective(q, P, (w, h), flags=cv2.INTER_CUBIC); m = cv2.warpPerspective(qa, P, (w, h), flags=cv2.INTER_LINEAR).astype("f4") / 255 * s.get("opacity", .97)
        if s.get("shade", True):                                            # keep the surface's own light: its brightness against its typical brightness
            L = cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype("f4"), (0, 0), max(1.5, min(h, w) / 160)); ref = float(np.percentile(L[m > .5], 75)) if (m > .5).any() else 128; W_ = np.clip(W_ * np.clip(L / max(ref, 8), .25, 1.25)[..., None], 0, 255)
        a = blend(a, W_, m)
    elif d == "sharpen": r = max(.8, min(h, w) / 1400); g = cv2.GaussianBlur(a, (0, 0), r); L = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype("f4"); e = np.clip((np.abs(L - cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)) - 1.2) / 3, 0, 1); a = blend(a, cv2.addWeighted(a, 1 + 1.6 * s.get("amount", .5), g, -1.6 * s.get("amount", .5), 0), cv2.GaussianBlur(e, (0, 0), 1))
    elif d == "denoise": k = s.get("amount", .4); a = cv2.addWeighted(cv2.fastNlMeansDenoisingColored(a, None, 3 + 7 * k, 5 + 12 * k, 5, 15), min(1, .5 + .5 * k), a, 1 - min(1, .5 + .5 * k), 0)
    elif d == "upscale":
        k = s.get("to", 2000) / max(h, w)
        if k > 1: a = cv2.resize(cv2.bilateralFilter(a, 5, 8, 2), None, fx=k, fy=k, interpolation=cv2.INTER_LANCZOS4); S["alpha"] = None if al is None else cv2.resize(al, a.shape[1::-1], interpolation=cv2.INTER_CUBIC); a, _ = step(a, S, {"do": "sharpen", "amount": .45}, base); note = f"{k:.1f} times larger. This keeps edges clean; it can't add detail that was never there"
    elif d == "dehaze": k = s.get("amount", .4); x = small(a, 600); dk = cv2.erode(x.min(2), np.ones((15, 15))); A = np.percentile(x.reshape(-1, 3)[(dk.ravel() >= np.percentile(dk, 99))], 90, 0); t = 1 - .85 * k * cv2.erode((x / np.maximum(A, 1)).min(2).astype("f4"), np.ones((9, 9))); t = cv2.resize(cv2.GaussianBlur(t, (0, 0), 14), (w, h)); a = np.clip((a.astype("f4") - A[::-1]) / np.maximum(t, .35)[..., None] + A[::-1], 0, 255).astype("u1")
    elif d == "grain": g = cv2.GaussianBlur(np.random.default_rng(3).normal(0, 1, (h, w)).astype("f4"), (0, 0), max(.6, min(h, w) / 1800)); L = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY) / 255.; a = np.clip(a + (g * 38 * s.get("amount", .2) * (4 * L * (1 - L) * .7 + .3))[..., None], 0, 255).astype("u1")
    elif d == "vignette": y, x = np.mgrid[0:h, 0:w]; r = np.hypot((x / w - .5) / .72, (y / h - .5) / .72); a = np.clip(a * (1 - s.get("amount", .2) * np.clip(r - .45, 0, 1) ** 1.6 * 2)[..., None], 0, 255).astype("u1")
    elif d == "soften_skin":
        k = min(.6, s.get("amount", .3)); m = region(a, "faces", S); y = cv2.cvtColor(a, cv2.COLOR_BGR2YCrCb); skin = cv2.inRange(y, (40, 133, 77), (250, 180, 135)).astype("f4") / 255; m = m * cv2.GaussianBlur(skin, (0, 0), 3); r = max(3, min(h, w) / 160); lo = cv2.bilateralFilter(a, 0, 26, r); fine = a.astype("f4") - cv2.GaussianBlur(a, (0, 0), r * .45); a = blend(a, np.clip(cv2.GaussianBlur(lo, (0, 0), r * .45) + fine, 0, 255), m * k)
    elif d == "redeye":
        for x, y, r in s["at"]: m = np.zeros((h, w), "f4"); cv2.circle(m, (int(x * w), int(y * h)), int(r * min(h, w)), 1, -1); m = cv2.GaussianBlur(m, (0, 0), 1.5) * (a[..., 2].astype("f4") > 1.5 * np.maximum(a[..., 0], a[..., 1])); g = np.repeat(np.minimum(a[..., 0], a[..., 1])[..., None], 3, 2) * .8; a = blend(a, g, m)
    elif d == "flip": a = a[:, ::-1].copy(); S["alpha"] = None if al is None else al[:, ::-1].copy()
    elif d == "rotate": k = -int(s.get("quarter_turns", 1)); a = np.rot90(a, k).copy(); S["alpha"] = None if al is None else np.rot90(al, k).copy()
    else: M.fail(f"no step called '{d}'. See --help-edit")
    return a, note


def on_check(a, al):
    if al is None: return a
    h, w = a.shape[:2]; y, x = np.mgrid[0:h, 0:w]; q = max(8, min(h, w) // 40); B = np.where((((x // q) + (y // q)) % 2)[..., None] == 0, 235, 205).astype("u1"); return blend(np.broadcast_to(B, a.shape), a, al.astype("f4") / 255)


def describe(path, out=None):
    """What a retoucher notices in the first ten seconds, in numbers."""
    a, al = read(path); h, w = a.shape[:2]; s = G.stats(small(a)); f = E.faces(a); ang, sure = tilt(a); sharp = E.sharpness(a); x, y, why = E.subject(a); g = cv2.cvtColor(small(a, 900)[..., ::-1].copy(), cv2.COLOR_BGR2GRAY).astype("f4"); hp = np.abs(g - cv2.GaussianBlur(g, (0, 0), 1)); flat = cv2.GaussianBlur(np.abs(g - cv2.GaussianBlur(g, (0, 0), 4)), (0, 0), 6); noise = float(np.median(hp[flat < np.percentile(flat, 30)])); hot = float((a.min(2) >= 254).mean()); blk = float((a.max(2) <= 3).mean()); au = G.auto(small(a)); P = []
    print(f"{Path(path).name}: {w}x{h}" + (", clear background" if al is not None else "") + f". Light {s['bright']:.0f} of 100, contrast {s['contrast']:.0f}, colour {s['colour']:.0f}, warmth {s['warmth']:+.0f}. {len(f)} faces. Eye goes to ({x:.2f}, {y:.2f}).")
    if abs(ang) > .4 and sure > .4 and abs(ang) < 7: print(f"  Leaning {ang} degrees."); P.append({"do": "straighten"})
    if noise > 1.9: print("  Grainy."); P.append({"do": "denoise", "amount": .4})
    if hot > .03: print(f"  {hot:.0%} is pure white. If that's a window or lamp, leave it; detail there is gone.")
    if blk > .05: print(f"  {blk:.0%} is pure black.")
    if sharp < 14: print("  Soft or slightly out of focus. Sharpening helps edges only; ask for a better frame if there is one.")
    if min(w, h) < 1000: print(f"  Small for a post: enlarging past {1080 / min(w, h):.1f}x will show.")
    q = {k: v for k, v in au.items() if k == "exposure" and abs(v) > .05 or k in ("contrast", "shadows") and v > .04 or k == "wb" and v and max(v) > 1.04}
    if q: print("  Wants: " + ", ".join({"exposure": f"exposure {v:+.2f}" if k == "exposure" else "", "contrast": "more contrast", "shadows": "deeper detail in the shadows", "wb": "a colour cast taken out"}[k] for k, v in q.items()) + ".")
    P += [{"do": "tone", "auto": True}, {"do": "sharpen", "amount": .35}]; print("  A place to start: " + json.dumps(P)); print("  Now look at the photo itself, then write the edit around what it is for."); return P


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("photo", nargs="?"); a.add_argument("--look", action="store_true"); a.add_argument("--do", dest="todo", help="edit.json, or the steps themselves"); a.add_argument("--auto", action="store_true"); a.add_argument("--size"); a.add_argument("--out"); a.add_argument("--help-edit", action="store_true"); a = a.parse_args()
    if a.help_edit: print(HELP); return
    if not a.photo or not Path(a.photo).exists(): M.fail("give a photo that exists")
    if a.look: describe(a.photo); return
    if not a.out: M.fail("give --out")
    if Path(a.out).resolve() == Path(a.photo).resolve(): M.fail("that would overwrite the original. Choose another name")
    if a.todo: isf = not a.todo.lstrip().startswith("["); base = Path(a.todo).resolve().parent if isf else Path.cwd(); steps = M.read_json(a.todo, not isf)
    elif a.auto: base = Path.cwd(); steps = describe(a.photo)
    else: M.fail("give --do or --auto")
    if a.size: steps = steps + [{"do": "crop", "size": [int(v) for v in a.size.split("x")]}]
    im, al = read(a.photo); before = im.copy(); S = {"alpha": al}
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or "do" not in s: M.fail(f"step {i + 1} needs a \"do\"")
        try: im, note = step(im, S, s, base)
        except KeyError as e: M.fail(f"step {i + 1} ({s['do']}) needs {e}. See --help-edit")
        print(f"  {s['do']}" + (f": {note}" if note else ""))
    write(a.out, im, S["alpha"]); out = Path(a.out); hh = 900; f = lambda q: cv2.resize(q, (round(hh * q.shape[1] / q.shape[0]), hh), interpolation=cv2.INTER_AREA); cv2.imwrite(str(out.with_name(out.stem + "-before-after.png")), np.hstack([f(before), np.full((hh, 14, 3), 255, "u1"), f(on_check(im, S["alpha"]))])); print(f"{out}: {im.shape[1]}x{im.shape[0]}. Look at {out.with_name(out.stem + '-before-after.png')}, then run final_check.py on it.")


if __name__ == "__main__": main()
