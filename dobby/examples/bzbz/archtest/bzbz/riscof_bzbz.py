"""RISCOF DUT plugin for BZBZ: compile each test with GCC, run it on the RTL in Icarus Verilog and
write the signature region to <test dir>/DUT-bzbz.signature."""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from riscof.pluginTemplate import pluginTemplate

ROOT = Path(__file__).resolve().parents[2]       # the BZBZ repository
RAM_WORDS = 1 << 20                              # 4 MiB: jal-01 alone is 1.8 MB


class bzbz(pluginTemplate):
    __model__ = "bzbz"
    __version__ = "1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        config = kwargs.get("config")
        self.pluginpath = os.path.abspath(config["pluginpath"])
        self.isa_spec = os.path.abspath(config["ispec"])
        self.platform_spec = os.path.abspath(config["pspec"])
        self.jobs = int(config.get("jobs", os.cpu_count() or 1))

    def initialise(self, suite, work_dir, archtest_env):
        self.work_dir = work_dir
        self.cc = ["riscv32-unknown-elf-gcc", "-march=rv32im_zicsr", "-mabi=ilp32", "-static", "-mcmodel=medany",
                   "-fvisibility=hidden", "-nostdlib", "-nostartfiles", "-T", f"{self.pluginpath}/env/link.ld",
                   "-I", f"{self.pluginpath}/env/", "-I", archtest_env]

    def build(self, isa_yaml, platform_yaml):
        self.vvp = Path(self.work_dir) / "bzbz_tb.vvp"
        rtl = sorted(str(p) for p in (ROOT / "rtl").glob("*.v") if p.name != "bzbz_top.v")
        subprocess.run(["iverilog", "-g2012", "-I", str(ROOT / "rtl"), "-DTB_ARCHTEST", f"-DTB_RAM_WORDS={RAM_WORDS}",
                        "-s", "tb", "-o", str(self.vvp), str(ROOT / "sim" / "tb_bzbz.v"), *rtl], check=True)

    def run_one(self, entry):
        test_dir = Path(entry["work_dir"])
        elf = test_dir / "dut.elf"
        subprocess.run([*self.cc, entry["test_path"], "-o", str(elf), *(f"-D{m}" for m in entry["macros"])],
                       check=True, cwd=test_dir)
        binary = test_dir / "dut.bin"
        subprocess.run(["riscv32-unknown-elf-objcopy", "-O", "binary", str(elf), str(binary)], check=True)
        data = binary.read_bytes()
        data += bytes(-len(data) % 4)
        hexfile = test_dir / "dut.hex"
        hexfile.write_text("".join(f"{int.from_bytes(data[i:i + 4], 'little'):08x}\n" for i in range(0, len(data), 4)))
        syms = {}
        for line in subprocess.run(["riscv32-unknown-elf-nm", str(elf)], capture_output=True, text=True).stdout.split("\n"):
            parts = line.split()
            if len(parts) == 3:
                syms[parts[2]] = parts[0]
        sig = test_dir / (self.name[:-1] + ".signature")
        with open(test_dir / "dut.log", "w") as log:
            subprocess.run(["vvp", "-n", str(self.vvp), f"+prog={hexfile}", "+max=20000000",
                            f"+sig_begin={syms['begin_signature']}", f"+sig_end={syms['end_signature']}",
                            f"+sig_file={sig}"], stdout=log, stderr=subprocess.STDOUT, cwd=test_dir)

    def runTests(self, testList):
        with ThreadPoolExecutor(self.jobs) as pool:
            list(pool.map(self.run_one, testList.values()))
