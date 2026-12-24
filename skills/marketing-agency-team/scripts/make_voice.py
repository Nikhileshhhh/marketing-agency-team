#!/usr/bin/env python3
"""English voice-over from a script, checked word by word, with caption timings. Also cleans up a recorded voice.

  python make_voice.py script.txt --voice heart --out audio/voice.wav
  python make_voice.py --say "Hello there." --audition heart,michael,emma,george --out audio/try
  python make_voice.py --clean raw-voice.m4a --script script.txt --out audio/voice.wav
  python make_voice.py --voices

script.txt: one breath per line. Optional marks at the start of a line:
  [0.6]        wait 0.6 s before this line            [at 4.2]    start this line at 4.2 s in the film
  [slow] [fast] [1.08]   pace of this line
Brand names: --names "Nimbu=nimboo,Zyra=zye-ra"  (spell it the way it sounds)
Not sure how? --try-names "Baner=bahner|bah-nair|baanayr"  shows the exact sounds each spelling makes, side by side, so you choose once
Writes voice.wav, voice.words.json (each word with its time) and says exactly what the listener hears.
"""
import argparse, difflib, json, os, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import _media as M
import numpy as np

VOICES = {  # name: (id, accent, character)
    "heart": (3, "us", "woman, warm and close; the safest first choice"), "bella": (2, "us", "woman, bright and lively"), "nicole": (6, "us", "woman, soft, almost a whisper"),
    "sarah": (9, "us", "woman, calm and clear"), "nova": (7, "us", "woman, confident, newsy"), "aoede": (1, "us", "woman, light and friendly"), "kore": (5, "us", "woman, steady and serious"),
    "michael": (16, "us", "man, natural and trustworthy; the safest man's voice"), "fenrir": (14, "us", "man, energetic"), "puck": (18, "us", "man, playful"), "onyx": (17, "us", "man, deep"), "echo": (12, "us", "man, relaxed"),
    "emma": (21, "gb", "woman, British, polished"), "isabella": (22, "gb", "woman, British, gentle"), "george": (26, "gb", "man, British, storyteller"), "fable": (25, "gb", "man, British, expressive"), "lewis": (27, "gb", "man, British, low"),
    "alpha": (31, "us", "woman, trained on Hindi: English with an Indian lilt, audition it first"), "beta": (32, "us", "woman, trained on Hindi, softer"), "omega": (33, "us", "man, trained on Hindi: English with an Indian lilt, audition it first"), "psi": (34, "us", "man, trained on Hindi, lighter"),
}
PACE = {"slow": 0.88, "fast": 1.12}
E2M = [("ʔˌn̩", "tn"), ("ʔn̩", "tn"), ("ʔn", "tn"), ("ʔ", "t"), ("a^ɪ", "I"), ("a^ʊ", "W"), ("d^ʒ", "ʤ"), ("e^ɪ", "A"), ("t^ʃ", "ʧ"), ("ɔ^ɪ", "Y"), ("ə^l", "ᵊl"), ("o^ʊ", "O"), ("ə^ʊ", "Q"), ("e^ə", "ɛː"),
       ("ɜːɹ", "ɜɹ"), ("ɜː", "ɜɹ"), ("ɪə", "iə"), ("ʲo", "jo"), ("ʲə", "jə"), ("ʲ", ""), ("ɚ", "əɹ"), ("r", "ɹ"), ("x", "k"), ("ç", "k"), ("ɐ", "ə"), ("ɬ", "l"), ("e", "A"), ("̃", ""), ("ː", ""), ("^", "")]


def spoken(t):
    """Write figures and signs the way a person says them."""
    n2w = M.pip("num2words", "num2words").num2words
    def num(s):
        s = s.replace(",", "")
        if "." in s:
            a, b = s.split("."); return n2w(int(a or 0)) + " point " + " ".join(n2w(int(c)) for c in b)
        return n2w(int(s)).replace("-", " ").replace(",", "")
    cur = {"₹": ("rupee", "rupees"), "Rs.": ("rupee", "rupees"), "Rs": ("rupee", "rupees"), "$": ("dollar", "dollars"), "€": ("euro", "euros"), "£": ("pound", "pounds")}
    big = r"(?:\s?(lakh|crore|thousand|million|billion|k|m)\b)?"
    def money(m):
        w = {"k": "thousand", "m": "million"}.get((m[3] or "").lower(), (m[3] or "").lower())
        v = m[2].replace(",", "")
        if not w and re.fullmatch(r"\d+\.\d\d", v) and m[1] in "$€£":
            a, b = v.split("."); return f"{num(a)} {cur[m[1]][a != '1']} {num(b)}" if int(b) else f"{num(a)} {cur[m[1]][a != '1']}"
        return f"{num(v)} {w + ' ' if w else ''}{cur[m[1]][v != '1' or bool(w)]}"
    t = re.sub(r"(₹|Rs\.?|\$|€|£)\s?(\d[\d,]*(?:\.\d+)?)" + big, money, t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s?°(?:\s?([CF])\b)?", lambda m: num(m[1]) + " degrees" + {"C": " celsius", "F": " fahrenheit"}.get(m[2] or "", ""), t)
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s?%", lambda m: num(m[1]) + " percent", t)
    t = re.sub(r"\b(\d{1,2}):(\d\d)\s?([ap])\.?m\.?\b", lambda m: num(m[1]) + ("" if m[2] == "00" else (" oh " if m[2][0] == "0" else " ") + num(str(int(m[2])))) + f" {m[3].upper()} M", t, flags=re.I)
    t = re.sub(r"\b(\d{1,2})\s?([ap])\.?m\.?\b", lambda m: num(m[1]) + f" {m[2].upper()} M", t, flags=re.I)
    t = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: n2w(int(m[1]), to="ordinal").replace("-", " "), t)
    t = re.sub(r"\b(1[6-9]\d\d|20[1-9]\d)\b", lambda m: n2w(int(m[1]), to="year").replace("-", " "), t)
    t = re.sub(r"\b24/7\b", "twenty four seven", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)x\b", lambda m: num(m[1]) + " times", t)
    t = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: num(m[0]), t)
    t = t.replace("&", " and ").replace("+", " plus ").replace("@", " at ").replace("…", "...").replace("—", ", ").replace("–", ", ").replace("’", "'").replace("“", "").replace("”", "").replace('"', "")
    t = re.sub(r"\bwww\.|https?://", "", t); t = re.sub(r"(?<=\w)\.(com|in|org|net|io|co|app|shop)\b", r" dot \1", t)
    t = re.sub(r"\b([A-Z]{2,5})\b", lambda m: " ".join(m[1]) if not re.search(r"[AEIOU]", m[1]) or m[1] in ("AI", "UPI", "UK", "US", "USA", "EMI", "OTP", "IIT", "FAQ", "GPO", "CEO") else m[1].capitalize(), t)
    return re.sub(r"\s+", " ", t).strip()


class Voice:
    def __init__(self):
        p = M.model("voice")
        if not p:
            M.fail("the voice engine could not be fetched here. Ask the person to record the script on a phone (then use --clean), use a connected voice tool, or make the film work with captions and music.")
        self.so = M.pip("sherpa_onnx", "sherpa-onnx"); self.d = p.parent; self.lex = {}; self.eng = {}; self.extra = {"us": {}, "gb": {}}; self.back = {}
        for a in ("us", "gb"):
            self.lex[a] = {l.split(" ", 1)[0].lower() for l in open(self.d / f"lexicon-{a}-en.txt", encoding="utf-8")}
        self.tok = {l.split(" ")[0] for l in open(self.d / "tokens.txt", encoding="utf-8")}

    def phones(self, word, acc):
        """Pronounce a word the engine's dictionary lacks. Without this it would be silently skipped."""
        if acc not in self.back:
            ld = M.pip("espeakng_loader", "espeakng-loader"); M.pip("phonemizer", "phonemizer-fork")
            from phonemizer.backend import EspeakBackend
            from phonemizer.backend.espeak.wrapper import EspeakWrapper
            EspeakWrapper.set_library(ld.get_library_path())
            try: EspeakWrapper.set_data_path(ld.get_data_path())
            except AttributeError: os.environ["ESPEAK_DATA_PATH"] = ld.get_data_path()
            self.back[acc] = EspeakBackend("en-us" if acc == "us" else "en-gb", with_stress=True, tie="^", preserve_punctuation=False)
        if word.startswith("/"): return [c for c in word if c in self.tok and c not in " /"]      # sounds written out: --names "Baner=/bˈɑːneɹ/"
        s = self.back[acc].phonemize([word], strip=True)[0]
        for a, b in E2M: s = s.replace(a, b)
        return [c for c in s if c in self.tok and c != " "]

    def engine(self, acc, words, names):
        new = [w for w in words if w not in self.extra[acc] and (w in names or w not in self.lex[acc])]
        for w in new:
            ph = self.phones(names.get(w, w).replace("-", " "), acc)
            if ph: self.extra[acc][w] = ph
        if acc in self.eng and not new: return self.eng[acc]
        lx = M.CACHE / f"lexicon-extra-{acc}-{os.getpid()}.txt"
        base = (self.d / f"lexicon-{acc}-en.txt").read_text(encoding="utf-8").splitlines()
        base = [l for l in base if l.split(" ", 1)[0].lower() not in self.extra[acc]]
        lx.write_text("\n".join(base + [f"{w} {' '.join(p)}" for w, p in self.extra[acc].items()]) + "\n", encoding="utf-8")
        k = self.so.OfflineTtsKokoroModelConfig(model=str(self.d / "model.onnx"), voices=str(self.d / "voices.bin"), tokens=str(self.d / "tokens.txt"), data_dir=str(self.d / "espeak-ng-data"), dict_dir=str(self.d / "dict"), lexicon=str(lx))
        self.eng[acc] = self.so.OfflineTts(self.so.OfflineTtsConfig(model=self.so.OfflineTtsModelConfig(kokoro=k, num_threads=max(2, os.cpu_count() or 2)), max_num_sentences=1))
        lx.unlink()
        return self.eng[acc]

    def line(self, text, voice, pace, names):
        sid, acc, _ = VOICES[voice]
        words = [w.strip("'").lower() for w in re.findall(r"[A-Za-z']+", text)]
        g = self.engine(acc, words, names).generate(text, sid=sid, speed=pace)
        return np.array(g.samples, "f4"), g.sample_rate


def trim(x, sr, keep=0.03):
    e = np.convolve(np.abs(x), np.ones(240) / 240, "same"); on = np.where(e > max(0.004, e.max() * 0.012))[0]
    if not len(on): return x
    k = int(keep * sr); y = x[max(0, on[0] - k):on[-1] + int(0.09 * sr)].copy(); n = min(len(y), int(0.02 * sr))
    y[:n // 4] *= np.linspace(0, 1, n // 4); y[-n:] *= np.linspace(1, 0, n)
    return y


def key(w): return re.sub(r"[^a-z0-9]", "", w.lower())


def compare(want, heard, names):
    """Words the listener would miss or mishear. Sound-alikes and split or joined words are fine."""
    a = [key(w) for w in want.split() if key(w)]; b = [key(h["w"]) for h in heard]
    n2w = M.pip("num2words", "num2words").num2words
    b2 = []
    for w in b: b2 += [key(z) for z in n2w(int(w)).replace("-", " ").split()] if w.isdigit() else [w]
    bad = []
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b2, autojunk=False).get_opcodes():
        if op in ("equal", "insert"): continue
        x, y = "".join(a[i:j]), "".join(b2[k:l])
        if any(w in names for w in a[i:j]) and y: continue
        if difflib.SequenceMatcher(None, x, y).ratio() < 0.62: bad.append((" ".join(a[i:j]), " ".join(b2[k:l]) or "nothing"))
    return bad


def align(script_words, heard):
    """Give the script's own spelling the times of the words that were heard."""
    a, b = [key(w) for w in script_words], [key(h["w"]) for h in heard]; T = [None] * len(a)
    for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for d in range(j - i): T[i + d] = (heard[k + d]["a"], heard[k + d]["b"])
        elif op == "replace":
            s, e = heard[k]["a"], heard[l - 1]["b"]; L = np.cumsum([0] + [max(1, len(w)) for w in a[i:j]]); L = L / L[-1]
            for d in range(j - i): T[i + d] = (s + (e - s) * L[d], s + (e - s) * L[d + 1])
    known = [i for i, t in enumerate(T) if t]
    for i, t in enumerate(T):
        if t is None:
            p = max([k for k in known if k < i], default=None); n = min([k for k in known if k > i], default=None)
            s = T[p][1] if p is not None else (T[n][0] - 0.25 * (n - i) if n is not None else 0); e = T[n][0] if n is not None else s + 0.3
            T[i] = (max(0, s), max(s + 0.08, e if n == i + 1 or n is None else s + 0.25))
    for i in range(len(T) - 1): T[i] = (T[i][0], max(T[i][0] + 0.04, min(T[i][1], T[i + 1][0])))
    return [{"w": w, "a": round(float(t[0]), 3), "b": round(float(t[1]), 3)} for w, t in zip(script_words, T)]


def polish(x, sr, out, lufs=-16, recorded=False):
    """The chain a sound engineer puts on a voice: clean the lows, clear the box, add presence, tame the S, even it out."""
    tmp = str(out) + ".tmp.wav"; M.save(tmp, x, sr)
    f = "highpass=f=75,equalizer=f=280:t=q:w=1.1:g=-2.5,equalizer=f=3600:t=q:w=1.0:g=2.2,treble=g=1.5:f=9000,deesser=i=0.25:m=0.5:f=0.5,acompressor=threshold=-21dB:ratio=3:attack=6:release=120:makeup=3dB"
    if recorded: f = "highpass=f=90,afftdn=nr=8:nf=-45," + f.split(",", 1)[1]
    y = M.ff("-i", tmp, "-af", f, "-ar", M.SR, "-ac", 1, "-f", "f32le", "-").stdout; os.unlink(tmp)
    y = np.frombuffer(y, "<f4").copy(); L = M.loudness(y)["lufs"]
    y *= M.db(lufs - L); pk = np.abs(y).max()
    if pk > M.db(-1.5):  # soft limit instead of clipping
        c = M.db(-1.5); y = np.tanh(y / c * 0.98) * c
    M.save(out, y); return y


def cleaned(path, out):
    """A recorded voice, freed of hiss, hum and room, then polished. Keeps its length, so it still fits its picture."""
    x = M.load(path, sr=16000, ch=1)[:, 0]; dn = M.model("clean", quiet=True); before = M.load(path, ch=1)[:, 0]; noise = np.percentile(np.sqrt(np.convolve(before ** 2, np.ones(4800) / 4800, "valid")[::2400]), 10); snr = 20 * np.log10(np.sqrt((before ** 2).mean()) / max(noise, 1e-6))
    # A clean recording keeps its full range. Only a noisy one goes through the cleaner, which narrows it to 8 kHz.
    if snr < 22 and dn:
        so = M.pip("sherpa_onnx", "sherpa-onnx"); c = so.OfflineSpeechDenoiserConfig(model=so.OfflineSpeechDenoiserModelConfig(gtcrn=so.OfflineSpeechDenoiserGtcrnModelConfig(model=str(dn)), num_threads=2)); r = so.OfflineSpeechDenoiser(c)(x, 16000); y, sr, how = np.array(r.samples, "f4"), r.sample_rate, "background noise removed"
    else: y, sr, how = before, M.SR, "already clean, only polished"
    return polish(y, sr, out, recorded=True), how, snr


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("script", nargs="?"); a.add_argument("--say"); a.add_argument("--out", default="voice.wav"); a.add_argument("--voice", default="heart")
    a.add_argument("--pace", type=float, default=1.0); a.add_argument("--gap", type=float, default=0.28, help="pause between lines")
    a.add_argument("--names", default=""); a.add_argument("--try-names", dest="tryn"); a.add_argument("--audition"); a.add_argument("--voices", action="store_true"); a.add_argument("--clean"); a.add_argument("--script", dest="script2")
    a = a.parse_args()
    if a.voices:
        for k, v in VOICES.items(): print(f"  {k:9s} {v[2]}")
        return
    if a.tryn:
        a.voice in VOICES or M.fail(f"no voice called {a.voice}. See --voices."); V, acc = Voice(), VOICES[a.voice][1]
        for w, opts in (p.split("=") for p in a.tryn.split(",")):
            print(f"{w}:")
            for o in opts.split("|"): V.extra[acc].pop(w.strip().lower(), None); x, sr = V.line(f"We are on {w} today", a.voice, 1.0, {w.strip().lower(): o.strip()}); h = M.listen(x, sr); print("  %-16s sounds /%s/   read back as: %s" % (o.strip(), "".join(V.phones(o.strip().replace("-", " "), acc)), " ".join(z["w"] for z in h or [])))
        print("In these signs, ˈ comes before the stressed part and ː means long. Pick the one closest to how local people say it, then use it in --names."); return
    names = {k.strip().lower(): v.strip() for k, v in (p.split("=") for p in a.names.split(",") if "=" in p)}
    src = a.script or a.script2
    raw = a.say if a.say else Path(src).read_text(encoding="utf-8") if src else ""
    lines = []
    for ln in raw.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"): continue
        wait, at, pace = None, None, 1.0
        while (m := re.match(r"\[([^\]]+)\]\s*", ln)):
            k = m[1].strip().lower(); ln = ln[m.end():]
            if k in PACE: pace = PACE[k]
            elif k.startswith("at "): at = float(k[3:])
            else:
                v = float(k)
                if 0.8 <= v <= 1.25 and re.fullmatch(r"\d\.\d\d", k): pace = v
                else: wait = v
        if ln: lines.append((ln, wait, at, pace))
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)

    if a.clean:
        y, how, snr = cleaned(a.clean, out); heard = M.listen(y, M.SR) or []
        words = align([w for l in lines for w in l[0].split()], heard) if lines else heard
        Path(out.with_suffix(".words.json")).write_text(json.dumps(words, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"{out}: {len(y) / M.SR:.2f} s, {how} (signal about {snr:.0f} dB above the noise).\nHeard: {' '.join(h['w'] for h in heard)}")
        if lines:
            for w, h in compare(spoken(" ".join(l[0] for l in lines)), heard, names): print(f"  WARN  the script says \"{w}\"; the recording says \"{h}\"")
        return
    if not lines: M.fail("nothing to say. Give a script file or --say \"...\".")
    V = Voice()
    if a.audition:
        for v in a.audition.split(","):
            v = v.strip(); x, sr = V.line(spoken(lines[0][0]), v, a.pace, names); f = out.parent / f"{out.stem}-{v}.wav"; polish(trim(x, sr), sr, f); print(f"{f}  {VOICES[v][2]}")
        return
    if a.voice not in VOICES: M.fail(f"no voice called {a.voice}. See --voices.")
    track, words, t, bad, sr = [], [], 0.0, 0, 24000
    for n, (ln, wait, at, pace) in enumerate(lines):
        say = spoken(ln); best = None
        for k, tw in enumerate((1.0, 0.95, 1.05, 0.9)):   # another take, slightly different, if a word was lost
            x, sr = V.line(say, a.voice, a.pace * pace * tw, names); x = trim(x, sr); h = M.listen(x, sr); miss = compare(say, h, names) if h is not None else []
            if best is None or len(miss) < len(best[1]): best = (x, miss, h)
            if not miss: break
        x, miss, h = best
        t0 = at if at is not None else t + (wait if wait is not None else (a.gap if n else 0))
        if at is not None and at < t - 0.02: print(f"  WARN  line {n + 1} should start at {at:g}s but the line before ends at {t:.2f}s. Shorten it or move this one."); t0 = t + 0.05
        track.append((t0, x)); t = t0 + len(x) / sr
        for w in align(ln.split(), h or []) if h else []: words.append({**w, "a": round(w["a"] + t0, 3), "b": round(min(w["b"] + t0, t), 3), "line": n})
        print(f"  {t0:6.2f}-{t:5.2f}  {ln}" + (f"   (said as: {say})" if say != ln else ""))
        for w, g in miss: bad += 1; print(f"  FAIL  \"{w}\" was heard as \"{g}\". Reword the line, or teach it with --names.")
    y = np.zeros(int((t + 0.15) * sr), "f4")
    for s, x in track: i = int(s * sr); y[i:i + len(x)] += x[:len(y) - i]
    y = polish(y, sr, out); Path(out.with_suffix(".words.json")).write_text(json.dumps(words, ensure_ascii=False, indent=0), encoding="utf-8")
    wpm = len(words) / max(1e-3, sum(len(x) for _, x in track) / sr) * 60
    print(f"{out}: {len(y) / M.SR:.2f} s, voice '{a.voice}', {wpm:.0f} words a minute. Checks: {bad} word(s) lost.")
    if wpm > 190: print("  WARN  that is fast for an ad. Cut words before you raise the pace.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
