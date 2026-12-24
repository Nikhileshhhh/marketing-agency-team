"""Keeps a moving subject apart from what's behind it, so words, colours or another place can go in between."""
import _media as M
import numpy as np
import hashlib, os
import cv2
STEP = 1 / 3                                              # look properly three times a second and follow the movement in between (tested: as close as six)


class Matte:
    def __init__(s, path, p, lo, hi, box=None, keep="all", cube=None):
        import edit_image as I, _grade as G, study as S
        st = os.stat(path); tag = hashlib.md5(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{box}|{keep}|2".encode()).hexdigest()[:14]; d = M.CACHE / "mattes" / tag; d.mkdir(parents=True, exist_ok=True); end = p["v_duration"] - .04; s.T = [round(k * STEP, 4) for k in range(int(np.floor(max(0, lo) / STEP)), int(np.ceil(hi / STEP)) + 1) if k * STEP <= end] or [max(0, end)]; s.G, s.A = [], []; f = G.read_cube(cube) if cube else None
        todo = [t for t in s.T if not (d / f"{t:.3f}.png").exists()]
        if todo: print(f"  separating the subject in {os.path.basename(path)}: {len(todo)} looks, about {len(todo) * 3.6 / 60:.1f} min on a small computer. Kept for next time.", flush=True)
        for t in s.T:
            a, g = d / f"{t:.3f}.png", d / f"{t:.3f}.jpg"
            if not (a.exists() and g.exists()):
                im = S.big(path, p, t, 960); m = (I.subject_mask(im, box, keep) * 255 + .5).astype("u1"); cv2.imwrite(str(g), im, [1, 95]); cv2.imwrite(f"{a}.tmp.png", m); os.replace(f"{a}.tmp.png", a)
            m, im = cv2.imread(str(a), 0), cv2.imread(str(g)); k = 480 / im.shape[1]; q = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
            if f: q = (f(q[..., ::-1] / 255.)[..., ::-1] * 255 + .5).astype("u1")
            s.G.append(cv2.cvtColor(q, cv2.COLOR_BGR2GRAY)); s.A.append(m)
        s.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST); s.last = None

    def at(s, t, frame):
        """How much of each pixel belongs to the subject, 0..1, at the frame's own size."""
        if s.last and s.last[0] == t and s.last[1].shape[:2] == frame.shape[:2]: return s.last[1]
        h, w = frame.shape[:2]; k = 480 / w; g = cv2.cvtColor(cv2.resize(frame, (480, s.G[0].shape[0]), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY); j = int(np.searchsorted(s.T, t)); J = sorted({max(0, min(len(s.T) - 1, j - 1)), max(0, min(len(s.T) - 1, j))}); yy, xx = np.mgrid[0:g.shape[0], 0:480].astype("f4"); num, den = 0, 1e-6
        for i in J:
            F = s.dis.calc(g, s.G[i], None); mx, my = xx + F[..., 0], yy + F[..., 1]; q = s.A[i].shape[1] / 480; a = cv2.remap(s.A[i], cv2.resize(mx, (960, round(960 * h / w))) * q, cv2.resize(my, (960, round(960 * h / w))) * q, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype("f4") / 255; e = cv2.blur(np.abs(cv2.remap(s.G[i], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype("f4") - g), (7, 7)); c = np.exp(-e / 9) * max(.05, 1 - abs(s.T[i] - t) / STEP) + 1e-4; c = cv2.resize(c, (a.shape[1], a.shape[0])); num = num + a * c; den = den + c
        a = cv2.resize(num / den, (w, h), interpolation=cv2.INTER_LINEAR); import edit_image as I
        r = max(5, round(min(h, w) / 130) | 1); f = np.clip(I.guided(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype("f4") / 255, a, r, 3e-4), 0, 1); a = np.clip((np.where((a > .97) | (a < .03), a, f) - .16) / .76, 0, 1); s.last = (t, a); return a


def hexc(c): c = c.lstrip("#"); c = "".join(x * 2 for x in c) if len(c) == 3 else c; return np.array([int(c[i:i + 2], 16) for i in (4, 2, 0)], "f4")


class Backdrop:
    """What happens behind the subject. Light and shade are measured once per shot, so nothing flickers."""
    def __init__(s, b, sample, alphas, base, size):
        s.b, s.W, s.H = b, *size; s.areas = b.get("areas") or [{k: v for k, v in b.items() if k in ("tint", "color", "strength", "relief")}]; s.ref = []; s.img = None
        for r in s.areas:
            if "tint" not in r: s.ref.append(None); continue
            v = []
            for f, a in zip(sample, alphas): h = f.shape[0]; y0, y1 = int(r.get("from", 0) * h), int(math_ceil(r.get("to", 1) * h)); q = f[y0:y1].astype("f4").mean(2); v.append(q[a[y0:y1] < .1])
            v = np.concatenate(v) if v else np.array([128.]); s.ref.append(max(6., float(np.median(v))) if len(v) else 128.)
        if b.get("image"): import edit_image as I; im, _ = I.read(base / b["image"]); s.img = I.crop(im, None, [s.W, s.H], [.5, .5])[0]; s.img = cv2.GaussianBlur(s.img, (0, 0), b["soften"]) if b.get("soften") else s.img

    def paint(s, f, a):
        """The background of one source frame, treated. f stays as filmed; the subject is put back on top later."""
        h, w = f.shape[:2]; o = f
        if "blur" in s.b:
            k = 4; q = cv2.resize(f, (w // k, h // k), interpolation=cv2.INTER_AREA).astype("f4"); m = 1 - cv2.dilate(cv2.resize(a, (w // k, h // k)), np.ones((5, 5))); r = max(.6, s.b["blur"] * min(h, w) / 1080 / k); o = (cv2.GaussianBlur(q * m[..., None], (0, 0), r) / np.maximum(cv2.GaussianBlur(m, (0, 0), r), 2e-2)[..., None]).clip(0, 255); o = cv2.resize(o, (w, h)).astype("u1")
        if s.areas and any(set(r) & {"tint", "color"} for r in s.areas):
            O = o.astype("f4"); L = cv2.GaussianBlur(o, (0, 0), .8).astype("f4").mean(2)
            for r, ref in zip(s.areas, s.ref):
                y0, y1, sf = r.get("from", 0) * h, r.get("to", 1) * h, max(1., r.get("soft", .004) * h); y = np.arange(h, dtype="f4"); m = np.clip((y - y0) / sf + .5, 0, 1) if y0 > 0 else np.ones(h, "f4"); m = m * (np.clip((y1 - y) / sf + .5, 0, 1) if y1 < h else 1); g = m * r.get("strength", 1); i0, i1 = np.where(g > 0)[0][[0, -1]]; g = g[i0:i1 + 1, None, None]
                if "color" in r: C = hexc(r["color"])[None, None]
                else: x = 1 + (L[i0:i1 + 1] / ref - 1) * r.get("relief", .7); C = hexc(r["tint"]) * np.clip(x, .12, 1)[..., None] + (255 - hexc(r["tint"])) * (np.clip(x - 1, 0, 2) * .28)[..., None]
                O[i0:i1 + 1] = O[i0:i1 + 1] * (1 - g) + C * g
            o = O.clip(0, 255).astype("u1")
        if s.b.get("dim"): o = cv2.convertScaleAbs(o, alpha=1 - s.b["dim"])
        return o


def math_ceil(x): return int(-(-x // 1))


WORDS_PAGE = r"""<!doctype html><meta charset=utf-8>%(fonts)s<style>*{margin:0;padding:0;box-sizing:border-box}html,body{width:%(W)dpx;height:%(H)dpx;overflow:hidden;background:transparent!important}
div{position:absolute;white-space:pre;line-height:.95;font-weight:800;letter-spacing:-.02em;transform-origin:0 60%%}</style><script>
const L=%(lines)s,eo=k=>1-Math.pow(1-Math.min(1,Math.max(0,k)),3);const E=L.map(l=>{const d=document.createElement('div');d.textContent=l.text;Object.assign(d.style,{left:l.x*%(W)d+'px',top:l.y*%(H)d+'px',fontSize:l.size+'px',color:l.color||'#fff',fontFamily:(l.font?'"'+l.font+'",':'var(--f-display,Inter),')+'Inter,Arial,sans-serif',fontWeight:l.weight||800});document.body?document.body.append(d):addEventListener('DOMContentLoaded',()=>document.body.append(d));return d});
window.film={width:%(W)d,height:%(H)d,fps:30,duration:99,key(t){return L.map(l=>Math.min(12,Math.max(0,Math.floor((t-(l.at||0))*30)))).join('/')},seek(t){L.forEach((l,i)=>{const k=l.at==null||l.at<0?1:eo((t-l.at)/.36),s=E[i].style,w=l['in']||'wipe';s.opacity=k>0?(w=='wipe'?1:k):0;s.clipPath=w=='wipe'?(k<1?`inset(-30%% ${(1-k)*125-25}%% -30%% -25%%)`:'none'):'';s.transform=w=='rise'?`translateY(${(1-k)*l.size*.5}px)`:w=='pop'?`scale(${.8+.2*k})`:''})}};</script><body><script>document.body.append(...E);film.seek(0)</script></body>"""
