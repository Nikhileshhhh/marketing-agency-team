"""Shared helpers for sound and picture: finding ffmpeg, fetching open models once, reading and writing audio."""
import hashlib, io, json, os, re, shutil, subprocess, sys, tarfile, tempfile, urllib.request
from pathlib import Path

for _s in (sys.stdout, sys.stderr):      # a Windows pipe uses an old code page that has no ₹ and no Hindi
    if hasattr(_s, "reconfigure"): _s.reconfigure(encoding="utf-8", errors="replace")
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")      # its own "WARN" lines look like our findings

SR = 48000
CACHE = Path(os.environ.get("MARKETING_TEAM_CACHE", Path.home() / ".cache" / "marketing-agency-team"))
_GH = "https://github.com/"
# name: (url, file to look for, sha256 of that file, size, what it is, licence)
MODELS = {
    "voice": (_GH + "k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2", "kokoro-multi-lang-v1_0/model.onnx", "b40f62b166ac8164b0627ef48a0b358eda0985e272fb03ef5252e7206305da11", "350 MB", "Kokoro v1.0 voices", "Apache 2.0"),
    "listen": (_GH + "k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet_tdt_ctc_110m-en-36000-int8.tar.bz2", "sherpa-onnx-nemo-parakeet_tdt_ctc_110m-en-36000-int8/model.int8.onnx", "9177a9146cf32ee0cc8152276ef95116f312018d316be37ccf57f7efea81fc1a", "105 MB", "NVIDIA Parakeet 110M English speech reader", "CC BY 4.0"),
    "clean": (_GH + "k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/gtcrn_simple.onnx", "gtcrn_simple.onnx", "e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534", "1 MB", "GTCRN voice cleaner", "MIT"),
    "cutout": (_GH + "danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx", "isnet-general-use.onnx", "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a", "180 MB", "IS-Net background cut-out", "Apache 2.0"),
    "heal": ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/inpainting_lama/inpainting_lama_2025jan.onnx", "lama.onnx", "7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2", "93 MB", "LaMa object removal", "Apache 2.0"),
    "faces": ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx", "yunet.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", "1 MB", "YuNet face finder", "MIT"),
    "instruments": ("https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2", "gu/GeneralUser-GS.sf2", "9575028c7a1f589f5770fccc8cff2734566af40cd26ed836944e9a5152688cfe", "32 MB", "GeneralUser GS instruments", "free for any music, commercial included"),
}


NEEDS = [("numpy", "numpy"), ("scipy", "scipy"), ("cv2", "opencv-python-headless"), ("PIL", "pillow")]


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def pip(mod, pkg, extra=()):
    """Import a package, installing it once if this Python allows it."""
    try:
        return __import__(mod)
    except ImportError:
        pass
    print(f"Installing {pkg} (once)...", file=sys.stderr)
    for flags in ([], ["--break-system-packages"]):
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *flags, *extra, pkg], capture_output=True, text=True)
        if r.returncode == 0:
            import importlib
            importlib.invalidate_caches()
            return __import__(mod)
    fail(f"could not install {pkg}. Run: pip install {pkg}\n{r.stderr[-300:]}")


np = pip("numpy", "numpy")


def model(name, quiet=False):
    """Path to an open model, downloading it the first time. Returns None if it can't be reached."""
    url, rel, sha, size, what, lic = MODELS[name]
    dst = CACHE / rel
    if dst.exists() and dst.stat().st_size > 1000:
        return dst
    if os.environ.get("MARKETING_TEAM_OFFLINE"):
        if not quiet: print(f"Not fetching {what} ({size}): MARKETING_TEAM_OFFLINE is set.", file=sys.stderr)
        return None
    print(f"Fetching {what} ({size}, {lic}), once...", file=sys.stderr)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / (Path(url).name + ".part")
    try:
        ok = False
        if shutil.which("curl"):
            ok = subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", str(tmp), url]).returncode == 0
        if not ok:
            with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
        if sha and not url.endswith(".tar.bz2") and hashlib.sha256(tmp.read_bytes()).hexdigest() != sha:
            tmp.unlink(); raise ValueError("the file did not match its expected fingerprint")
        if url.endswith(".tar.bz2"):
            with tarfile.open(tmp) as t:
                try: t.extractall(CACHE, filter="data")
                except TypeError: t.extractall(CACHE)      # an older Python; the archive's fingerprint is checked below
            tmp.unlink()
            if sha and hashlib.sha256(dst.read_bytes()).hexdigest() != sha:
                shutil.rmtree(dst.parent); raise ValueError("the file did not match its expected fingerprint")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True); tmp.replace(dst)
        return dst
    except Exception as e:
        if not quiet:
            print(f"Could not fetch {what}: {e}\n  This workspace may block {url.split('/')[2]}. On a paid personal plan, allow it in Settings > Capabilities;\n"
                  f"  or download it yourself from {url}\n  and put it at {dst}", file=sys.stderr)
        return None


def imread(path, flags=1):
    """cv2.imread, for any file name. On Windows OpenCV can't open a path with Hindi or an accent in it, and doesn't say so."""
    import cv2
    try: return cv2.imdecode(np.fromfile(str(path), "u1"), flags)
    except (OSError, cv2.error): return None


def imwrite(path, im):
    import cv2
    ok, b = cv2.imencode(Path(path).suffix or ".png", im)
    if not ok: fail(f"{path} could not be written")
    Path(path).write_bytes(b.tobytes()); return True


def read_json(path_or_text, is_text=False):
    try: return json.loads(path_or_text if is_text else Path(path_or_text).read_text(encoding="utf-8"))
    except json.JSONDecodeError as e: fail(f"{'the steps' if is_text else path_or_text} can't be read as JSON: {e.msg.lower()} at line {e.lineno}, character {e.colno}. A missing comma, quote or bracket is the usual cause")
    except OSError: fail(f"{path_or_text} can't be opened")


def ff(*args, inp=None, ok=False):
    if not shutil.which("ffmpeg"):
        fail("ffmpeg is missing. macOS: brew install ffmpeg. Windows: winget install ffmpeg. Linux: apt install ffmpeg.")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin" if inp is None else "-y", "-y", *map(str, args)], input=inp, capture_output=True)
    if r.returncode and not ok:
        fail("ffmpeg: " + r.stderr.decode(errors="replace")[-700:])
    return r


_filters = None
def has_filter(name):
    global _filters
    if _filters is None: _filters = set(re.findall(r"^ [T.][S.][C.]? +(\w+)", subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout, re.M))
    return name in _filters


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        fail(f"can't read {path}: {r.stderr.strip()[-200:]}")
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    d = {"path": str(path), "duration": float(j["format"].get("duration") or 0), "audio": bool(a), "size_mb": round(int(j["format"].get("size", 0)) / 1e6, 2)}
    if v:
        n, m = (v.get("avg_frame_rate") or "0/1").split("/")
        fps = float(n) / float(m) if float(m) else 0
        n, m = (v.get("r_frame_rate") or "0/1").split("/")
        rfps = float(n) / float(m) if float(m) else fps
        rot = 0
        for sd in v.get("side_data_list", []):
            rot = int(float(sd.get("rotation", rot) or 0))
        w, h = int(v["width"]), int(v["height"])
        if abs(rot) % 180 == 90:
            w, h = h, w
        d.update(w=w, h=h, fps=round(fps or rfps, 3), rotation=rot, vfr=bool(fps and rfps and abs(fps - rfps) / rfps > 0.02), codec=v.get("codec_name"), pix=v.get("pix_fmt"),
                 tagged=v.get("color_space") not in (None, "unknown"), hdr=v.get("color_transfer") in ("arib-std-b67", "smpte2084"), v_duration=float(v.get("duration") or d["duration"]), frames=int(v.get("nb_frames") or 0))
    if a:
        d.update(a_rate=int(a.get("sample_rate", 0)), a_ch=a.get("channels"), a_duration=float(a.get("duration") or d["duration"]))
    return d


HDR_FIX = "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:param=0.7:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"


def load(path, sr=SR, ch=2, start=None, dur=None):
    """Audio of any file as float32 [samples, channels]."""
    a = []
    if start is not None: a += ["-ss", f"{max(0, start):.4f}"]
    a += ["-i", path]
    if dur is not None: a += ["-t", f"{dur:.4f}"]
    r = ff(*a, "-vn", "-ac", ch, "-ar", sr, "-f", "f32le", "-", ok=True)
    x = np.frombuffer(r.stdout, dtype="<f4").copy()
    return x.reshape(-1, ch) if x.size else np.zeros((0, ch), "f4")


def save(path, x, sr=SR):
    x = np.asarray(x, dtype="<f4")
    if x.ndim == 1: x = x[:, None]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    enc = ["-c:a", "pcm_s24le"] if str(path).lower().endswith(".wav") else ["-b:a", "256k"]
    ff("-f", "f32le", "-ar", sr, "-ac", x.shape[1], "-i", "-", *enc, path, inp=x.tobytes())


def loudness(path_or_x, sr=SR):
    """Integrated loudness (LUFS), true peak (dBTP), loudness range."""
    import re
    if isinstance(path_or_x, np.ndarray):
        x = np.asarray(path_or_x, "<f4"); x = x[:, None] if x.ndim == 1 else x
        r = ff("-f", "f32le", "-ar", sr, "-ac", x.shape[1], "-i", "-", "-af", "ebur128=peak=true", "-f", "null", "-", inp=x.tobytes(), ok=True)
    else:
        r = ff("-i", path_or_x, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-", ok=True)
    s = r.stderr.decode(errors="replace").rsplit("Summary:", 1)[-1]
    g = lambda p: float(m.group(1)) if (m := re.search(p, s)) else -99.0
    return {"lufs": g(r"I:\s+(-?[\d.]+) LUFS"), "peak": g(r"Peak:\s+(-?[\d.]+) dBFS"), "range": g(r"LRA:\s+(-?[\d.]+) LU")}


_lim = None
def limit(x, ceiling=.8):
    """Hold the peaks down, measured between the samples too, without changing the rest."""
    global _lim
    if _lim is None: _lim = ":latency=1" if not ff("-f", "lavfi", "-i", "anullsrc=d=0.1", "-af", "alimiter=latency=1", "-f", "null", "-", ok=True).returncode else ""     # older ffmpeg hasn't this option
    x = np.asarray(x, "<f4"); n = len(x); r = ff("-f", "f32le", "-ar", SR, "-ac", 2, "-i", "-", "-af", f"aresample=192000,alimiter=limit={ceiling}:attack=4:release=60:level=disabled{_lim},aresample={SR}", "-ac", 2, "-f", "f32le", "-", inp=x.tobytes()).stdout; y = np.frombuffer(r, "<f4").reshape(-1, 2).copy(); return y[:n] if len(y) >= n else np.pad(y, ((0, n - len(y)), (0, 0)))


def db(v): return 10 ** (v / 20)


_ear = None


def listen(x, sr):
    """English speech to words with times: [{'w','a','b'}]. None if the speech reader isn't available."""
    global _ear
    p = model("listen")
    if not p: return None
    if _ear is None:
        so = pip("sherpa_onnx", "sherpa-onnx")
        _ear = so.OfflineRecognizer.from_nemo_ctc(model=str(p), tokens=str(p.parent / "tokens.txt"), num_threads=max(1, (os.cpu_count() or 2)))
    if x.ndim > 1: x = x.mean(1)
    if sr != 16000:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(int(sr), 16000); x = resample_poly(x, 16000 // g, int(sr) // g)
    x = np.asarray(x, "f4"); out, step = [], 16000 * 24
    # Long audio is read in pieces, split at the quietest point so no word is cut.
    a = 0
    while a < len(x):
        b = min(len(x), a + step)
        if b < len(x):
            w = x[b - 16000 * 5:b]; e = np.convolve(np.abs(w), np.ones(3200) / 3200, "same"); b = b - len(w) + int(e.argmin())
        seg = x[a:b]
        if len(seg) > 1600 and np.abs(seg).max() > 1e-3:
            s = _ear.create_stream(); s.accept_waveform(16000, np.concatenate([seg, np.zeros(4000, "f4")])); _ear.decode_stream(s)
            for tok, t in zip(s.result.tokens, s.result.timestamps):
                t = t + a / 16000; piece = tok.replace("\u2581", " ")
                if piece.startswith(" ") or not out: out.append({"w": piece.strip(), "a": t, "b": t + 0.12})
                else: out[-1]["w"] += piece; out[-1]["b"] = t + 0.12
        a = b
    out = [o for o in out if o["w"].strip(" .,?!")]
    for i, o in enumerate(out):
        nx = out[i + 1]["a"] if i + 1 < len(out) else o["b"] + 0.25
        o["b"] = round(min(nx, o["b"] + 0.18), 3); o["a"] = round(max(0, o["a"] - 0.04), 3)
    return out
