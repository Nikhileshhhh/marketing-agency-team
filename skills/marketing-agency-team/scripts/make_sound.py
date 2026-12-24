#!/usr/bin/env python3
"""Original music and sound effects, made here, free to use. Nothing is copied from a recording.

  python make_sound.py music --style upbeat --length 20 --hits 4,12 --out audio/music.wav
  python make_sound.py sfx whoosh pop ding --out audio/sfx/
  python make_sound.py list

--hits: seconds where something big happens in the film. The tempo is chosen so those moments land on the beat, and the music
lifts there. A .beats.json is written beside the music with every beat and bar, so cuts can be placed on them.
"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M
import numpy as np
M.pip("scipy", "scipy")
from scipy.signal import butter, fftconvolve, sosfilt
SR = M.SR
T = lambda d: np.arange(int(d * SR)) / SR


# ---------- building blocks ----------
def filt(x, kind, f, order=2):
    return sosfilt(butter(order, np.array(f) / (SR / 2), kind, output="sos"), x, axis=0)


def noise(d, rng): return rng.standard_normal(int(d * SR)).astype("f8")


def env(d, a=0.005, r=0.1, curve=4.0):
    t = T(d); e = np.minimum(1, t / max(a, 1e-4)); tail = np.clip((t - a) / max(d - a, 1e-4), 0, 1)
    return e * np.exp(-curve * tail) * np.minimum(1, (d - t) / min(r, d / 3 + 1e-6)).clip(0, 1)


def sweep(d, f, width, amp, rng):
    """Noise whose colour moves smoothly: f, width (octaves) and amp are functions of 0..1. The heart of every whoosh."""
    n = int(d * SR); N, hop = 2048, 256; win = np.hanning(N); x = rng.standard_normal(n + 2 * N); out = np.zeros(n + 2 * N); nrm = np.zeros_like(out)
    fr = np.fft.rfftfreq(N, 1 / SR); lf = np.log2(np.maximum(fr, 10))
    for i in range(0, n + N, hop):
        k = np.clip((i - N / 2) / n, 0, 1)
        mask = np.exp(-0.5 * ((lf - np.log2(f(k))) / width(k)) ** 2)
        s = np.fft.irfft(np.fft.rfft(x[i:i + N] * win) * mask) * win; out[i:i + N] += s; nrm[i:i + N] += win ** 2
    y = (out / np.maximum(nrm, 1e-3))[N:N + n]; y /= np.sqrt((y ** 2).mean()) + 1e-9
    return y * amp(np.linspace(0, 1, n))


def tone(d, f, phase=0.0):
    f = np.broadcast_to(f, (int(d * SR),)) if np.ndim(f) else np.full(int(d * SR), float(f))
    return np.sin(2 * np.pi * np.cumsum(f) / SR + phase)


def soft(x, ms=25):
    """End at silence. A sound cut off while still ringing clicks."""
    n = min(len(x), int(ms / 1000 * SR)); x = np.array(x, 'f8'); w = np.cos(np.linspace(0, np.pi / 2, n)) ** 2; x[-n:] *= w if x.ndim == 1 else w[:, None]; return x


def modes(d, fs, amps, decays):
    t = T(d); return soft(sum(a * np.exp(-t / k) * np.sin(2 * np.pi * f * t + i) for i, (f, a, k) in enumerate(zip(fs, amps, decays))), min(120, d * 300))


_ir = {}
def room(x, size=0.35, wet=0.2, bright=6000, seed=3):
    """Space around a dry sound, stereo out."""
    k = (size, bright, seed)
    if k not in _ir:
        r = np.random.default_rng(seed); n = int(size * 3 * SR); t = np.arange(n) / SR
        h = r.standard_normal((n, 2)) * np.exp(-6.9 * t / (size * 2.6))[:, None]; h = filt(h, "low", bright); h = filt(h, "high", 180); h[:int(.004 * SR)] = 0
        _ir[k] = h / np.sqrt((h ** 2).sum(0))
    x = x if x.ndim == 2 else np.stack([x, x], 1); h = _ir[k]
    w = np.stack([fftconvolve(x[:, c], h[:, c]) for c in (0, 1)], 1); y = np.zeros_like(w); y[:len(x)] = x
    return y + w * wet


def pan(x, p):
    p = np.broadcast_to(p, (len(x),)); a = (np.clip(p, -1, 1) + 1) * np.pi / 4; return np.stack([x * np.cos(a), x * np.sin(a)], 1) * 1.2


def put(buf, x, at, g=1.0):
    i = int(at * SR); x = x if x.ndim == 2 else np.stack([x, x], 1)
    if i < 0: x = x[-i:]; i = 0
    n = min(len(x), len(buf) - i)
    if n > 0: buf[i:i + n] += x[:n] * g


# ---------- sound effects ----------
def _whoosh(d, lo, hi, w, peak, rng, side=1, body=0.0):
    k = np.linspace(0, 1, int(d * SR)); a = lambda k: (np.clip(k / peak, 0, 1) ** 2.2) * (np.clip((1 - k) / (1 - peak), 0, 1) ** 1.6)
    f = lambda k: lo * (hi / lo) ** (np.sin(np.pi * np.clip(k / (2 * peak) if k < peak else 0.5 + (k - peak) / (2 * (1 - peak)), 0, 1)))
    y = sweep(d, f, lambda k: w, a, rng) + 0.35 * sweep(d, lambda k: f(k) * 2.6, lambda k: w * .8, a, rng)
    if body: y += body * tone(d, 90 * (1 + .8 * np.sin(np.pi * k))) * a(k)
    return room(pan(y, side * (k * 1.6 - .8)), .25, .12)


def _bell(f, d=1.4, b=1.0): return modes(d, f * np.array([1, 2.0, 2.76, 5.4, 8.93]), [1, .35 * b, .42 * b, .22 * b, .1 * b], [d * .42, d * .3, d * .2, d * .09, d * .05])


def _drop(f0, f1, d): k = T(d) / d; return soft(tone(d, f0 * (f1 / f0) ** (k ** .6)) * np.exp(-k * 5) * np.minimum(1, k * 60), d * 250)


def _hit(rng, f0=150, f1=42, d=.9, click=.5, dirt=1.6):
    k = T(d); y = np.sin(2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-k * 28)) / SR) * np.exp(-k / (d * .3)); n = filt(noise(.12, rng), "band", [300, 5000]) * env(.12, .0005, .02, 9)
    y[:len(n)] += n * click; return soft(np.tanh(y * dirt), min(250, d * 400))


def _ice(rng, n=3, d=1.0):
    b = np.zeros((int((d + .6) * SR), 2)); t = 0.0
    for i in range(n):
        f = rng.uniform(2300, 4300); put(b, pan(modes(.35, f * np.array([1, 1.51, 2.27, 2.9]), [1, .6, .4, .25], [.06, .045, .03, .02]), rng.uniform(-.5, .5)), t, rng.uniform(.5, 1)); t += rng.uniform(.05, .16)
    return room(b, .2, .18, 9000)


def _bubbles(rng, d, rate, lo, hi, g=lambda k: 1):
    b = np.zeros((int((d + .15) * SR), 2)); t = 0.0
    while t < d:
        f = lo * (hi / lo) ** rng.random(); L = min(.09, 14 / f); put(b, pan(_drop(f, f * rng.uniform(1.15, 1.7), L), rng.uniform(-.7, .7)), t, rng.uniform(.2, 1) ** 2 * g(t / d)); t += rng.exponential(1 / rate)
    return b


def _seq(parts, d): b = np.zeros((int(d * SR), 2)); [put(b, *p) for p in parts]; return b


def _type(rng, d=1.0):
    b = np.zeros((int((d + .1) * SR), 2)); t = 0.02
    while t < d:
        c = filt(noise(.03, rng), "band", [1800, 7500]) * env(.03, .0004, .01, 9) + .6 * modes(.03, [rng.uniform(280, 420)], [1], [.008]); put(b, pan(c, rng.uniform(-.25, .25)), t, rng.uniform(.6, 1)); t += rng.uniform(.06, .15)
    return room(b, .15, .08)


def _paper(rng, d=.45):
    a = lambda k: np.sin(np.pi * k) ** 1.3 * (.55 + .45 * np.abs(np.interp(k, np.linspace(0, 1, 40), rng.random(40)))); return pan(sweep(d, lambda k: 2600 + 2600 * k, lambda k: 1.0, a, rng), np.linspace(-.5, .5, int(d * SR)))


def _glitch(rng, d=.4):
    y = np.zeros(int(d * SR)); i = 0
    while i < len(y):
        L = int(rng.uniform(.012, .05) * SR); k = rng.integers(0, 3); s = np.sign(tone(L / SR, rng.uniform(80, 2400))) * .5 if k == 0 else rng.standard_normal(L) * .4 if k == 1 else np.zeros(L); s = np.repeat(s[::6], 6)[:L]; y[i:i + len(s)] += s[:len(y) - i]; i += L
    return pan(filt(y, "low", 9000) * env(d, .001, .03, .6), rng.uniform(-.4, .4))


def _riser(rng, d=2.0):
    k = np.linspace(0, 1, int(d * SR)); a = lambda k: k ** 2.4
    y = sweep(d, lambda k: 400 * 14 ** k, lambda k: 1.0, a, rng) * .8 + (tone(d, 110 * 4 ** (k ** 1.4)) + .5 * tone(d, 165 * 4 ** (k ** 1.4))) * a(k) * .35 * (1 + .5 * np.sin(2 * np.pi * np.cumsum(4 + 14 * k) / SR)); y[-int(.006 * SR):] *= np.linspace(1, 0, int(.006 * SR)); return pan(y, 0)


def _amb(rng, d, lo, hi, wob):
    y = filt(rng.standard_normal((int(d * SR), 2)), "band", [lo, hi]); m = np.interp(np.linspace(0, 1, len(y)), np.linspace(0, 1, int(d * wob) + 3), rng.uniform(.45, 1, int(d * wob) + 3)); return y * m[:, None] * np.minimum(1, np.minimum(T(d), d - T(d)) / .4)[:, None]


def _mix(*xs): n = min(map(len, xs)); return sum(x[:n] for x in xs)


SFX = {  # name: (what for, function(rng))
    "whoosh": ("a cut that moves, a card flying in", lambda r: _whoosh(.55, 350, 3200, .9, .55, r)), "whoosh-fast": ("whip pans, quick text", lambda r: _whoosh(.28, 700, 5200, .9, .5, r)),
    "whoosh-deep": ("big slow moves, titles", lambda r: _whoosh(1.0, 140, 1200, 1.0, .6, r, 1, .5)), "swish": ("small things sliding", lambda r: _whoosh(.2, 1800, 7500, .7, .45, r) * .8),
    "riser": ("two seconds of build before a reveal; end it exactly on the reveal", lambda r: _riser(r)), "riser-short": ("one second of build", lambda r: _riser(r, 1.0)),
    "reverse": ("sucks into a cut; end it on the cut", lambda r: room(filt(noise(1.1, r), "high", 2500) * env(1.1, .002, .05, 4), .6, .5)[:int(1.1 * SR)][::-1].copy()),
    "downer": ("energy falling away", lambda r: pan(sweep(1.1, lambda k: 4000 * .08 ** k, lambda k: 1.0, lambda k: np.minimum(1, k * 30) * (1 - k) ** 1.5, r), 0)),
    "impact": ("the reveal, the logo, the number landing", lambda r: room(_hit(r, 170, 38, 1.3, .7), .7, .3, 3500)), "hit": ("a tight punch on a cut", lambda r: room(_hit(r, 210, 55, .35, .8, 2.2), .2, .1)),
    "boom": ("deep and far away", lambda r: room(_hit(r, 95, 30, 2.0, .15, 1.3), 1.1, .5, 1400)), "slam": ("something heavy stops", lambda r: room(_hit(r, 260, 60, .4, 1.5, 3), .35, .3, 5000)),
    "pop": ("things appearing", lambda r: pan(_drop(420, 980, .09), 0)), "pop-low": ("bigger things appearing", lambda r: pan(_drop(210, 520, .13), 0)), "bubble": ("playful appearances", lambda r: pan(_drop(300, 1250, .12), 0)),
    "click": ("a button", lambda r: pan(filt(noise(.02, r), "band", [1500, 8000]) * env(.02, .0003, .006, 9) + .5 * modes(.02, [1900], [1], [.004]), 0)), "tap": ("a finger on glass", lambda r: pan(modes(.07, [340, 720], [1, .3], [.014, .008]) + .15 * filt(noise(.07, r), "high", 3000) * env(.07, .0004, .01, 14), 0)),
    "tick": ("counting, a list ticking off", lambda r: pan(modes(.05, [2600, 5100], [1, .5], [.007, .004]), 0)), "switch": ("on and off", lambda r: _seq([(filt(noise(.02, r), "band", [900, 6000]) * env(.02, .0003, .006, 9), 0), (filt(noise(.025, r), "band", [600, 4500]) * env(.025, .0003, .006, 8), .055, .8)], .1)),
    "ding": ("correct, done, a good result", lambda r: room(_bell(1318.5, 1.3), .4, .2)), "bell": ("attention", lambda r: room(_bell(880, 2.0), .6, .25)), "chime": ("soft arrival", lambda r: room(_seq([(_bell(f, 1.3, .7), i * .09, .7) for i, f in enumerate((1046.5, 1318.5, 1568))], 1.8), .6, .3)),
    "sparkle": ("magic, clean, new", lambda r: room(_seq([(pan(_bell(f, .7, .6), r.uniform(-.7, .7)), i * .045, r.uniform(.3, .8)) for i, f in enumerate(np.sort(r.choice([2093, 2349, 2637, 3136, 3520, 4186, 4699], 7)))], 1.2), .5, .35, 10000)),
    "success": ("they did it", lambda r: room(_seq([(_bell(f, 1.0, .5) + .3 * modes(1.0, [f / 2], [1], [.2]), i * .1, .8) for i, f in enumerate((784, 988, 1175, 1568))], 1.6), .5, .25)), "wrong": ("the wrong way, a cross", lambda r: _seq([(np.tanh(2 * tone(.16, 196)) * env(.16, .004, .03, 1.2), 0, .6), (np.tanh(2 * tone(.28, 155.6)) * env(.28, .004, .06, 1.6), .18, .6)], .5)),
    "message": ("a chat bubble", lambda r: _seq([(_drop(660, 700, .1), 0), (_drop(990, 1040, .16), .09)], .32)), "coin": ("price, saving, reward", lambda r: _seq([(np.sign(tone(.08, 987.8)) * .25 * env(.08, .001, .01, 1), 0), (np.sign(tone(.45, 1318.5)) * .25 * env(.45, .001, .1, 4), .075)], .55)),
    "cash": ("a sale", lambda r: room(_seq([(filt(noise(.05, r), "band", [700, 5000]) * env(.05, .0005, .01, 7), 0, .8), (_bell(2093, 1.0), .07, .7), (_bell(2637, 1.0), .1, .6)], 1.2), .3, .15)),
    "shutter": ("a photo, a freeze frame", lambda r: _seq([(filt(noise(.035, r), "band", [900, 7000]) * env(.035, .0004, .01, 7), 0), (filt(noise(.05, r), "band", [500, 5200]) * env(.05, .0006, .012, 7), .075, .85)], .16)), "type": ("a second of typing", lambda r: _type(r)), "page": ("paper, a page turning", lambda r: _paper(r)),
    "glitch": ("digital break-up", lambda r: _glitch(r)), "tape-stop": ("the music dies for a joke", lambda r: pan(np.tanh(1.5 * tone(.7, 220 * np.linspace(1, .03, int(.7 * SR)) ** 1.2)) * env(.7, .003, .1, .5), 0)),
    "drip": ("one drop", lambda r: room(_drop(620, 1500, .11), .5, .3)), "splash": ("something lands in liquid", lambda r: room(_mix(_bubbles(r, .5, 130, 350, 2200, lambda k: (1 - k)) * .7, pan(sweep(.65, lambda k: 2600 * .35 ** k, lambda k: 1.4, lambda k: np.minimum(1, k * 25) * (1 - k) ** 2.4, r), 0) * .3), .3, .2)),
    "pour": ("two seconds of pouring", lambda r: _mix(_bubbles(r, 2.0, 210, 320, 1500, lambda k: min(1, k * 6) * min(1, (1 - k) * 5)), pan(sweep(2.15, lambda k: 900 + 900 * k, lambda k: 1.1, lambda k: .1 * np.minimum(1, k * 8) * np.minimum(1, (1 - k) * 6), r), 0))),
    "fizz": ("two seconds of soda", lambda r: filt(_bubbles(r, 2.0, 900, 3200, 11000, lambda k: min(1, k * 8) * (1 - k) ** .7), "high", 2500)), "ice": ("cubes in a glass", lambda r: _ice(r)), "clink": ("one glass touch", lambda r: _ice(r, 1, .3)),
    "sizzle": ("two seconds of frying", lambda r: _mix(_amb(r, 2.0, 3500, 12000, 30) * .5, filt(_bubbles(r, 2.0, 160, 1500, 7000), "high", 1200) * .7)), "chop": ("a knife on a board", lambda r: room(_seq([(modes(.12, [190, 410, 830], [1, .6, .3], [.03, .02, .012]) + .5 * filt(noise(.12, r), "band", [1500, 7000]) * env(.12, .0004, .01, 22), 0)], .2), .15, .12)),
    "crunch": ("a bite", lambda r: pan(sum(np.roll(np.pad(filt(noise(.05, r), "band", [900, 6500]) * env(.05, .0005, .01, 7), (0, int(.3 * SR))), int((r.uniform(0, .2) if q else 0) * SR)) * r.uniform(.4, 1) for q in range(9)), 0)),
    "heartbeat": ("tension", lambda r: _seq([(_hit(r, 90, 45, .25, .02, 1.2), 0), (_hit(r, 80, 40, .25, .02, 1.2), .26, .75)], .8)), "clock": ("time running out, four ticks", lambda r: room(_seq([(modes(.06, [f, f * 2.4], [1, .4], [.009, .005]), i * .5, .8) for i, f in enumerate((2100, 1700, 2100, 1700))], 2.0), .2, .1)),
    "rain": ("four seconds of rain", lambda r: _mix(_amb(r, 4.0, 900, 9000, 3) * .5, filt(_bubbles(r, 4.0, 90, 1200, 5000), "high", 900) * .5)), "wind": ("four seconds of air", lambda r: _amb(r, 4.0, 120, 900, 1.5)), "roomtone": ("four quiet seconds to hide an edit", lambda r: _amb(r, 4.0, 80, 2500, 2)),
}
LEVEL = {"rain": -30, "wind": -30, "roomtone": -48, "fizz": -27, "sizzle": -26, "pour": -23}


def sfx(name, seed=1):
    if name not in SFX: M.fail(f"no effect called '{name}'. Try: {', '.join(SFX)}")
    y = np.asarray(SFX[name][1](np.random.default_rng(seed + sum(map(ord, name)))), "f8"); y = y if y.ndim == 2 else np.stack([y, y], 1); y = filt(y, "high", 28)
    on = np.abs(y).max(1); last = np.where(on > on.max() * .0012)[0][-1] + 1; y = y[:last]; n = min(len(y), 240); y[-n:] *= np.linspace(1, 0, n)[:, None]
    if name in LEVEL: y *= M.db(LEVEL[name]) / np.sqrt((y ** 2).mean())
    return (y / max(1e-9, np.abs(y).max()) * M.db(-3)) if name not in LEVEL else y


# ---------- music ----------
def drum(kind, rng, kit):
    if kind == "kick":
        d = .42 if kit != "808" else .75; k = T(d); f1, f0 = (47, 165) if kit != "808" else (43, 130); y = np.sin(2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-k * 42)) / SR) * np.exp(-k / (d * .28)); y[:240] += rng.standard_normal(240) * .25 * np.linspace(1, 0, 240); return np.tanh(1.7 * y) * .95
    if kind == "snare": y = filt(noise(.2, rng), "band", [1100, 9000]) * env(.2, .0008, .04, 6) * .75 + modes(.2, [188, 331], [.9, .5], [.045, .03]); return y * .8
    if kind == "clap":
        y = np.zeros(int(.28 * SR)); n = filt(noise(.28, rng), "band", [850, 5200])
        for o in (0, .011, .023): i = int(o * SR); y[i:] += n[:len(y) - i] * np.exp(-T(.28)[:len(y) - i] / .006) * .8
        return y + n * np.exp(-np.maximum(0, T(.28) - .03) / .05) * (T(.28) > .03) * .6
    if kind == "hat": return filt(noise(.06, rng), "high", 7200) * env(.06, .0004, .01, 8) * .5
    if kind == "open": return filt(noise(.3, rng), "high", 6800) * env(.3, .0006, .05, 4.5) * .45
    if kind == "shaker": return filt(noise(.09, rng), "band", [5200, 12000]) * np.sin(np.pi * T(.09) / .09) ** 1.5 * .4
    if kind == "rim": return modes(.06, [1720, 2450], [1, .5], [.01, .007]) * .6
    if kind == "snap": return filt(noise(.09, rng), "band", [1500, 6000]) * env(.09, .0005, .02, 9) * .8 + modes(.09, [1180], [.3], [.012])
    if kind == "crash": return filt(noise(1.9, rng), "high", 3600) * env(1.9, .001, .3, 5) * .5
    if kind == "tom": return _hit(rng, 150, 72, .5, .12, 1.3) * .9
    # Hand drums: a tuned skin rings at whole-number multiples, which is what makes a tabla sing.
    if kind == "na": return modes(.32, 294 * np.array([1, 2, 3, 4, 5]), [.25, .8, 1, .5, .3], [.05, .09, .1, .06, .04]) * .7 + filt(noise(.32, rng), "band", [1500, 6000]) * env(.32, .0004, .01, 40) * .3
    if kind == "tin": return modes(.55, 294 * np.array([1, 2, 3, 4]), [1, .75, .3, .12], [.2, .16, .09, .05]) * .6
    if kind == "ge": k = T(.55); return np.sin(2 * np.pi * np.cumsum(82 + 34 * np.exp(-((k - .13) / .07) ** 2)) / SR) * np.exp(-k / .17) * np.minimum(1, k * 400) * np.minimum(1, (.55 - k) / .08)
    if kind == "ka": return filt(noise(.05, rng), "band", [500, 3200]) * env(.05, .0004, .01, 9) * .7
    raise KeyError(kind)


# Patterns are 16 steps a bar. Letters are how hard: . none, 1-9.
STYLES = {
    "upbeat": dict(what="bright pop for launches, shops, apps", bpm=(108, 124), key=62, minor=False, prog=[0, 4, 5, 3], kit="pop", swing=0,
        drums={"kick": "9...3...9..4....", "clap": "....8.......8...", "hat": "4.6.4.6.4.6.4.6.", "shaker": "3232323232323232"}, fill="tom", bass=("bass", "9..6..7.9..6.4..", 33), chords=[("piano", "8..5..6...7..5..", 0, .8), ("strum", "7...5.6...6.5.6.", 25, .55)], pad=(48, .34), lead=(11, 12, .5), pump=.35),
    "warm": dict(what="honest, human: food, family, handmade", bpm=(84, 100), key=60, minor=False, prog=[0, 3, 5, 4], kit="soft", swing=.06,
        drums={"kick": "7.......6.......", "rim": "....5.......5...", "shaker": "3.4.3.4.3.4.3.4."}, fill=None, bass=("bass", "8.......6...4...", 32), chords=[("arp", "7.5.6.5.7.5.6.5.", 24, .9), ("piano", "6.......5.......", 0, .5)], pad=(48, .3), lead=(71, 0, .34), pump=0),
    "lofi": dict(what="relaxed, study, cafe, behind the scenes", bpm=(74, 86), key=57, minor=True, prog=[0, 5, 2, 6], kit="soft", swing=.17,
        drums={"kick": "8.....4.7.......", "snare": "....7.......7...", "hat": "4.5.4.5.4.5.4.53"}, fill=None, bass=("bass", "8.....5.7...4...", 33), chords=[("block7", "7.....4...5.....", 4, .9)], pad=(89, .22), lead=(11, 0, .3), pump=.15, dust=True, tone=(-4.4, -4.6, -5.6, -18, -30)),
    "tech": dict(what="clean and modern: software, gadgets, how-to", bpm=(100, 118), key=57, minor=True, prog=[0, 5, 2, 6], kit="electro", swing=0,
        drums={"kick": "9.......9.......", "clap": "....7.......7...", "hat": "..5...5...5...5.", "rim": "...3..3....3..3."}, fill=None, bass=("sub", "9.....6.9..6....", 38), chords=[("pluck", "7.45.6.47.45.6.4", 12, .75)], pad=(89, .42), lead=(None, 0, 0), pump=.45),
    "trap": dict(what="confident, street, fashion, sport", bpm=(68, 78), key=55, minor=True, prog=[0, 0, 5, 4], kit="808", swing=0, tone=(-3.0, -6.8, -6.5, -13.5, -20),
        drums={"kick": "9.....7...8.....", "clap": "....9.......9...", "hat": "6565656565657777"}, fill="roll", bass=("808", "9.....7...8.....", 38), chords=[("pluck", "7..5..6..5..6...", 11, .55)], pad=(50, .25), lead=(None, 0, 0), pump=.2),
    "cinematic": dict(what="scale and feeling: a story, a reveal", bpm=(72, 92), key=57, minor=True, prog=[0, 5, 2, 6], kit="epic", swing=0,
        drums={"tom": "8.....6...7.5...", "kick": "9.......7......."}, fill="tom", bass=("bass", "8.......8.......", 43), chords=[("arp", "6.5.6.5.6.5.6.5.", 0, .7), ("spic", "7676767676767676", 48, .4)], pad=(49, .6), lead=(60, 0, .4), pump=0, tone=(-4.4, -5.2, -5, -13.5, -23)),
    "playful": dict(what="light and funny: kids' things, pets, mistakes", bpm=(104, 126), key=65, minor=False, prog=[0, 5, 3, 4], kit="pop", swing=.08,
        drums={"kick": "7.......7.......", "snap": "....7.......7...", "shaker": "3.4.3.4.3.4.3.4."}, fill=None, bass=("bass", "8...5...7...5...", 32), chords=[("pluck", "7..5.6..7..5.6..", 45, .9), ("pluck", "..5...5...5...5.", 12, .55)], pad=(None, 0), lead=(12, 0, .5), pump=0),
    "desi": dict(what="festive Indian groove: food, festivals, local shops", bpm=(94, 112), key=62, minor=False, prog=[0, 0, 3, 4], kit="tabla", swing=.03,
        drums={"ge": "9.....5...6.....", "na": "..6.8...7.6.8.6.", "tin": "............6...", "ka": "...3..3......3.3", "clap": "....4.......5...", "shaker": "3.4.3.4.3.4.3.4."}, fill="tabla", bass=("bass", "8.....5.7.......", 32), chords=[("arp", "6.5.5.6.5.5.6.5.", 15, .6), ("strum", "5.....4...4.....", 25, .35)], pad=(None, 0), lead=(104, 0, .5), pump=0),
    "calm": dict(what="quiet trust: health, finance, teaching", bpm=(70, 84), key=60, minor=False, prog=[0, 5, 3, 4], kit="none", swing=0,
        drums={"shaker": "2...2...2...2..."}, fill=None, bass=("bass", "6...............", 32), chords=[("arp", "6..5..5...5..4..", 0, .9)], pad=(48, .45), lead=(11, 0, .22), pump=0, tone=(-6.5, -4.6, -4.4, -13.5, -23)),
    "tension": dict(what="the problem, before the answer", bpm=(80, 100), key=50, minor=True, prog=[0, 0, 5, 0], kit="epic", swing=0,
        drums={"kick": "9..5............", "rim": "....3.......3..."}, fill=None, bass=("sub", "9...............", 38), chords=[("spic", "7.6.6.6.7.6.6.6.", 48, .5)], pad=(91, .5), lead=(None, 0, 0), pump=0),
}
MAJ, MIN = [0, 2, 4, 5, 7, 9, 11], [0, 2, 3, 5, 7, 8, 10]


def degree(key, minor, d):
    s = MIN if minor else MAJ; return key + s[d % 7] + 12 * (d // 7)


def balance(x, target, most=8.0):
    """A gentle, smooth EQ that moves the tone of the whole mix towards a finished record's."""
    B = [(30, 120), (120, 400), (400, 2000), (2000, 6000), (6000, 16000)]; n = len(x); F = np.fft.rfft(x, axis=0); fr = np.fft.rfftfreq(n, 1 / SR)
    for _ in range(3):
        P = (np.abs(F) ** 2).sum(1); tot = P.sum(); g = [np.clip(t - 10 * np.log10(P[(fr >= a) & (fr < b)].sum() / tot + 1e-12), -most, most) for t, (a, b) in zip(target, B)]
        c = np.log2([60, 220, 900, 3500, 10000]); F = F * (10 ** (np.interp(np.log2(np.maximum(fr, 20)), c, g) / 20))[:, None]; most *= .5
    return np.fft.irfft(F, n, axis=0)


def pick_tempo(lo, hi, hits, length):
    """The tempo that puts the film's big moments on bar lines, or at least on beats."""
    best = None
    for b in np.arange(lo * .97, hi * 1.03, .1):
        beat = 60 / b; c = 0
        for h in hits + ([length] if not hits else []):
            bar = 4 * beat; e1 = abs(h / bar - round(h / bar)) * bar; e2 = abs(h / beat - round(h / beat)) * beat; c += min(e1, .04 + e2) + 4 * max(0, e2 - .045)
        c += abs(b - (lo + hi) / 2) / (hi - lo) * .012
        if best is None or c < best[0]: best = (c, b)
    return best[1]


def music(style, length, hits=(), seed=1, energy=None, end="ring", bpm=None):
    if style not in STYLES: M.fail(f"no style called '{style}'. Try: {', '.join(STYLES)}")
    S = STYLES[style]; rng = np.random.default_rng(seed); hits = sorted(h for h in hits if 0 < h < length); bpm = bpm or pick_tempo(*S["bpm"], list(hits), length); beat = 60 / bpm; bar = 4 * beat; st = beat / 4
    sf = M.model("instruments")
    if not sf: M.fail("the instrument bank could not be fetched here, so music can't be made. Use the app's own music library, or a track with a licence.")
    try: import tinysoundfont
    except ImportError: tinysoundfont = M.pip("tinysoundfont", "tinysoundfont", ["--no-deps"])
    nb = int(np.ceil((length + .02) / bar)); N = int((length + 3.0) * SR)
    last = max(1, int(np.floor((length - (1.2 if end == "ring" else .02)) / bar)))       # the bar that holds the final chord
    # Sections: thin, fuller, full. A hit starts a new one, on its bar line.
    marks = sorted({0, *[int(round(h / bar)) for h in hits]}) if hits else sorted({0, max(1, round(nb * .25)), max(2, round(nb * .55))} if nb > 3 else {0, 1} if nb > 1 else {0}); marks = [m for m in marks if m < max(1, last)] or [0]
    lv = energy or list(np.linspace(.42 if len(marks) > 1 else .9, 1.0, len(marks)))
    def level(b): i = max(k for k, m in enumerate(marks) if m <= b); return lv[min(i, len(lv) - 1)]
    layers = {}
    def play(name, prog, notes, ch=0):
        layers.setdefault(name, []).append((prog, notes))
    key, minor = S["key"], S["minor"]; prog = S["prog"]
    hum = lambda: rng.normal(0, .0045); sw = lambda s: S["swing"] * st * 2 if s % 4 == 2 else (S["swing"] * st if s % 2 else 0)
    def chord(b, seven=False): d = prog[b % len(prog)]; return [degree(key, minor, d + k) for k in ((0, 2, 4, 6) if seven else (0, 2, 4))], d
    def near(p, c): return min((p + o for o in (-24, -12, 0, 12)), key=lambda q: abs(q - c))
    ev = {}   # layer -> [(time, dur, pitch, vel)]
    add = lambda k, *n: ev.setdefault(k, []).append(n)
    # A small tune: one idea, repeated, with its answer changed. People remember repeats.
    pent = [0, 1, 2, 4, 5] if not minor else [0, 2, 3, 4, 6]; motif = [(int(s), int(rng.choice(pent))) for s in sorted(rng.choice([0, 2, 3, 4, 6, 8, 10, 11, 12], 5, replace=False))]
    for b in range(last):
        L = level(b); t0 = b * bar; ch, d = chord(b); fresh = b in marks
        bk, bp, bprog = S["bass"]
        if L > .5 or b % 2 == 0:
            for s, v in enumerate(bp):
                if v != ".":
                    r = near(ch[0], 38 if bk != "808" else 33); r = r + 7 if s == 12 and rng.random() < .25 and bk == "bass" else r; add(("bass", bk, bprog), t0 + s * st + sw(s) + hum(), st * (3.2 if bk == "bass" else 6), r, int(v) / 9 * (.7 + .3 * L))
        for ci, (ck, cp, cprog, cg) in enumerate(S["chords"]):
            if ci and L < .62: continue
            seven = ck == "block7"; notes = sorted(near(p, 64) for p in chord(b, seven)[0]); up = notes + [notes[0] + 12, notes[1] + 12]; n = 0
            for s, v in enumerate(cp):
                if v == ".": continue
                vel = int(v) / 9 * (.62 + .38 * L) * cg; t = t0 + s * st + sw(s) + hum()
                if ck in ("piano", "block7"):
                    for q in notes: add((ck, ck, cprog), t + rng.uniform(0, .012), st * (3.5 if ck == "piano" else 7), q, vel * rng.uniform(.85, 1))
                elif ck == "strum":
                    for i, q in enumerate(up if s % 4 == 0 else up[::-1][:4]): add((ck, ck, cprog), t + i * .011, st * 2.4, q - 12 if i == 0 and s % 4 == 0 else q, vel * (.95 - .08 * i))
                elif ck in ("arp", "pluck"): q = up[(n * 2 + (n // 4)) % len(up)] if ck == "arp" else up[[0, 2, 4, 1, 3][n % 5]]; add((ck + str(cprog), ck, cprog), t, st * (6 if ck == "arp" else 2), q + (12 if ck == "pluck" and cprog in (12, 11) else 0), vel * rng.uniform(.85, 1)); n += 1
                elif ck == "spic": add((ck, ck, cprog), t, st * .7, near(ch[0], 48) if s % 4 else near(ch[0], 48) + 12, vel); add((ck, ck, cprog), t, st * .7, near(ch[2], 60), vel * .7)
        if S["pad"][0] is not None and L > .5:
            for q in sorted(near(p, 60) for p in ch): add(("pad", "pad", S["pad"][0]), t0, bar * 1.04, q, S["pad"][1] * (.6 + .4 * L))
        if S["lead"][0] is not None and L > .8 and b >= marks[-1]:
            for i, (s, deg) in enumerate(motif):
                if (b - marks[-1]) % 4 == 3 and i > 2: deg = [4, 2, 0][min(2, i - 3)]
                p = near(degree(key, minor, deg if s % 4 else [0, 2, 4][deg % 3] + d), 74) + S["lead"][1]; add(("lead", "lead", S["lead"][0]), t0 + s * st + sw(s) + hum(), st * 2.6, p, S["lead"][2] * rng.uniform(.85, 1))
        for k, pt in S["drums"].items():
            if L < .55 and k not in ("shaker", "hat", "rim", "ge") and not (b >= marks[1] - 1 if len(marks) > 1 else True): continue
            if b == marks[-1] - 1 and len(marks) > 1 and S["fill"] and k in ("kick", "clap", "snare"): pt = pt[:12] + "...."   # breathe before the lift
            for s, v in enumerate(pt):
                if v != ".": add(("drum", k), t0 + s * st + sw(s) + hum() * .6, 0, 0, int(v) / 9 * (.7 + .3 * L) * rng.uniform(.88, 1.04))
        if S["fill"] and b + 1 in marks[1:]:
            for i in range(4): add(("drum", {"tabla": "na", "roll": "hat"}.get(S["fill"], S["fill"])), t0 + (12 + i) * st, 0, 0, .5 + i * .14)
        if fresh and b and L > .8 and S["kit"] not in ("none", "soft", "tabla"): add(("drum", "crash"), t0, 0, 0, .45)
    te = last * bar
    if te > length - .5:                                                    # a very short piece: come home on a beat inside it
        te = max(beat, np.floor((length - .6) / beat) * beat)
        for k in ev: ev[k] = [n for n in ev[k] if n[0] < te - .02]
    ch = [degree(key, minor, k) for k in (0, 2, 4)]; fin = {k: v for k, v in ev.items() if k[0] != "drum"}   # the last chord comes home
    for k in fin:
        if k[1] in ("piano", "block7", "strum", "arp", "pad") or k[1] == "pluck":
            for i, p in enumerate(ch): add(k, te + i * .012, 2.2 if end == "ring" else .3, near(p, 62), .62)
    if any(k[0] == "bass" for k in ev): k = next(k for k in ev if k[0] == "bass"); add(k, te, 1.8 if end == "ring" else .3, near(ch[0], 38), .8)
    if S["kit"] not in ("none",): add(("drum", next(iter(S["drums"]))), te, 0, 0, .9)
    # ---- render each layer, then mix like a small record ----
    mix = np.zeros((N, 2)); kicks = [e[0] for k in (("drum", "kick"),) for e in ev.get(k, [])]
    duck = np.ones(N)
    if S["pump"]:
        for t in kicks:
            i = max(0, int(t * SR)); n = min(int(.28 * SR), len(duck) - i)
            if n > 0: duck[i:i + n] = np.minimum(duck[i:i + n], 1 - S["pump"] * np.exp(-np.arange(n) / (.09 * SR)))
    GAIN = {"bass": .62, "808": .62, "sub": .6, "piano": .5, "block7": .52, "strum": .42, "arp": .55, "pluck": .55, "spic": .5, "pad": .5, "lead": .5}
    PAN = {"piano": -.12, "strum": .38, "arp": -.28, "pluck": .24, "spic": -.2, "lead": .1}
    synth = tinysoundfont.Synth(samplerate=SR); sid = synth.sfload(str(sf))
    for k, notes in ev.items():
        if k[0] == "drum":
            y = np.zeros((N, 2)); g = {"kick": .82, "snare": .5, "clap": .46, "hat": .3, "open": .3, "shaker": .26, "rim": .34, "snap": .42, "crash": .3, "tom": .62, "na": .5, "tin": .42, "ge": .8, "ka": .34}[k[1]]; p = {"hat": .22, "shaker": -.3, "rim": .3, "na": .12, "tom": -.1}.get(k[1], 0)
            takes = [pan(drum(k[1], np.random.default_rng(seed * 7 + j), S["kit"]), p) for j in range(3)]
            for j, (t, _, _, v) in enumerate(notes): put(y, takes[j % 3], t, v * g)
            mix += room(y, .3 if S["kit"] != "epic" else 1.0, .05 if k[1] in ("kick", "ge") else (.12 if S["kit"] != "epic" else .4))[:N]; continue
        kind, pr = k[1], k[2]
        if kind in ("808", "sub"):
            y = np.zeros((N, 2))
            for t, dur, p, v in notes: d = dur + .25; f = 440 * 2 ** ((p - 69) / 12); s = np.tanh(1.8 * (tone(d, f) + .18 * tone(d, 2 * f))) * np.minimum(1, T(d) / .006) * np.exp(-T(d) / (.9 if kind == "808" else 1.6)) * np.minimum(1, (d - T(d)) / .08); put(y, s, t, v)
            y = filt(y, "low", 900)
        else:
            synth.program_select(0, sid, 0, pr); acts = sorted([(t, 1, p, v) for t, _, p, v in notes] + [(t + dur, 0, p, 0) for t, dur, p, v in notes], key=lambda a: (a[0], a[1])); buf, pos = [], 0
            for t, on, p, v in acts:
                i = min(N, max(pos, int(t * SR)))
                if i > pos: buf.append(np.frombuffer(bytes(synth.generate(i - pos)), "<f4").reshape(-1, 2).copy()); pos = i
                synth.noteon(0, int(p), int(np.clip(v * 122, 8, 124))) if on else synth.noteoff(0, int(p))
            if N > pos: buf.append(np.frombuffer(bytes(synth.generate(N - pos)), "<f4").reshape(-1, 2).copy())
            synth.sounds_off() if hasattr(synth, "sounds_off") else synth.notes_off(); synth.generate(SR // 4); y = np.concatenate(buf)[:N].astype("f8")
            y = filt(y, "low", 700) if kind == "bass" and S["kit"] in ("electro",) else y
        if kind != "bass" and kind not in ("808", "sub"): y = filt(y, "high", 140 if kind != "pad" else 190)
        r = np.sqrt((y[np.abs(y).max(1) > 1e-4] ** 2).mean()) if np.abs(y).max() > 1e-4 else 1; vmean = np.mean([n[3] for n in notes]); y = y / r * .11 * GAIN.get(kind, .5) * (.5 + vmean)
        p = PAN.get(kind, 0); y = y * np.array([1 - max(0, p) * .7, 1 + min(0, p) * .7]); y = y * (duck[:, None] if kind not in ("lead",) else 1)
        mix += (y if kind in ("bass", "808", "sub") else room(y, .7 if S["kit"] in ("epic", "none") else .45, .22 if kind != "pad" else .3)[:N]) * 1.9
    if S.get("dust"): r = np.random.default_rng(5); c = np.zeros(N); c[r.integers(0, N, int(length * 9))] = r.uniform(-.05, .05, int(length * 9)); mix += pan(filt(c, "band", [1200, 7000]) + filt(r.standard_normal(N), "band", [300, 4000]) * .0016, 0); mix = filt(mix, "low", 9500)
    mix = filt(mix, "high", 30); n = int(length * SR); mix = balance(mix[:n], S.get("tone", (-4.6, -5.4, -5.2, -12.5, -20)))
    q = int((.9 if end == "ring" else .04 if end == "cut" else min(2.5, length / 4)) * SR); mix[-q:] *= (np.cos(np.linspace(0, np.pi / 2, q)) ** 1.4)[:, None]
    mix = np.tanh(mix / (np.sqrt((mix ** 2).mean()) * 5.2) * 1.05); 
    for _ in range(3):
        L = M.loudness(mix.astype("f4"))
        if abs(L["lufs"] + 16) < .2 and L["peak"] < -1: break
        mix = M.limit(mix * M.db(-16 - L["lufs"]), .82).astype("f8")
    beats = [round(float(i * beat), 3) for i in range(int(length / beat) + 1)]
    return mix, {"style": style, "bpm": round(float(bpm), 2), "beat": round(float(beat), 4), "bars": [round(float(i * bar), 3) for i in range(int(length / bar) + 1)], "beats": beats, "lifts": [round(float(m * bar), 3) for m in marks], "final_chord": round(float(te), 3), "length": length,
                 "hits_missed_by_ms": {str(h): round(min(abs(h - b) for b in beats) * 1000) for h in hits}}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = a.add_subparsers(dest="cmd", required=True)
    m = s.add_parser("music"); m.add_argument("--style", default="upbeat"); m.add_argument("--length", type=float, required=True); m.add_argument("--hits", default=""); m.add_argument("--seed", type=int, default=1, help="another number gives another tune"); m.add_argument("--bpm", type=float); m.add_argument("--end", choices=["ring", "cut", "fade"], default="ring"); m.add_argument("--out", default="music.wav")
    f = s.add_parser("sfx"); f.add_argument("names", nargs="+"); f.add_argument("--seed", type=int, default=1); f.add_argument("--out", default="sfx"); s.add_parser("list"); a = a.parse_args()
    if a.cmd == "list":
        print("Music styles:"); [print(f"  {k:10s} {v['what']}  ({v['bpm'][0]}-{v['bpm'][1]} bpm)") for k, v in STYLES.items()]; print("Sound effects:"); [print(f"  {k:12s} {v[0]}") for k, v in SFX.items()]; return
    if a.cmd == "sfx":
        for n in SFX if a.names == ["all"] else a.names: y = sfx(n, a.seed); M.save(Path(a.out) / f"{n}.wav", y); print(f"{Path(a.out) / n}.wav  {len(y) / SR:.2f} s")
        return
    y, info = music(a.style, a.length, [float(h) for h in a.hits.split(",") if h], a.seed, end=a.end, bpm=a.bpm); M.save(a.out, y); Path(a.out).with_suffix(".beats.json").write_text(json.dumps(info), encoding="utf-8")
    print(f"{a.out}: {a.length:g} s, {a.style}, {info['bpm']} bpm. Lifts at {info['lifts']} s, last chord at {info['final_chord']} s." + (f" Your moments miss the beat by {info['hits_missed_by_ms']} ms." if info["hits_missed_by_ms"] else ""))


if __name__ == "__main__":
    main()
