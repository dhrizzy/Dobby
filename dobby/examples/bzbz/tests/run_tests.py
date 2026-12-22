"""BZBZ regression: directed programs + random programs, RTL vs. the reference ISS.

    python tests/run_tests.py              # everything (directed + 200 random programs)
    python tests/run_tests.py --random 1000 --seed 7

Needs Icarus Verilog (iverilog/vvp) on PATH; OSS CAD Suite in ~/.dobby is picked up automatically.
"""
import argparse
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sw"))
from bzbz_asm import Assembler, to_hex  # noqa: E402
from bzbz_iss import ISS  # noqa: E402

BUILD = ROOT / "sw" / "build"
DATA = 0x6000          # data window the testbench dumps (256 words)


def find_tools():
    for d in (Path.home() / ".dobby" / "oss-cad-suite" / "bin", Path.home() / ".dobby" / "oss-cad-suite" / "lib"):
        if d.is_dir():
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    if not shutil.which("iverilog"):
        sys.exit("iverilog not found - install OSS CAD Suite (or run `dobby install-tools`)")


def build_rtl():
    rtl = sorted(str(p) for p in (ROOT / "rtl").glob("*.v") if p.name != "bzbz_top.v")
    out = BUILD / "tb.vvp"
    subprocess.run(["iverilog", "-g2012", "-Wall", "-I", str(ROOT / "rtl"), "-s", "tb", "-o", str(out),
                    str(ROOT / "sim" / "tb_bzbz.v"), *rtl], check=True)
    return out


def run_rtl(vvp, hexfile, waits=False):
    args = ["vvp", "-n", str(vvp), f"+prog={hexfile}", *(["+waits"] if waits else [])]
    r = subprocess.run(args, capture_output=True, text=True, check=True)
    # drop simulator chatter (e.g. $readmemh warnings for images shorter than the RAM)
    out = "\n".join(l for l in r.stdout.splitlines() if not l.startswith(("WARNING:", "VCD info")))
    uart = out.split("\nSTATUS")[0] if "\nSTATUS" in out else out.split("STATUS")[0]
    res = {"uart": uart.lstrip("\n").rstrip("\n"), "regs": [0] * 32, "mem": {}}
    for line in out.splitlines():
        parts = line.split()
        if line.startswith("STATUS"):
            res["status"] = parts[1]
        elif line.startswith(("CYCLES", "INSTRET")):
            res[parts[0].lower()] = int(parts[1])
        elif line.startswith("REG "):
            res["regs"][int(parts[1])] = int(parts[2], 16)
        elif line.startswith("MEM "):
            res["mem"][int(parts[1], 16)] = int(parts[2], 16)
    return res


def run_iss(image):
    iss = ISS(image)
    status = iss.run()
    mem = {DATA + 4 * i: int.from_bytes(iss.mem[DATA + 4 * i:DATA + 4 * i + 4], "little") for i in range(256)}
    return {"status": status, "regs": iss.x, "mem": mem, "uart": iss.uart.decode(errors="replace").rstrip("\n"),
            "instret": iss.instret}


# interrupt timing differs between the RTL (mtime counts cycles) and the ISS (instructions), so
# for these programs only the architectural outcome is compared, not the instruction count
TIMING_DEPENDENT = {"irq"}


def compare(name, rtl, ref, check_instret=True):
    errors = []
    if rtl["status"] != ref["status"]:
        errors.append(f"status: rtl={rtl['status']} ref={ref['status']}")
    for i in range(1, 32):
        if rtl["regs"][i] != ref["regs"][i]:
            errors.append(f"x{i}: rtl={rtl['regs'][i]:08x} ref={ref['regs'][i]:08x}")
    for a, v in ref["mem"].items():
        if rtl["mem"].get(a) != v:
            errors.append(f"mem[{a:04x}]: rtl={rtl['mem'].get(a, 0):08x} ref={v:08x}")
    if rtl["uart"] != ref["uart"]:
        errors.append(f"uart: rtl={rtl['uart']!r} ref={ref['uart']!r}")
    if check_instret and rtl.get("instret") != ref["instret"]:
        errors.append(f"instret: rtl={rtl.get('instret')} ref={ref['instret']}")
    if errors:
        print(f"FAIL {name}")
        for e in errors[:12]:
            print("    " + e)
    return not errors


# ---------------------------------------------------------------------------- random programs
ALU_R = ["add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and",
         "mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
ALU_I = ["addi", "slti", "sltiu", "xori", "ori", "andi"]
SHIFT_I = ["slli", "srli", "srai"]
LOADS, STORES = ["lb", "lh", "lw", "lbu", "lhu"], ["sb", "sh", "sw"]
BRANCHES = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
# s0 (x8) holds the data-window base and is never a destination
DEST = [r for r in range(1, 32) if r != 8]
INTERESTING = [0, 1, 2, -1, -2, 0x7fffffff, -0x80000000, 0x80, 0xff, 0x8000, 0xffff, 0x12345678]

# Installed by half the random programs: folds every trap's cause, value and address into
# x29-x31 (which the RTL and the model must agree on), skips the faulting instruction, and ends
# the program on its ecall by removing itself and calling ecall again.
TRAP_HANDLER = """
handler:
        csrr  x31, mcause
        csrr  x30, mtval
        csrr  x29, mepc
        li    x28, 11
        beq   x31, x28, h_exit
        addi  x29, x29, 4
        csrw  mepc, x29
        mret
h_exit: csrw  mtvec, x0
        ecall
"""


def trap_instruction(rng, reg, src):
    k = rng.randrange(9)
    if k == 0:
        op, size = rng.choice([("lh", 2), ("lhu", 2), ("lw", 4)])
        return f"{op} {reg()}, {rng.randrange(0, 1000, size) + rng.randrange(1, size)}(x8)"
    if k == 1:
        op, size = rng.choice([("sh", 2), ("sw", 4)])
        return f"{op} {src()}, {rng.randrange(0, 1000, size) + rng.randrange(1, size)}(x8)"
    if k == 2:
        return f".word {rng.choice([0, 0xFFFFFFFF, 0x00002073, 0x7C002073])}"  # illegal, incl. a csr op on 0x7C0
    if k == 3:
        return "ebreak"
    if k == 4:
        return f"jalr {reg()}, {rng.choice([2, 6, 10])}(x0)"                     # misaligned target
    if k == 5:
        return f"{rng.choice(['csrrw', 'csrrs', 'csrrc'])} {reg()}, {rng.choice(['mscratch', 'mtval', 'mcause'])}, {src()}"
    if k == 6:
        return f"{rng.choice(['csrrwi', 'csrrsi', 'csrrci'])} {reg()}, mscratch, {rng.randrange(32)}"
    if k == 7:
        return f"csrr {reg()}, {rng.choice(['mcause', 'mtval', 'mepc', 'misa', 'mstatus', 'mhartid', 'mscratch'])}"
    return f"csrrw {reg()}, cycle, {src()}"                                     # write to a read-only CSR


def random_program(rng, length=120, traps=False):
    lines = ["la x1, handler", "csrw mtvec, x1"] if traps else []
    lines.append(f"li x8, {DATA}")
    for r in DEST:
        v = rng.choice(INTERESTING) if rng.random() < 0.3 else rng.randint(-2**31, 2**31 - 1)
        lines.append(f"li x{r}, {v}")
    label = 0
    pending = []  # (label, instructions until it is placed)
    hot = DEST[:6]  # a few registers reused a lot, so results feed straight into the next instructions
    reg = lambda: f"x{rng.choice(hot if rng.random() < 0.6 else DEST)}"
    src = lambda: f"x{rng.choice(hot + [0] if rng.random() < 0.6 else list(range(32)))}"
    for _ in range(length):
        k = rng.random()
        if traps and rng.random() < 0.08:
            lines.append(trap_instruction(rng, reg, src))
        elif k < 0.45:
            lines.append(f"{rng.choice(ALU_R)} {reg()}, {src()}, {src()}")
        elif k < 0.60:
            lines.append(f"{rng.choice(ALU_I)} {reg()}, {src()}, {rng.randint(-2048, 2047)}")
        elif k < 0.67:
            lines.append(f"{rng.choice(SHIFT_I)} {reg()}, {src()}, {rng.randint(0, 31)}")
        elif k < 0.70:
            lines.append(f"{rng.choice(['lui', 'auipc'])} {reg()}, {rng.randint(0, 0xFFFFF)}")
        elif k < 0.80:
            op = rng.choice(LOADS)
            size = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}[op]
            lines.append(f"{op} {reg()}, {rng.randrange(0, 1024 - 4, size)}(x8)")
        elif k < 0.90:
            op = rng.choice(STORES)
            size = {"sb": 1, "sh": 2, "sw": 4}[op]
            lines.append(f"{op} {src()}, {rng.randrange(0, 1024 - 4, size)}(x8)")
        elif k < 0.97:
            lines.append(f"{rng.choice(BRANCHES)} {src()}, {src()}, L{label}")
            pending.append([label, rng.randint(1, 4)])
            label += 1
        else:
            lines.append(f"jal {reg()}, L{label}")
            pending.append([label, rng.randint(1, 4)])
            label += 1
        for p in pending:
            p[1] -= 1
        for p in [p for p in pending if p[1] <= 0]:
            lines.append(f"L{p[0]}:")
            pending.remove(p)
    lines += [f"L{p[0]}:" for p in pending]
    lines.append("ecall")
    if traps:
        lines.append(TRAP_HANDLER)
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--random", type=int, default=200, help="number of random programs")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    find_tools()
    BUILD.mkdir(parents=True, exist_ok=True)
    vvp = build_rtl()
    ok = True

    print("directed programs")
    images = ROOT / "sw" / "images"   # committed, so the board top and Dobby sims work after a clone
    images.mkdir(exist_ok=True)
    for src in sorted((ROOT / "sw" / "programs").glob("*.S")):
        image = Assembler().assemble(src.read_text())
        hexfile = images / (src.stem + ".hex")
        hexfile.write_text(to_hex(image))
        if src.stem == "demo":       # board demo loops forever
            continue
        rtl, ref = run_rtl(vvp, hexfile), run_iss(image)
        passed = compare(src.stem, rtl, ref, check_instret=src.stem not in TIMING_DEPENDENT)
        # again with a slow data bus: random request stalls and late answers must change nothing
        passed &= compare(src.stem + " (bus waits)", run_rtl(vvp, hexfile, waits=True), ref,
                          check_instret=src.stem not in TIMING_DEPENDENT)
        ok &= passed
        cpi = rtl["cycles"] / max(1, rtl["instret"])
        print(f"  {'ok  ' if passed else 'FAIL'} {src.stem:<8} {rtl['instret']:>7} instructions  "
              f"{rtl['cycles']:>7} cycles  CPI {cpi:.2f}   a0={rtl['regs'][10]}")

    print(f"random programs (seed {a.seed})")
    rng = random.Random(a.seed)
    failed = 0
    for n in range(a.random):
        text = random_program(rng, traps=n % 2 == 1)
        image = Assembler().assemble(text)
        hexfile = BUILD / "random.hex"
        hexfile.write_text(to_hex(image))
        if not compare(f"random #{n}", run_rtl(vvp, hexfile, waits=n % 4 >= 2), run_iss(image)):
            failed += 1
            (BUILD / f"random_fail_{n}.S").write_text(text)
    print(f"  {a.random - failed}/{a.random} random programs match the reference model")
    ok &= failed == 0
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
