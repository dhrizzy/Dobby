"""Build and run the Clanker testbench.

    python tests/run_tests.py [--runs 200] [--seed 1]

Needs Icarus Verilog on PATH; OSS CAD Suite in ~/.dobby is picked up automatically.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    for d in (Path.home() / ".dobby" / "oss-cad-suite" / "bin", Path.home() / ".dobby" / "oss-cad-suite" / "lib"):
        if d.is_dir():
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    if not shutil.which("iverilog"):
        sys.exit("iverilog not found - install OSS CAD Suite (or run `dobby install-tools`)")
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    rtl = sorted(str(p) for p in (ROOT / "rtl").glob("*.v"))
    subprocess.run(["iverilog", "-g2012", "-Wall", "-s", "tb", "-o", str(build / "tb.vvp"),
                    str(ROOT / "sim" / "tb_clanker.v"), *rtl], check=True)
    r = subprocess.run(["vvp", "-n", str(build / "tb.vvp"), f"+runs={a.runs}", f"+seed={a.seed}", "+novcd"],
                       capture_output=True, text=True)
    print(r.stdout.strip())
    sys.exit(0 if "\nPASS" in r.stdout else 1)


if __name__ == "__main__":
    main()
