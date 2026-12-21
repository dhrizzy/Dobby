"""Copy the example projects (their git-tracked files) into dobby/examples (dev-only).

    python tools/sync_examples.py [path-to-folder-with-BZBZ-Clanker-Hedwig]
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
src_root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent.parent
for name in ("BZBZ", "Clanker", "Hedwig"):
    src = src_root / name
    files = subprocess.run(["git", "ls-files"], cwd=src, capture_output=True, text=True, check=True).stdout.split()
    dest = ROOT / "dobby" / "examples" / name.lower()
    shutil.rmtree(dest, ignore_errors=True)
    for f in files:
        (dest / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / f, dest / f)
    print(f"{name}: {len(files)} files -> {dest.relative_to(ROOT)}")
