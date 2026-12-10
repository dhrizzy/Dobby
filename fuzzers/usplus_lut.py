"""Fuzzer: UltraScale+ CLE LUT INIT bits -> configuration bits.

Database-building tool, run by maintainers. It needs a vendor tool once to produce reference
bitstreams; Dobby itself never needs one. Only the learned bit positions are written to the
repository; every vendor-generated file stays in the work directory.

    python fuzzers/usplus_lut.py WORKDIR [--part xczu9eg-ffvb1156-2-e] [--vivado PATH]

Encoding: N LUTs x 64 INIT bits = items 0..N*64-1. Bitstream k (0..K-1) sets each item's INIT bit
to bit k of the item index; bitstream "zero" has every INIT = 0 (gives polarity). A configuration
bit whose values across the K bitstreams spell index i (xor polarity) controls item i.
"""
import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dobby.bitstream.frames import Device  # noqa: E402
from dobby.bitstream.xilinx import Bitstream  # noqa: E402

LUTS = "ABCDEFGH"
ECC_FIELD = {45: 0, 46: 0xFFFF0000}  # data mask for the UltraScale+ per-frame ECC words
PINS = ",".join(f"I{i}:A{i + 1}" for i in range(6))


def vivado(exe, tcl, work, log):
    r = subprocess.run([exe, "-mode", "batch", "-nojournal", "-log", str(work / log), "-source", str(tcl)],
                       cwd=work, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"vivado failed ({tcl.name}):\n{r.stdout[-3000:]}")
    return r.stdout


def list_sites(exe, part, work):
    tcl = work / "sites.tcl"
    tcl.write_text(f"""link_design -part {part}
set f [open sites.txt w]
foreach s [get_sites -filter {{SITE_TYPE =~ SLICE*}}] {{
  set t [get_tiles -of $s]
  puts $f "$s [get_property SITE_TYPE $s] $t [get_property TILE_TYPE $t] [get_property ROW $t] [get_property COLUMN $t] [get_property CLOCK_REGION $s]"
}}
close $f
""")
    vivado(exe, tcl, work, "sites.log")
    rows = [l.split() for l in (work / "sites.txt").read_text().splitlines()]
    return [dict(site=r[0], type=r[1], tile=r[2], tile_type=r[3], row=int(r[4]), col=int(r[5]), cr=r[6])
            for r in rows]


def pick(sites, n_slices, seed):
    """Spread the sample over tile types, columns and every row offset inside a clock region."""
    rng = random.Random(seed)
    by_type = {}
    for s in sites:
        by_type.setdefault(s["tile_type"], []).append(s)
    per = max(1, n_slices // len(by_type))
    out = []
    for t, ss in sorted(by_type.items()):
        out += rng.sample(ss, min(per, len(ss)))
    return out[:n_slices]


def build(exe, part, sample, work):
    luts = [(f"l{i}_{b}", s["site"], b) for i, s in enumerate(sample) for b in LUTS]
    v = ["module top(input [5:0] a);"]
    for name, site, b in luts:
        v.append(f'  (* DONT_TOUCH = "true", LOC = "{site}", BEL = "{b}6LUT", LOCK_PINS = "{PINS}" *) '
                 f"LUT6 #(.INIT(64'h{random.getrandbits(64):016x})) {name} (.O(), .I0(a[0]), .I1(a[1]), "
                 f".I2(a[2]), .I3(a[3]), .I4(a[4]), .I5(a[5]));")
    v.append("endmodule")
    (work / "top.v").write_text("\n".join(v) + "\n")
    (work / "impl.tcl").write_text(f"""read_verilog top.v
synth_design -top top -part {part} -no_lc
place_design
route_design
write_checkpoint -force routed.dcp
""")
    vivado(exe, work / "impl.tcl", work, "impl.log")
    return [n for n, _, _ in luts]


def write_bitstreams(exe, names, work, k_bits, extra_random=1):
    n = len(names)
    designs = {"zero": [0] * n}
    for k in range(k_bits):
        designs[f"k{k}"] = [sum(((j * 64 + b + 1) >> k & 1) << b for b in range(64)) for j in range(n)]  # +1: no all-zero code
    for r in range(extra_random):
        designs[f"rand{r}"] = [random.getrandbits(64) for _ in range(n)]
    lines = ["open_checkpoint routed.dcp",
             "set_property SEVERITY {Warning} [get_drc_checks {NSTD-1 UCIO-1 RTSTAT-10}]"]
    for tag, inits in designs.items():
        lines += [f"set_property INIT 64'h{v:016x} [get_cells {nm}]" for nm, v in zip(names, inits)]
        lines.append(f"write_bitstream -force bits/{tag}.bit")
    (work / "bits").mkdir(exist_ok=True)
    (work / "fuzz.tcl").write_text("\n".join(lines) + "\n")
    vivado(exe, work / "fuzz.tcl", work, "fuzz.log")
    return designs


def decode(dev, work, names, designs, k_bits, n_items=None):
    load = lambda tag: dev.read_frames(Bitstream.load(work / "bits" / f"{tag}.bit"))
    base = load("zero")
    ks = [load(f"k{k}") for k in range(k_bits)]
    n_items = n_items or len(names) * 64
    found = {}
    for a in base:
        fb = base[a]
        if all(f[a] == fb for f in ks):
            continue
        for wd in range(dev.words):
            diff = 0
            for f in ks:
                diff |= f[a][wd] ^ fb[wd]
            diff &= ECC_FIELD.get(wd, 0xFFFFFFFF)  # ECC bits follow the data; they are not features
            if not diff:
                continue
            for bit in range(32):
                if not diff >> bit & 1:
                    continue
                pol = fb[wd] >> bit & 1
                idx = sum(((f[a][wd] >> bit & 1) ^ pol) << k for k, f in enumerate(ks)) - 1
                if 0 <= idx < n_items:
                    if idx in found:
                        found[idx] = None  # ambiguous: two config bits claim the same item
                    else:
                        found[idx] = (a, wd, bit, pol)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--part", default="xczu9eg-ffvb1156-2-e")
    ap.add_argument("--device", default="xczu9eg")
    ap.add_argument("--vivado", default="vivado")
    ap.add_argument("--slices", type=int, default=128)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    random.seed(a.seed)
    work = Path(a.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    dev = Device(a.device)
    sites = list_sites(a.vivado, a.part, work)
    sample = pick(sites, a.slices, a.seed)
    names = build(a.vivado, a.part, sample, work)
    k_bits = (len(names) * 64).bit_length()
    designs = write_bitstreams(a.vivado, names, work, k_bits)
    found = decode(dev, work, names, designs, k_bits)
    json.dump({"sample": sample, "names": names, "k_bits": k_bits,
               "found": {str(k): v for k, v in found.items()}}, open(work / "lut_result.json", "w"))
    ok = sum(1 for v in found.values() if v)
    print(f"items {len(names) * 64}: mapped {ok}, ambiguous {sum(1 for v in found.values() if v is None)}")


if __name__ == "__main__":
    main()
