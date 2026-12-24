"""Finding what matters in a picture: faces first, then whatever stands out or moves."""
import _media as M
import numpy as np
cv2 = M.pip("cv2", "opencv-python-headless")
_f = {}


def faces(bgr, min_score=.7):
    p = M.model("faces", quiet=True)
    if not p: return []
    h, w = bgr.shape[:2]; k = min(1, 640 / max(h, w)); im = cv2.resize(bgr, None, fx=k, fy=k) if k < 1 else bgr; s = (im.shape[1], im.shape[0])
    if s not in _f: _f[s] = cv2.FaceDetectorYN.create(str(p), "", s, min_score, .3, 50)
    _, r = _f[s].detect(im); return [] if r is None else [(float(v[0] / k), float(v[1] / k), float(v[2] / k), float(v[3] / k), float(v[-1])) for v in r]


def standout(bgr, prev=None):
    """Map of what the eye goes to: contrast with the surroundings in brightness and colour, plus movement."""
    im = cv2.resize(bgr, (96, max(8, round(96 * bgr.shape[0] / bgr.shape[1])))); L = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype("f4"); s = np.zeros(L.shape[:2], "f4")
    for a, b in ((1.2, 9), (2.5, 18)): s += np.sqrt(((cv2.GaussianBlur(L, (0, 0), a) - cv2.GaussianBlur(L, (0, 0), b)) ** 2 * np.array([.5, 1.4, 1.4], "f4")).sum(2))
    if prev is not None: q = cv2.resize(prev, (im.shape[1], im.shape[0])); d = cv2.GaussianBlur(np.abs(im.astype("f4") - q.astype("f4")).mean(2), (0, 0), 2); s = s / (s.max() + 1e-6) + 1.6 * d / max(8, d.max())
    h, w = s.shape; y, x = np.mgrid[0:h, 0:w]; s = s * np.exp(-(((x / w - .5) / .62) ** 2 + ((y / h - .5) / .62) ** 2)); s = np.maximum(0, s - np.percentile(s, 72)); return s / (s.sum() + 1e-9)


def subject(bgr, prev=None):
    """Centre of interest as (x, y, why), 0..1."""
    h, w = bgr.shape[:2]; f = faces(bgr)
    if f: a = np.array([v[2] * v[3] for v in f]); a = a / a.sum(); return float(sum(k * (v[0] + v[2] / 2) for k, v in zip(a, f)) / w), float(sum(k * (v[1] + v[3] * .62) for k, v in zip(a, f)) / h), "face"
    s = standout(bgr, prev); y, x = np.mgrid[0:s.shape[0], 0:s.shape[1]]; return float((s * x).sum() / s.shape[1] + .5 / s.shape[1]), float((s * y).sum() / s.shape[0] + .5 / s.shape[0]), "standout"


def places(bgr, prev=None, usual=None):
    """The few spots worth looking at in one frame: (x, y, weight, is it a face)."""
    h, w = bgr.shape[:2]; f = faces(bgr)
    if f: m = max(v[2] * v[3] for v in f); return [((v[0] + v[2] / 2) / w, (v[1] + v[3] * .62) / h, 2.2 * (v[2] * v[3] / m) ** .5, True) for v in f if v[2] * v[3] > .2 * m]
    s = standout(bgr, prev); H, W = s.shape
    if usual is not None: d = cv2.resize(np.abs(bgr.astype("f4") - usual).max(2), (W, H), interpolation=cv2.INTER_AREA); s = s / (s.max() + 1e-9) * (.35 + np.clip(d / 40, 0, 1.6))
    b = cv2.GaussianBlur(s.astype("f4"), (0, 0), 5); out = []; top = b.max() + 1e-9
    for _ in range(3):
        y, x = np.unravel_index(int(b.argmax()), b.shape); v = b[y, x] / top
        if v < .35: break
        y0, y1, x0, x1 = max(0, y - 13), y + 14, max(0, x - 13), x + 14; q = s[y0:y1, x0:x1]; yy, xx = np.mgrid[y0:y0 + q.shape[0], x0:x0 + q.shape[1]]; t = q.sum() + 1e-9; out.append((float((q * xx).sum() / t + .5) / W, float((q * yy).sum() / t + .5) / H, float(v), False)); b[y0:y1, x0:x1] = 0
    return out or [(.5, .5, .1, False)]


def follow(F, fps, view=.35):
    """One steady path through a shot that keeps the same subject in view. F: small frames; view: how much of the width the crop shows."""
    step = max(1, round(fps / 8)); I = list(range(0, len(F), step)); usual = np.median(F[::max(1, len(F) // 24)], 0).astype("f4") if len(F) > 5 else None; P = [places(F[i], F[i - step] if i else None, usual) for i in I]; cost = [[-p[2] - .5 * p[2] * max(0, .5 - abs(p[0] - .5)) for p in P[0]]]; back = []
    for a, b in zip(P, P[1:]):                               # stay with one subject unless another is clearly better
        c, k = [], []
        for q in b: z = [cost[-1][i] + min(2.5, 9 * max(0, abs(q[0] - p[0]) - .05) + 3 * abs(q[1] - p[1])) for i, p in enumerate(a)]; j = int(np.argmin(z)); c.append(z[j] - q[2] - .5 * q[2] * max(0, .5 - abs(q[0] - .5))); k.append(j)
        cost.append(c); back.append(k)
    j = int(np.argmin(cost[-1])); path = [j]
    for k in back[::-1]: j = k[j]; path.append(j)
    q = [p[j] for p, j in zip(P, path[::-1])]; xy = np.array([z[:2] for z in q]); t = np.array(I) / fps; why = "face" if np.mean([z[3] for z in q]) > .5 else "subject"
    if len(xy) > 2:
        S = .28; W = np.exp(-.5 * ((t[:, None] - t[None]) / S) ** 2); W /= W.sum(1, keepdims=True); m = np.median(xy, 0)
        for d, room in ((0, .16 * view), (1, .1)):
            if np.ptp(np.percentile(xy[:, d], [8, 92])) < 2 * room: xy[:, d] = m[d]            # hold still unless the subject would leave the middle of the frame
            else: A = np.stack([np.ones_like(t), t], 1); f = A @ np.linalg.lstsq(A, xy[:, d], rcond=None)[0]; sm = W @ xy[:, d]; xy[:, d] = f if np.abs(xy[:, d] - f).max() < .22 * view else f + W @ (xy[:, d] - f)     # a straight, even move if that will do
    return [[float(a), float(x), float(y)] for a, (x, y) in zip(t, xy)], why


def sharpness(bgr):
    g = cv2.cvtColor(cv2.resize(bgr, (480, max(8, round(480 * bgr.shape[0] / bgr.shape[1]))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype("f4"); e = cv2.Laplacian(g, cv2.CV_32F); return float(np.percentile(np.abs(e), 97))
