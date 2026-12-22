"""Project model: a JSON `.dobby` file; all file paths are stored relative to it."""
import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import devices

HDL_EXT = {".v", ".sv", ".vh", ".svh", ".vhd", ".vhdl"}


@dataclass
class Project:
    path: Path
    name: str = "untitled"
    top: str = "top"
    sources: list = field(default_factory=list)
    testbenches: list = field(default_factory=list)
    constraints: list = field(default_factory=list)
    family: str = "iCE40"
    part: str = "up5k"
    package: str = "sg48"
    backend: str = "auto"      # auto | open | vendor
    freq_mhz: float = 12.0
    sim_top: str = "tb"
    sim_tool: str = "auto"     # auto | iverilog | verilator | ghdl
    cocotb_test: str = ""      # Python cocotb test file; when set, "sim" runs it instead of the testbench
    board: str = ""            # openFPGALoader board name, empty = auto-detect cable
    liberty: str = ""          # ASIC: standard-cell .lib
    clock_port: str = "clk"    # ASIC place & route: the clock input of the top module
    defines: list = field(default_factory=list)
    formal_mode: str = "prove"  # prove | bmc | cover
    formal_depth: int = 20

    @property
    def dir(self):
        return self.path.parent

    @property
    def build(self):
        return self.dir / "build"

    def abs(self, rel):
        return (self.dir / rel).resolve()

    def rel(self, p):
        p = Path(p).resolve()
        try:
            return p.relative_to(self.dir.resolve()).as_posix()
        except ValueError:
            return p.as_posix()

    @classmethod
    def load(cls, path):
        path = Path(path).resolve()
        data = json.loads(path.read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)} - {"path"}
        return cls(path=path, **{k: v for k, v in data.items() if k in known})

    def save(self):
        data = asdict(self)
        data.pop("path")
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def add_file(self, p):
        """Classify and add a file; returns the list it went into (or None if already present)."""
        r = self.rel(p)
        ext = Path(r).suffix.lower()
        if ext in HDL_EXT:
            name = Path(r).stem.lower()
            target = self.testbenches if (name.startswith("tb") or name.endswith("_tb") or "/sim/" in f"/{r}") \
                else self.sources
        else:
            target = self.constraints
        if r in self.sources + self.testbenches + self.constraints:
            return None
        target.append(r)
        return target

    def remove_file(self, r):
        for lst in (self.sources, self.testbenches, self.constraints):
            if r in lst:
                lst.remove(r)

    @property
    def kind(self):
        if self.backend == "vendor":
            return "vendor"
        k = devices.flow_kind(self.family)
        return "open" if self.backend == "open" and k == "open" else k


BLINKY = """// Blinky: divides the input clock and drives an LED from the top counter bit.
module top #(parameter WIDTH = 24) (
    input  wire clk,
    output wire led
);
    reg [WIDTH-1:0] count = 0;
    always @(posedge clk) count <= count + 1'b1;
    assign led = count[WIDTH-1];
endmodule
"""

TB = """`timescale 1ns/1ps
module tb;
    reg clk = 0;
    wire led;
    always #5 clk = ~clk;
    top #(.WIDTH(4)) dut (.clk(clk), .led(led));
    initial begin
        #2000;
        $display("led toggled, sim done at %0t", $time);
        $finish;
    end
endmodule
"""

BLINKY_DIFF = """// Blinky for boards with a differential system clock: binary counter on 8 LEDs.
module top #(parameter WIDTH = 27) (
    input  wire       clk_p,
    input  wire       clk_n,
    output wire [7:0] led
);
    wire clk;
`ifdef SYNTHESIS
    IBUFDS clk_ibuf (.I(clk_p), .IB(clk_n), .O(clk));
`else
    assign clk = clk_p;  // behavioural simulation: no vendor primitive models needed
`endif
    reg [WIDTH-1:0] count = 0;
    always @(posedge clk) count <= count + 1'b1;
    assign led = count[WIDTH-1 -: 8];
endmodule
"""

TB_DIFF = """`timescale 1ns/1ps
module tb;
    reg clk = 0;
    wire [7:0] led;
    always #4 clk = ~clk;
    top #(.WIDTH(10)) dut (.clk_p(clk), .clk_n(~clk), .led(led));
    initial begin
        #20000;
        $display("led = %b, sim done at %0t", led, $time);
        $finish;
    end
endmodule
"""

_ZCU102_LEDS = ["AG14", "AF13", "AE13", "AJ14", "AJ15", "AH13", "AH14", "AL12"]  # GPIO_LED_0..7 (public schematic)

# Board presets: device + pin-out (+ RTL when the board needs a different top, e.g. a differential clock).
# `loader` is the openFPGALoader board name.
BOARDS = {
    "icebreaker": dict(family="iCE40", part="up5k", package="sg48", freq=12.0, loader="icebreaker",
                       cons=("pins.pcf", "# iCEBreaker\nset_io clk 35\nset_io led 11\n")),
    "ulx3s": dict(family="ECP5", part="25k", package="CABGA381", freq=25.0, loader="ulx3s",
                  cons=("pins.lpf", '# ULX3S\nLOCATE COMP "clk" SITE "G2";\nIOBUF PORT "clk" IO_TYPE=LVCMOS33;\n'
                        'FREQUENCY PORT "clk" 25 MHZ;\nLOCATE COMP "led" SITE "B2";\n'
                        'IOBUF PORT "led" IO_TYPE=LVCMOS33;\n')),
    "crosslink-nx-evn": dict(family="Nexus", part="LIFCL-40-9BG400C", package="", freq=12.0, loader="",
                             cons=("pins.pdc", "# CrossLink-NX Evaluation Board\n"
                                   "ldc_set_location -site {L13} [get_ports clk]\n"
                                   "ldc_set_location -site {E17} [get_ports led]\n")),
    "tangnano9k": dict(family="Gowin", part="GW1NR-LV9QN88PC6/I5", package="", freq=27.0, loader="tangnano9k",
                       cons=("pins.cst", '// Tang Nano 9K\nIO_LOC "clk" 52;\nIO_PORT "clk" IO_TYPE=LVCMOS33;\n'
                             'IO_LOC "led" 10;\nIO_PORT "led" IO_TYPE=LVCMOS18;\n')),
    "arty-a7-35": dict(family="Artix-7", part="xc7a35ticsg324-1L", package="", freq=100.0, loader="arty_a7_35t",
                       cons=("pins.xdc", "# Arty A7-35\n"
                             "set_property -dict {PACKAGE_PIN E3 IOSTANDARD LVCMOS33} [get_ports clk]\n"
                             "create_clock -period 10.000 -name clk [get_ports clk]\n"
                             "set_property -dict {PACKAGE_PIN H5 IOSTANDARD LVCMOS33} [get_ports led]\n")),
    "zcu102": dict(family="Zynq UltraScale+", part="xczu9eg-ffvb1156-2-e", package="", freq=125.0, loader="",
                   rtl=BLINKY_DIFF, tb=TB_DIFF,
                   cons=("pins.xdc", "# ZCU102: 125 MHz LVDS system clock, GPIO_LED_0..7\n"
                         "set_property -dict {PACKAGE_PIN G21 IOSTANDARD LVDS_25} [get_ports clk_p]\n"
                         "set_property -dict {PACKAGE_PIN F21 IOSTANDARD LVDS_25} [get_ports clk_n]\n"
                         "create_clock -period 8.000 -name clk_125 [get_ports clk_p]\n" +
                         "".join(f"set_property -dict {{PACKAGE_PIN {pin} IOSTANDARD LVCMOS33}} "
                                 f"[get_ports {{led[{i}]}}]\n" for i, pin in enumerate(_ZCU102_LEDS)))),
}
FAMILY_BOARD = {b["family"]: name for name, b in BOARDS.items()}  # default board per family
CONSTRAINTS = {fam: BOARDS[name]["cons"] for fam, name in FAMILY_BOARD.items()}


def create(directory, name, family="iCE40", part=None, package=None, template=True, board=None):
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    b = BOARDS[board] if board else None
    if b:
        family, part, package = b["family"], b["part"], b["package"]
    fam = devices.family(family)
    part = part or next(iter(fam["parts"]))
    package = package if package is not None else fam["parts"].get(part, [""])[0]
    p = Project(path=(d / f"{name}.dobby").resolve(), name=name, family=family, part=part, package=package)
    if not b and FAMILY_BOARD.get(family) and part == BOARDS[FAMILY_BOARD[family]]["part"]:
        b = BOARDS[FAMILY_BOARD[family]]  # default part: use its well-known board's pin-out
    if b:
        p.freq_mhz, p.board = b["freq"], b["loader"]
    elif fam.get("vendor_tool") or family == "ASIC":
        p.freq_mhz = 100.0
    if template:
        (d / "rtl").mkdir(exist_ok=True)
        (d / "sim").mkdir(exist_ok=True)
        (d / "rtl" / "top.v").write_text(b.get("rtl", BLINKY) if b else BLINKY)
        (d / "sim" / "tb.v").write_text(b.get("tb", TB) if b else TB)
        p.sources, p.testbenches = ["rtl/top.v"], ["sim/tb.v"]
        fname, text = b["cons"] if b else (f"timing{fam['cons']}", "create_clock -period 10.0 [get_ports clk]\n"
                                            if fam["cons"] in (".sdc", ".xdc") else "")
        if text:
            (d / "constraints").mkdir(exist_ok=True)
            (d / "constraints" / fname).write_text(text)
            p.constraints = [f"constraints/{fname}"]
    p.save()
    return p


# Example projects shipped with Dobby (dobby/examples/<key>), richest first.
EXAMPLES = {
    "hedwig": ("Hedwig", "RISC-V CPU + NPU system-on-chip",
               "The BZBZ CPU and the Clanker NPU on one bus; with DMA the NPU does a matrix multiply 71x "
               "faster than an optimised CPU loop, end to end"),
    "bzbz": ("BZBZ", "6-stage RISC-V RV32IM CPU",
             "Pipelined RISC-V CPU with forwarding, machine-mode traps and interrupts, multiply/divide, its own "
             "assembler, a reference simulator and a CoreMark port (2.42 CoreMark/MHz)"),
    "clanker": ("Clanker", "8x8 int8 AI accelerator (NPU)",
                "Systolic-array matrix engine: 64 multiply-accumulates per cycle, DMA, bias, ReLU and requantize"),
}
EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


def install_example(key, dest_root):
    """Copy example `key` into dest_root/<Name> (or <Name>-2, -3 ... if taken); returns its .dobby path."""
    import shutil
    name = EXAMPLES[key][0]
    src = EXAMPLES_DIR / key
    dest, n = Path(dest_root) / name, 2
    while dest.exists():
        dest, n = Path(dest_root) / f"{name}-{n}", n + 1
    shutil.copytree(src, dest)
    return next(dest.glob("*.dobby"))
