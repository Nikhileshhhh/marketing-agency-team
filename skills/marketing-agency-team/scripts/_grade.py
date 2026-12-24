"""Colour, for photos and video alike. Every correction becomes one lookup table, so a photo and a film can share a look."""
import _media as M
import numpy as np

LUMA = np.array([0.2126, 0.7152, 0.0722])
KNOBS = {"exposure", "contrast", "highlights", "shadows", "temperature", "tint", "saturation", "vibrance", "fade", "split", "gamma", "wb"}
LOOKS = {  # small, deliberate moves; a look should be felt, not noticed
    "clean": dict(contrast=.06, vibrance=.08), "punchy": dict(contrast=.2, vibrance=.25, shadows=-.05), "warm": dict(temperature=.22, contrast=.06, vibrance=.1),
    "golden": dict(temperature=.38, tint=.04, contrast=.08, highlights=-.1, vibrance=.12), "cool": dict(temperature=-.2, contrast=.08), "matte": dict(contrast=-.06, fade=.07, saturation=-.1),
    "film": dict(contrast=.12, fade=.04, temperature=.08, saturation=-.06, split=.5), "teal-orange": dict(contrast=.12, split=1.0, vibrance=.08), "noir": dict(saturation=-1, contrast=.28), "bright": dict(exposure=.22, shadows=.12, vibrance=.1),
}


def lin(x): return np.where(x <= .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)
def enc(x): x = np.clip(x, 0, None); return np.where(x <= .0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - .055)


def to_lab(rgb):
    M = np.array([[.4124564, .3575761, .1804375], [.2126729, .7151522, .0721750], [.0193339, .1191920, .9503041]]); x = lin(rgb) @ M.T / np.array([.95047, 1, 1.08883])
    f = np.where(x > .008856, np.cbrt(np.clip(x, 1e-9, None)), 7.787 * x + 16 / 116); return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def from_lab(lab):
    fy = (lab[..., 0] + 16) / 116; f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], -1); x = np.where(f > .2068966, f ** 3, (f - 16 / 116) / 7.787) * np.array([.95047, 1, 1.08883])
    M = np.array([[3.2404542, -1.5371385, -.4985314], [-.9692660, 1.8760108, .0415560], [.0556434, -.2040259, 1.0572252]]); return np.clip(enc(x @ M.T), 0, 1)


def apply(rgb, exposure=0, contrast=0, highlights=0, shadows=0, temperature=0, tint=0, saturation=0, vibrance=0, fade=0, split=0, gamma=0, wb=None, **_):
    """rgb 0..1. exposure in stops; everything else roughly -1..1."""
    x = lin(np.asarray(rgb, "f8"))
    if wb is not None: x = x * np.asarray(wb)
    x = x * 2 ** exposure * np.array([1 + .22 * temperature, 1 + .02 * temperature - .1 * tint, 1 - .26 * temperature])
    y0 = np.maximum(x @ LUMA, 1e-6); y = enc(y0)          # tone moves work on brightness alone, so colours don't drift
    if gamma: y = np.clip(y, 0, None) ** (2 ** -gamma)
    if shadows: y = y + shadows * .32 * (1 - np.clip(y, 0, 1)) ** 3 * np.clip(y * 4, 0, 1)
    if highlights: y = y + highlights * .32 * np.clip(y, 0, 1) ** 3 * np.where(y < 1, 1 - .35 * y, .65)
    if contrast: c = np.clip(y, 0, 1); s = c * c * (3 - 2 * c); y = y + contrast * 1.35 * (s - c)
    k = np.maximum(y, 0); hi = k > .92; k = np.where(hi, .92 + .08 * np.tanh((k - .92) / .08), k)    # roll off instead of clipping
    x = x * (lin(k) / y0)[..., None]; e = enc(x); l = (e @ LUMA)[..., None]; mx, mn = e.max(-1, keepdims=True), e.min(-1, keepdims=True); sat = (mx - mn) / np.maximum(mx, 1e-6)
    skin = np.clip(1 - np.abs(np.arctan2(1.732 * (e[..., 1:2] - e[..., 2:3]), 2 * e[..., 0:1] - e[..., 1:2] - e[..., 2:3]) - .42) / .45, 0, 1) * np.clip(sat * 4, 0, 1)
    e = l + (e - l) * np.maximum(0, 1 + saturation + vibrance * (1 - sat) * (1 - .6 * skin))
    if split: k = np.clip(l, 0, 1); e = e + split * (.045 * (1 - k) ** 2 * np.array([-1, .15, .9]) + .05 * k ** 2 * (1 - k * .5) * np.array([1, .35, -.9]))
    if fade: e = fade + e * (1 - fade * 1.25)
    return np.clip(e, 0, 1)


def stats(rgb):
    """What a picture looks like, in numbers a colourist would use."""
    p = np.asarray(rgb, "f8").reshape(-1, 3); p = p / 255 if p.max() > 1.5 else p; L = to_lab(p); c = np.hypot(L[:, 1], L[:, 2]); q = np.percentile(L[:, 0], [2, 25, 50, 75, 98])
    return {"mean": L.mean(0).round(2).tolist(), "std": L.std(0).round(2).tolist(), "bright": round(float(q[2]), 1), "black": round(float(q[0]), 1), "white": round(float(q[4]), 1), "contrast": round(float(q[4] - q[0]), 1),
            "colour": round(float(c.mean()), 1), "warmth": round(float(L[:, 2].mean()), 1), "q": q.round(2).tolist()}


def auto(rgb, strength=1.0):
    """A careful first correction: neutral balance, sensible brightness, no drama."""
    p = np.asarray(rgb, "f8").reshape(-1, 3); p = p / 255 if p.max() > 1.5 else p; s = stats(p); x = lin(p); y = enc(x @ LUMA); sat = (p.max(1) - p.min(1)) / np.maximum(p.max(1), .02); wb = None
    m = (sat < .28) & (y > .25) & (y < .95)               # only things that should be grey may set the balance
    if m.mean() > .04: g = x[m].mean(0); wb = np.clip((g @ LUMA) / g, .8, 1.25); wb = 1 + (wb - 1) * .65 * strength; wb = wb / (wb @ LUMA)
    t = np.clip((50 - s["bright"]) / 50, -.5, .6); ex = 0 if abs(t) < .12 else np.sign(t) * (abs(t) - .12) * 1.3
    if s["white"] > 97 and ex > 0: ex *= .35
    return dict(wb=None if wb is None else [round(float(v), 4) for v in wb], exposure=round(float(ex * strength), 3), contrast=round(float(np.clip((86 - s["contrast"]) / 100, -.05, .3) * strength), 3), highlights=-.25 * strength if s["white"] > 98 and s["bright"] > 55 else 0, shadows=round(float(np.clip((9 - s["black"]) / 40, 0, .2) * strength), 3), vibrance=.08 * strength)


def grid(n=33): g = np.linspace(0, 1, n); b, gg, r = np.meshgrid(g, g, g, indexing="ij"); return np.stack([r, gg, b], -1)


def matcher(src, ref, strength=.7):
    """A function that moves pictures with 'src' stats towards the look of 'ref': contrast, depth of black, warmth, richness. It copies the treatment, not the subject, so whites stay white and nothing is pushed far."""
    a, b = src, ref; qa, qb = np.array([0, *a["q"], 100.]), np.array([0, *b["q"], 100.]); qa = np.maximum.accumulate(qa + np.arange(7) * 1e-3)
    def f(rgb):
        L = to_lab(rgb); x = L[..., 0]; w = np.clip(x / 100, 0, 1); d = np.interp(x, qa, qb) - x; d = np.clip(d, -(11 - 6 * w ** 2), 11 - 4 * w); d = np.where(x > 90, np.maximum(d, -3), d); o = L.copy(); o[..., 0] = x + d * strength
        k = np.clip((np.array(b["std"][1:]) + 6) / (np.array(a["std"][1:]) + 6), .78, 1.3); cast = np.clip(np.array(b["mean"][1:]) - np.array(a["mean"][1:]), -9, 9); edge = (np.clip(x / 25, 0, 1) * np.clip((101 - x) / 16, .25, 1))[..., None]; o[..., 1:] = L[..., 1:] * (1 + (k - 1) * strength) + cast * strength * .7 * edge; return from_lab(o)
    return f


def table(steps, n=33):
    """Steps: dicts for apply(), names of looks, or functions. Returns one n^3 table."""
    x = grid(n)
    for s in steps:
        if s is None: continue
        if isinstance(s, dict) and set(s) - KNOBS: M.fail(f"no colour setting called {', '.join(sorted(set(s) - KNOBS))}. Use: {', '.join(sorted(KNOBS - {'wb'}))}")
        x = s(x) if callable(s) else apply(x, **(LOOKS[s] if isinstance(s, str) else s))
    return x


def read_cube(path):
    n, v = 0, []
    for l in open(path, encoding="utf-8", errors="replace"):
        t = l.split()
        if t and t[0] == "LUT_3D_SIZE": n = int(t[1])
        elif len(t) == 3 and t[0][0] in "-.0123456789": v.append([float(q) for q in t])
    T = np.array(v).reshape(n, n, n, 3)
    def f(rgb):
        x = np.clip(rgb, 0, 1) * (n - 1); i = np.clip(x.astype(int), 0, n - 2); d = x - i; o = 0
        for a in (0, 1):
            for b in (0, 1):
                for c in (0, 1): w = np.abs(1 - a - d[..., 0]) * np.abs(1 - b - d[..., 1]) * np.abs(1 - c - d[..., 2]); o = o + w[..., None] * T[i[..., 2] + c, i[..., 1] + b, i[..., 0] + a]
        return o
    return f


def write_cube(T, path):
    n = T.shape[0]; open(path, "w", encoding="utf-8").write(f"LUT_3D_SIZE {n}\n" + "\n".join("%.5f %.5f %.5f" % tuple(v) for v in T.reshape(-1, 3)) + "\n"); return path
