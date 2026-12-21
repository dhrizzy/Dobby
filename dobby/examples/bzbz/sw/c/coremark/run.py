"""Build EEMBC CoreMark for BZBZ, run it on the RTL in simulation and print CoreMark/MHz.

    python sw/c/coremark/run.py [--iterations 10]

CoreMark itself is fetched from github.com/eembc/coremark (tag v1.01) into upstream/; only the
port (core_portme.*) lives here. A simulation run is far shorter than the 10 s an official,
reportable CoreMark score needs, so CoreMark itself prints "Errors detected" for that reason
alone. Correctness is judged here from the four CRCs, which must equal the published values for
the 2K performance run.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "tests")]
import build  # noqa: E402
import run_tests  # noqa: E402

KNOWN_CRCS = {"seedcrc": 0xE9F5, "[0]crclist": 0xE714, "[0]crcmatrix": 0x1FD7, "[0]crcstate": 0x8E3A}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iterations", type=int, default=10)
    a = ap.parse_args()
    up = HERE / "upstream"
    if not (up / "core_main.c").exists():
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "v1.01",
                        "https://github.com/eembc/coremark.git", str(up)], check=True)
    run_tests.find_tools()
    run_tests.BUILD.mkdir(parents=True, exist_ok=True)
    hexfile = run_tests.BUILD / "coremark.hex"
    srcs = [up / f for f in ("core_main.c", "core_list_join.c", "core_matrix.c", "core_state.c", "core_util.c")]
    size = build.build(hexfile, [*srcs, HERE / "core_portme.c"],
                       [f"-I{HERE}", f"-I{up}", f"-DITERATIONS={a.iterations}", "-DPERFORMANCE_RUN=1"])
    vvp = run_tests.build_rtl()
    log = run_tests.BUILD / "coremark.log"
    with open(log, "w") as f:
        # shortcut: vvp (Windows build) can crash while dumping state after the run; the CRCs and the
        # halt status are printed before that, so judge by them, not by vvp's exit code
        subprocess.run(["vvp", "-n", str(vvp), f"+prog={hexfile}", f"+max={a.iterations * 600_000 + 2_000_000}"],
                       stdout=f, stderr=subprocess.STDOUT)
    out = log.read_text()
    print(out.split("\nSTATUS")[0].strip())
    ticks = int(re.search(r"Total ticks\s*:\s*(\d+)", out).group(1))
    iters = int(re.search(r"Iterations\s*:\s*(\d+)", out).group(1))
    crcs = {k: int(m.group(1), 16) for k in KNOWN_CRCS
            if (m := re.search(re.escape(k) + r"\s*:\s*0x([0-9a-f]+)", out))}
    valid = crcs == KNOWN_CRCS and re.search(r"STATUS\s+halt", out) is not None
    print(f"\n{size} bytes, {iters} iterations in {ticks} cycles: "
          f"{iters * 1e6 / ticks:.3f} CoreMark/MHz ({'CRCs validated' if valid else 'NOT VALIDATED'})")
    sys.exit(0 if valid else 1)


if __name__ == "__main__":
    main()
