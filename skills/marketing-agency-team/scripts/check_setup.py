#!/usr/bin/env python3
"""See what works on this computer, and fetch what's missing. Needs only plain Python.

  python check_setup.py                 what's ready, what isn't, and what that means
  python check_setup.py --fetch         install the missing packages and download the open models (about 760 MB, once)
  python check_setup.py --fetch voice listen     only some of them
"""
import argparse, importlib.util, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M
PACK = M.NEEDS + [("playwright", "playwright"), ("onnxruntime", "onnxruntime"), ("sherpa_onnx", "sherpa-onnx"), ("num2words", "num2words"), ("espeakng_loader", "espeakng-loader"), ("phonemizer", "phonemizer-fork"), ("tinysoundfont", "tinysoundfont"), ("soundfile", "soundfile")]
WITHOUT = {"voice": "no voice-over from a script (a phone recording still works)", "listen": "words can't be checked, captions need typing, pauses can't be cut", "clean": "noisy voices are only filtered lightly", "cutout": "no cut-outs or new backgrounds", "heal": "removing things leaves smudges", "faces": "crops won't look for faces", "instruments": "no made-up music (sound effects still work)"}
FILT = {"lut3d": "colour", "vidstabdetect": "stabilising", "rubberband": "clean speed changes for sound", "zscale": "phone HDR video", "loudnorm": "loudness", "afftdn": "hiss removal", "deesser": "voice polish"}
has = lambda m: importlib.util.find_spec(m) is not None


def browser():
    if not has("playwright"): return False
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(Path(__file__).parent)!r})\nfrom playwright.sync_api import sync_playwright as p\nimport _studio as S\nwith p() as q: b, g = S.open_browser(q, 100, 100); b.close()"], capture_output=True, text=True); return r.returncode == 0


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--fetch", nargs="*", metavar="MODEL"); a = a.parse_args(); get = a.fetch is not None; want = a.fetch or list(M.MODELS); bad = 0
    if sys.version_info < (3, 9): print(f"  NO   Python {sys.version.split()[0]} is too old; 3.10 or newer is best"); sys.exit(1)
    for x in want:
        if x not in M.MODELS: M.fail(f"no model called {x}. Try: {', '.join(M.MODELS)}")
    print("Programs"); ok = shutil.which("ffmpeg") and shutil.which("ffprobe"); print(f"  {'yes' if ok else 'NO '}  ffmpeg" + ("" if ok else ": no video or sound work. macOS: brew install ffmpeg. Windows: winget install ffmpeg. Linux: apt install ffmpeg")); bad += not ok
    if ok: miss = [w for f, w in FILT.items() if not M.has_filter(f)]; print(f"  {'yes' if not miss else 'part'}  its filters" + (f": missing {', '.join(miss)}" if miss else ""))
    print("Python packages")
    for m, p in PACK:
        if not has(m) and get:
            try: M.pip(m, p, ["--no-deps"] if m == "tinysoundfont" else ())
            except SystemExit: pass
            importlib.invalidate_caches()
        if not has(m): print(f"  NO   {p}   (pip install {'--no-deps ' if m == 'tinysoundfont' else ''}{p})"); bad += 1
    print(f"  {sum(has(m) for m, _ in PACK)} of {len(PACK)} ready"); b = browser()
    if not b and get and has("playwright"): subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], capture_output=True); b = browser()
    print(f"  {'yes' if b else 'NO '}  a browser for drawing designs, captions and titles" + ("" if b else "   (python -m playwright install chromium)")); bad += not b
    print("Open models")
    for k, v in M.MODELS.items():
        p = M.CACHE / v[1]; here = p.exists() and p.stat().st_size > 1000
        if not here and get and k in want: here = bool(M.model(k))
        print(f"  {'yes' if here else 'NO '}  {k:<12} {v[4]}, {v[3]}" + ("" if here else f"   Without it: {WITHOUT[k]}")); bad += (not here and k in want and get)
    full = all((M.CACHE / v[1]).exists() for v in M.MODELS.values()); print("Some things couldn't be fetched. What they're for is written beside them." if get and bad else "Everything is ready." if full and not bad else "Ready to work. The other models download by themselves the first time they're needed; get them all now with --fetch."); sys.exit(1 if get and bad else 0)


if __name__ == "__main__": main()
