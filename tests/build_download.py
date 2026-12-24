"""Pack skills/marketing-agency-team into download/marketing-agency-team.skill. Run it after any change to the skill."""
import zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; SRC = ROOT / "skills" / "marketing-agency-team"; OUT = ROOT / "download" / "marketing-agency-team.skill"
files = sorted(p for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc" and p.name != ".DS_Store")
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for p in files:      # a fixed date, so the same skill always makes the same file
        i = zipfile.ZipInfo(p.relative_to(SRC.parent).as_posix(), (2026, 1, 1, 0, 0, 0)); i.compress_type = zipfile.ZIP_DEFLATED; i.external_attr = 0o644 << 16
        z.writestr(i, p.read_bytes() if p.suffix in (".jpg", ".png") else p.read_bytes().replace(b"\r\n", b"\n"))
print(f"{OUT.relative_to(ROOT)}: {len(files)} files, {OUT.stat().st_size // 1024} KB")
