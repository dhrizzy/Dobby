"""Fuzzer: UltraScale+ CLE flip-flop INIT bits -> configuration bits (same method as usplus_lut.py).

    python fuzzers/usplus_ff.py WORKDIR [--seed N] [--vivado PATH]

16 FDRE per slice (AFF, AFF2 ... HFF, HFF2), D from an input pin, CE=1, R=0, one clock.
Item i = FF i; bitstream k sets INIT = bit k of (i + 1); "zero" has every INIT = 0.
"""
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from usplus_lut import decode, list_sites, pick, vivado  # noqa: E402
from dobby.bitstream.frames import Device  # noqa: E402

FFS = [f"{l}FF{s}" for l in "ABCDEFGH" for s in ("", "2")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--part", default="xczu9eg-ffvb1156-2-e")
    ap.add_argument("--device", default="xczu9eg")
    ap.add_argument("--vivado", default="vivado")
    ap.add_argument("--slices", type=int, default=128)
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    random.seed(a.seed)
    work = Path(a.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    dev = Device(a.device)
    sample = pick(list_sites(a.vivado, a.part, work), a.slices, a.seed)
    ffs = [(f"f{i}_{bel}", s["site"], bel) for i, s in enumerate(sample) for bel in FFS]
    v = ["module top(input clk, input d);", "  wire c; BUFGCE bg (.I(clk), .CE(1'b1), .O(c));"]
    for name, site, bel in ffs:
        v.append(f'  (* DONT_TOUCH = "true", LOC = "{site}", BEL = "{bel}" *) '
                 f"FDRE #(.INIT(1'b{random.getrandbits(1)})) {name} (.C(c), .CE(1'b1), .R(1'b0), .D(d), .Q());")
    v.append("endmodule")
    (work / "top.v").write_text("\n".join(v) + "\n")
    (work / "impl.tcl").write_text(f"read_verilog top.v\nsynth_design -top top -part {a.part}\n"
                                   "place_design\nroute_design\nwrite_checkpoint -force routed.dcp\n")
    vivado(a.vivado, work / "impl.tcl", work, "impl.log")
    names = [n for n, _, _ in ffs]
    n = len(names)
    k_bits = n.bit_length()
    designs = {"zero": [0] * n, **{f"k{k}": [((j + 1) >> k) & 1 for j in range(n)] for k in range(k_bits)},
               "rand0": [random.getrandbits(1) for _ in range(n)]}
    lines = ["open_checkpoint routed.dcp", "set_property SEVERITY {Warning} [get_drc_checks {NSTD-1 UCIO-1}]"]
    for tag, vals in designs.items():
        lines += [f"set_property INIT 1'b{b} [get_cells {nm}]" for nm, b in zip(names, vals)]
        lines.append(f"write_bitstream -force bits/{tag}.bit")
    (work / "bits").mkdir(exist_ok=True)
    (work / "fuzz.tcl").write_text("\n".join(lines) + "\n")
    vivado(a.vivado, work / "fuzz.tcl", work, "fuzz.log")
    # decode: an item's code is (index+1); usplus_lut.decode subtracts 1 and bounds-checks
    found = decode(dev, work, names, designs, k_bits, n_items=n)
    json.dump({"sample": sample, "names": names, "k_bits": k_bits, "rand0": designs["rand0"],
               "found": {str(k): v for k, v in found.items()}}, open(work / "ff_result.json", "w"))
    print(f"FFs {n}: mapped {sum(1 for v in found.values() if v)}, ambiguous {sum(1 for v in found.values() if v is None)}")


if __name__ == "__main__":
    main()
