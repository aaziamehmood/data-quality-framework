"""Creates the submission ZIP without data, packages and temporary files."""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".venv", ".cache", "data", "node_modules", "__pycache__", ".pytest_cache", ".git", "submission"}
out = ROOT / "submission" / "BDA_Project_231605_231629.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(ROOT.rglob("*")):
        rel = f.relative_to(ROOT)
        if f.is_file() and not SKIP & set(rel.parts):
            z.write(f, Path("BDA_Project") / rel)
    print(f"{out} | {len(z.namelist())} files | {out.stat().st_size / 1e6:.1f} MB")
