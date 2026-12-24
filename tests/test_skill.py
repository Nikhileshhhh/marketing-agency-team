"""Quick checks on the skill itself. From the repo folder:  python -m unittest discover tests
Needs pillow, numpy and opencv. The picture test also needs playwright and a browser, and is skipped without them. Nothing is downloaded."""
import csv, datetime as dt, importlib.util, json, os, re, subprocess, sys, tempfile, unittest, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "marketing-agency-team"
S = SKILL / "scripts"
sys.path.insert(0, str(S))
sys.dont_write_bytecode = True
os.environ["MARKETING_TEAM_OFFLINE"] = "1"
# As a Windows pipe behaves: this is where ₹ used to crash the checkers.
ENV = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", "PYTHONDONTWRITEBYTECODE": "1"}


def run(script, *args, cwd=None):
    r = subprocess.run([sys.executable, str(S / script), *map(str, args)], capture_output=True, cwd=cwd, env=ENV)
    return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8", "replace")


def copy_check(caption, claims=(), platform="instagram", proof=(), **more):
    with tempfile.TemporaryDirectory() as t:
        item = {"id": "01", "platform": platform, "overlay": ["Hello there"], "caption": caption, "claims": list(claims), **more}
        Path(t, "c.json").write_text(json.dumps({"items": [item]}, ensure_ascii=False), encoding="utf-8")
        Path(t, "b.json").write_text(json.dumps({"proof": list(proof)}), encoding="utf-8")
        code, out, err = run("check_copy.py", "c.json", "--brand", "b.json", cwd=t)
    return code, out + err


class Words(unittest.TestCase):
    def all(self, cases, want):
        with ThreadPoolExecutor(6) as ex:
            for (args, code, text) in ex.map(lambda c: (c, *copy_check(c[0], **c[1])), cases):
                with self.subTest(args): self.assertEqual(("FAIL" in text, "Traceback" in text), (want, False), text)

    def test_blocks_what_is_not_proven(self):
        p = [{"claim": "₹499", "evidence": "price list"}, {"claim": "25% off", "evidence": "till"}]
        self.all([("Knives from ₹399", dict(proof=p)), ("Now ₹49", dict(proof=p)), ("Rs. 1,250 a box", dict(proof=p)), ("The best biryani in Hyderabad", {}), ("India’s favourite snack", {}), ("Rated 4.9 by regulars", {}),
                  ("Hurry, few left", {}), ("Lose 5 kg by Diwali", {}), ("It treats acne", {}), ("Loved by thousands", {}), ('"It changed my mornings completely" - Priya, Pune', {}), ("Hi {first_name}", {}), ("Call <phone number>", {}), ("Opens TBD", {}), ("From ₹XX", {})], True)

    def test_leaves_ordinary_words_alone(self):
        p = [{"claim": "₹1,499", "evidence": "price list"}]
        self.all([("Treat yourself on Sunday", {}), ("The best part is the crust", {}), ("Sizes S to XXL", {}), ("Todo lo que necesitas", {}), ("Now Rs 1499, walk in", dict(proof=p)), ("Only ₹1,499.", dict(proof=p)),
                  ("Save 25% off now", dict(claims=[{"text": "25% off", "proof": "till"}])), ("She said \"wait for me\" and ran", {}), ("Hello", dict(platform="x", text="Bread. https://a.in/" + "b" * 300)), ("Hi {first_name}", dict(platform="email", subject="Hello", preheader="Hi", body="Hi {first_name}"))], False)

    def test_a_smaller_figure_is_not_proven_by_a_bigger_one(self):
        self.assertIn('"5%" has no proof', copy_check("Save 5% now", claims=[{"text": "25% off", "proof": "till"}])[1])

    def test_says_when_it_cannot_read_the_language(self):
        self.assertIn("reads English only", copy_check("सबसे अच्छा नाश्ता, गारंटी के साथ, आज ही आइए")[1])


class Calendar(unittest.TestCase):
    HEAD = "date,time,platform,id,job,caption,hashtags,link,ai_label,status".split(",")

    def check(self, *rows):
        with tempfile.TemporaryDirectory() as t:
            with open(Path(t, "k.csv"), "w", encoding="utf-8", newline="") as f: csv.writer(f).writerows([self.HEAD, *rows])
            Path(t, "c.json").write_text(json.dumps({"items": [{"id": "01", "platform": "instagram", "overlay": ["Chai"], "caption": "Fresh at six.\n\nCome by."}]}), encoding="utf-8")
            return run("check_copy.py", "c.json", "--calendar", "k.csv", cwd=t)

    def test_good_and_bad(self):
        d = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat(); ok = "Fresh at six.\n\nCome by. #chai"
        code, out, _ = self.check([d(3), "18:30", "instagram", "01", "reach", ok, "", "", "no", "approved"], [d(4), "18:30", "", "", "", "", "", "", "", "draft"]); self.assertEqual(code, 0, out)
        code, out, _ = self.check([d(3), "18:30", "instagram", "01", "act", ok, "", "", "no", "approved"], [d(3), "18:30", "instagram", "07", "act", "New words", "", "", "", "draft"], [d(-9), "7pm", "instagram", "01", "act", "Other words", "", "", "no", "maybe"])
        for want in ("same minute", "no item 07", "isn't a time", "already passed", "isn't the one in copy.json", "use draft, approved or posted", "two 'act' posts"): self.assertIn(want, out)


class Pictures(unittest.TestCase):
    def match(self, text, overlay, ids=(), **k):
        import _studio
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "c.json"); f.write_text(json.dumps({"items": [{"id": "01", "overlay": overlay}]}, ensure_ascii=False), encoding="utf-8")
            return _studio.match_copy({"a": [{"text": x, "deco": False} for x in text]}, [str(f), *ids], **k)

    def test_words_on_the_picture_are_the_approved_ones(self):
        self.assertEqual(self.match(["Only", "₹499", "at MG Road"], ["Only ₹499 at MG Road"], ["01"]), [])
        self.assertEqual(self.match(["Swi", "pe down"], ["Swipe down"], ["01"]), [])
        self.assertEqual(self.match(["सिर्फ़ ₹499"], ["सिर्फ़ ₹499"], ["01"]), [])
        wrong = " ".join(m for l, m in self.match(["Only", "₹449", "at MG Road"], ["Only ₹499 at MG Road"], ["01"]) if l == "FAIL"); self.assertIn("₹449", wrong); self.assertIn("₹499", wrong)

    def test_a_counting_number_in_a_film_is_not_a_mistake(self):
        self.assertEqual({l for l, _ in self.match(["29°"], ["41° outside, 4° inside"], ["01"], whole=False)}, {"WARN"})
        self.assertEqual({l for l, _ in self.match(["₹45"], ["₹40"], ["01"], whole=False)}, {"FAIL"})

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "playwright isn't installed")
    def test_a_real_render(self):
        page = '<!doctype html><meta charset=utf-8><section class="frame" data-name="p" data-w="1080" data-h="1350" style="background:#fff"><p style="font:90px Arial;margin:200px;color:#111">चाय ₹%s</p></section>'
        with tempfile.TemporaryDirectory(prefix="दुकान ₹ ") as t:
            Path(t, "c.json").write_text(json.dumps({"items": [{"id": "01", "overlay": ["चाय ₹20"]}]}, ensure_ascii=False), encoding="utf-8"); Path(t, "p.html").write_text(page % 25, encoding="utf-8")
            code, out, err = run("render_posts.py", "p.html", "--copy", "c.json", "01", "--out", "o", cwd=t)
            if "No browser could start" in err: self.skipTest("no browser")
            self.assertNotIn("Traceback", err); self.assertEqual(code, 1); self.assertIn("shows ₹25", out); self.assertTrue(Path(t, "o", "p.png").exists())


class Files(unittest.TestCase):
    def test_any_file_name(self):
        import numpy as np, _media as M
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "फोटो é ₹.png"); M.imwrite(f, np.full((9, 7, 3), 40, "u1")); self.assertTrue(f.exists()); self.assertEqual(M.imread(f).shape, (9, 7, 3)); self.assertIsNone(M.imread(Path(t, "none.png")))

    def test_text_files_always_name_their_encoding(self):
        for f in S.glob("*.py"):
            t = f.read_text(encoding="utf-8")
            with self.subTest(f.name): self.assertNotIn("read_text()", t); self.assertEqual(t.count("write_text("), len(re.findall(r'write_text\(.*?encoding="utf-8"\)', t))); self.assertNotRegex(t, r"cv2\.im(read|write)\(")

    def test_the_gate_admits_what_it_cannot_hear(self):
        import final_check as F
        self.assertTrue(F.readable("Only ₹499 today", None)); self.assertFalse(F.readable("आज ही आइए, सिर्फ़ ₹499", None)); self.assertFalse(F.readable("Sirf aaj ke liye", "hinglish"))


    @unittest.skipUnless(importlib.util.find_spec("num2words"), "num2words isn't installed")
    def test_the_gate_tells_a_cut_off_ending_from_loud_music(self):
        import final_check as F
        say = "Ginger goes in first. One cup, ₹20."
        self.assertEqual(F.same_words(say, "ginger goes in first one cup twenty rupees")[1:], ([], False)); self.assertTrue(F.same_words(say, "ginger goes in first one")[2]); self.assertFalse(F.same_words(say, "goes in first one cup twenty")[2])


class Package(unittest.TestCase):
    def test_skill_file(self):
        t = (SKILL / "SKILL.md").read_text(encoding="utf-8"); self.assertLessEqual(len(re.search(r'^description: "(.*)"$', t, re.M)[1]), 1024); self.assertLess(len(t.splitlines()), 500)
        for f in [SKILL / "SKILL.md", *SKILL.glob("agents/*.md"), *SKILL.glob("references/*.md")]:
            for p in re.findall(r"(?:agents|references|scripts|assets)/[\w./-]+\.(?:md|py|html|json)", f.read_text(encoding="utf-8")):
                with self.subTest(f"{f.name} -> {p}"): self.assertTrue((SKILL / p).exists())

    def test_download_is_the_same_skill(self):
        with zipfile.ZipFile(ROOT / "download" / "marketing-agency-team.skill") as z: have = {n: z.read(n).replace(b"\r\n", b"\n") for n in z.namelist() if not n.endswith("/")}
        want = {p.relative_to(SKILL.parent).as_posix(): p.read_bytes().replace(b"\r\n", b"\n") for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(sorted(have), sorted(want)); self.assertEqual([n for n in want if want[n] != have[n]], [], "rebuild it: python tests/build_download.py")


if __name__ == "__main__": unittest.main()
