#!/usr/bin/env python3
"""Fetch an open-licence typeface from the Fontsource packages on npm and write a fonts.css to link.

  python get_font.py "Bricolage Grotesque" --weights 400 800 --out fonts
  python get_font.py "Noto Sans Telugu" --weights 400 700 --subsets telugu latin --out fonts
Then in the page:  <link rel="stylesheet" href="fonts/fonts.css">
Check the script you need is covered: Latin fonts have no Hindi, Telugu, Tamil, Arabic and so on.
"""
import argparse, io, json, re, subprocess, sys, tarfile, tempfile, urllib.request
from pathlib import Path


def grab(slug):
    with tempfile.TemporaryDirectory() as t:
        try:
            r = subprocess.run(["npm", "pack", f"@fontsource/{slug}", "--silent"], cwd=t, capture_output=True, text=True, timeout=120)
            tg = list(Path(t).glob("*.tgz"))
            if r.returncode == 0 and tg:
                return tg[0].read_bytes()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
    try:
        meta = json.load(urllib.request.urlopen(f"https://registry.npmjs.org/@fontsource%2F{slug}/latest", timeout=60))
        return urllib.request.urlopen(meta["dist"]["tarball"], timeout=120).read()
    except Exception as e:
        sys.exit(f"ERROR: could not fetch '{slug}' ({e}). Check the name at fontsource.org, or run fc-list to use an installed font.")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("family"); a.add_argument("--weights", nargs="+", default=["400", "700"])
    a.add_argument("--subsets", nargs="+", default=["latin", "latin-ext"]); a.add_argument("--italic", action="store_true")
    a.add_argument("--out", default="fonts"); a = a.parse_args()
    slug = re.sub(r"[^a-z0-9]+", "-", a.family.lower()).strip("-")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    tar = tarfile.open(fileobj=io.BytesIO(grab(slug)))
    names = {m.name: m for m in tar.getmembers() if m.isfile()}
    uni = json.load(tar.extractfile(names["package/unicode.json"])) if "package/unicode.json" in names else {}
    css, got = [], []
    for style in ["normal"] + (["italic"] if a.italic else []):
        for w in a.weights:
            for s in a.subsets:
                n = f"package/files/{slug}-{s}-{w}-{style}.woff2"
                if n not in names:
                    continue
                fn = Path(n).name
                (out / fn).write_bytes(tar.extractfile(names[n]).read())
                rng = uni.get(s) or uni.get(f"[{s}]")
                css.append(f'@font-face{{font-family:"{a.family}";font-style:{style};font-weight:{w};src:url("{fn}") format("woff2");' + (f"unicode-range:{rng};" if rng else "") + "}")
                got.append(f"{s} {w}{' italic' if style == 'italic' else ''}")
    if not got:
        have = sorted({re.sub(rf"^package/files/{slug}-|\.woff2$", "", n) for n in names if n.endswith(".woff2")})
        sys.exit(f"ERROR: none of those weights or subsets exist for {a.family}. Available: {', '.join(have[:40])}")
    for n in ("package/LICENSE",):
        if n in names:
            (out / f"LICENSE-{slug}.txt").write_bytes(tar.extractfile(names[n]).read())
    f = out / "fonts.css"
    old = [l for l in f.read_text(encoding="utf-8").splitlines() if f'"{a.family}"' not in l] if f.exists() else []
    f.write_text("\n".join(old + css) + "\n", encoding="utf-8")
    print(f'{a.family}: {", ".join(got)} -> {f}')


main()
