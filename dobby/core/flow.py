"""Flow engine: turns a project + step name into tool invocations and runs them.

Each step's plan is a list whose items are either an argv list (argv[0] is a tool
name resolved through tools.find) or a callable(log) for in-process work.
The GUI and the CLI share this exact code path.
"""
import os
import re
import subprocess
import time
from pathlib import Path

from . import devices, power, tools, vendor

STEPS = {
    "lint": "Lint / elaborate RTL",
    "sim": "Behavioral simulation",
    "postsim": "Post-synthesis (gate-level) simulation",
    "formal": "Formal verification (SymbiYosys)",
    "rtl": "Elaborated netlist (schematic)",
    "synth": "Synthesis",
    "pnr": "Implementation (place & route)",
    "bitstream": "Generate bitstream",
    "program": "Program device",
    "power": "Power estimate",
    "vendor": "Run full flow in vendor tool",
}
BUILD_ALL = ["synth", "pnr", "bitstream"]


class FlowError(Exception):
    pass


def _q(p):
    return f'"{Path(p).as_posix()}"'


def _hdl(proj, files, exts):
    return [f for f in files if Path(f).suffix.lower() in exts]


def _incdirs(proj):
    """-I flags: the project root plus every folder holding a source, so `include "x.vh"` just works."""
    dirs = dict.fromkeys(["."] + [Path(f).parent.as_posix() or "." for f in proj.sources + proj.testbenches])
    return [f"-I{d}" for d in dirs]


def _read_script(proj):
    v = _hdl(proj, proj.sources, {".v", ".sv"})
    vh = _hdl(proj, proj.sources, {".vhd", ".vhdl"})
    if not v and not vh:
        raise FlowError("no design sources in project")
    defs = " ".join(f"-D{d}" for d in proj.defines)
    lines = []
    # Yosys's own parser rejects common SystemVerilog (packages, typed declarations, structs);
    # the slang frontend in OSS CAD Suite elaborates it, so use it whenever there is a .sv file.
    if any(Path(f).suffix.lower() == ".sv" for f in v) and tools.yosys_plugin("slang"):
        # read_slang takes quotes on its own command line literally, but a -F command file
        # handles them, so paths with spaces go through there
        proj.build.mkdir(parents=True, exist_ok=True)
        # absolute: slang reads paths in a command file relative to the file itself
        args = [f'"{proj.abs(f).as_posix()}"' for f in v] + [f'-I"{proj.abs(d[2:]).as_posix()}"' for d in _incdirs(proj)]
        args += [f'-D{d}' for d in proj.defines]
        (proj.build / "slang.f").write_text("\n".join(args) + "\n")
        lines.append("plugin -i slang")
        lines.append("log Dobby: SystemVerilog frontend: slang")
        lines.append(f"read_slang --top {proj.top} -F build/slang.f")
    elif v:
        lines.append("log Dobby: Verilog frontend: read_verilog -sv")
        lines.append(f"read_verilog -sv {defs} {' '.join(_incdirs(proj))} " + " ".join(_q(f) for f in v))
    if vh:  # needs the yosys-ghdl plugin (bundled with OSS CAD Suite on Linux/macOS)
        lines.append("plugin -i ghdl")
        lines.append(f"ghdl --std=08 {' '.join(_q(f) for f in vh)} -e {proj.top}")
    return lines


def _ys(proj, name, lines):
    proj.build.mkdir(parents=True, exist_ok=True)
    p = proj.build / name
    p.write_text("\n".join(lines) + "\n")
    return ["yosys", "-l", f"build/{name[:-3]}.log", "-s", f"build/{name}"]


def _cons(proj, *exts):
    return [c for c in proj.constraints if Path(c).suffix.lower() in exts]


# Runs in the user's Python (the one with cocotb installed), so it also works from the frozen app.
COCOTB_SCRIPT = r"""
import json, shutil, subprocess, sys
from pathlib import Path
try:
    from cocotb_tools.runner import get_results, get_runner
except ImportError:
    sys.exit("cocotb is not installed in this Python (pip install cocotb)")
c = json.loads(sys.argv[1])
build = Path(c["build_dir"])
runner = get_runner(c["sim"])
runner.build(sources=c["sources"], hdl_toplevel=c["top"], includes=c["includes"], build_dir=build,
             waves=True, timescale=("1ns", "1ps"), always=True)
results = runner.test(hdl_toplevel=c["top"], test_module=c["module"], test_dir=c["test_dir"],
                      build_dir=build, waves=True)
total, failed = get_results(results)
waves = sorted(build.glob("*.fst")) + sorted(build.glob("*.vcd"))
if waves and waves[0].suffix == ".fst" and shutil.which("fst2vcd"):
    subprocess.run(["fst2vcd", "-f", str(waves[0]), "-o", c["vcd"]], check=False)
elif waves:
    shutil.copy(waves[0], c["vcd"])
print(f"cocotb: {total - failed}/{total} tests passed")
sys.exit(1 if failed or not total else 0)
"""


def _cocotb_plan(proj):
    import json
    test = Path(proj.cocotb_test)
    if not proj.abs(test).exists():
        raise FlowError(f"cocotb test file {proj.cocotb_test} not found")
    py = tools.cocotb_python()
    if not py:
        raise FlowError("no Python with cocotb found: pip install cocotb (OSS CAD Suite on Linux/macOS has it)")
    if "WindowsApps" in py:
        raise FlowError("cocotb cannot use the Microsoft Store build of Python: the simulator is not allowed to "
                        "load its python DLL. Install Python from python.org, then pip install cocotb.")
    proj.build.mkdir(parents=True, exist_ok=True)
    script = proj.build / "cocotb_run.py"
    script.write_text(COCOTB_SCRIPT)
    cfg = {"sim": "verilator" if proj.sim_tool == "verilator" else "icarus", "top": proj.top,
           "sources": [str(proj.abs(f)) for f in _hdl(proj, proj.sources, {".v", ".sv"})],
           "includes": [str(proj.abs(d[2:])) for d in _incdirs(proj)], "build_dir": str(proj.build / "cocotb"),
           "module": test.stem, "test_dir": str(proj.abs(test).parent), "vcd": str(proj.build / "sim.vcd")}
    return [[py, "build/cocotb_run.py", json.dumps(cfg)]]


def _sim_plan(proj):
    tbs = proj.testbenches
    files = proj.sources + tbs
    tool = proj.sim_tool
    if tool == "auto":
        tool = "ghdl" if _hdl(proj, files, {".vhd", ".vhdl"}) else "iverilog"
    proj.build.mkdir(parents=True, exist_ok=True)  # simulator output and the testbench's own $dumpfile
    vcd = proj.build / "sim.vcd"
    if tool == "ghdl":
        g = ["--std=08", "--workdir=build"]
        return [["ghdl", "-a", *g, *files], ["ghdl", "-e", *g, proj.sim_top],
                ["ghdl", "-r", *g, proj.sim_top, f"--vcd={vcd.as_posix()}"]]
    if tool == "verilator":  # testbench must call $dumpfile/$dumpvars itself
        obj = "build/obj_dir"
        return [["verilator", "--binary", "--trace", "-Wno-fatal", "-j", "0", "--top-module", proj.sim_top,
                 "-Mdir", obj, *files], [str(proj.build / "obj_dir" / f"V{proj.sim_top}")]]
    # iverilog: inject a dump module unless the testbench already dumps somewhere
    argv = ["iverilog", "-g2012", "-o", "build/sim.vvp", *_incdirs(proj), *(f"-D{d}" for d in proj.defines),
            "-s", proj.sim_top]
    if not _dumpfile(proj):
        dump = proj.build / "dobby_dump.v"
        proj.build.mkdir(parents=True, exist_ok=True)
        dump.write_text(f'module dobby_dump; initial begin $dumpfile("{vcd.as_posix()}"); '
                        f"$dumpvars(0, {proj.sim_top}); end endmodule\n")
        argv += ["-s", "dobby_dump", "build/dobby_dump.v"]
    return [argv + files, ["vvp", "-n", "build/sim.vvp"]]


def _dumpfile(proj):
    for tb in proj.testbenches:
        try:
            m = re.search(r'\$dumpfile\s*\(\s*"([^"]+)"', proj.abs(tb).read_text(errors="replace"))
        except OSError:
            continue
        if m:
            return m.group(1)
    return None


# Yosys primitive simulation models per synthesis family
_SIM_LIBS = {"synth_ice40": ["ice40/cells_sim.v"], "synth_ecp5": ["ecp5/cells_sim.v"],
             "synth_nexus": ["nexus/cells_sim.v"], "synth_gowin": ["gowin/cells_sim.v"],
             "synth_xilinx": ["xilinx/cells_sim.v"], "synth": ["simcells.v", "simlib.v"], "asic": ["simcells.v"]}


def _postsim_plan(proj):
    if not proj.testbenches:
        raise FlowError("no simulation sources (testbench) in project")
    netlist = proj.build / f"{proj.top}_netlist.v"
    if not netlist.exists():
        raise FlowError("no synthesized netlist — run synthesis first")
    for tb in proj.testbenches:
        text = proj.abs(tb).read_text(errors="replace") if proj.abs(tb).exists() else ""
        if re.search(r"\b" + re.escape(proj.top) + r"\s*#\s*\(", text):
            raise FlowError(f"{tb} overrides parameters of '{proj.top}', but a synthesized netlist has none. "
                            f"Use a testbench without #(...) overrides (or change the defaults) for gate-level sim.")
    if proj.family == "ASIC" and proj.liberty:
        raise FlowError("gate-level simulation with a liberty library needs the PDK's Verilog cell models")
    yosys = tools.find("yosys")
    if not yosys:
        raise FlowError("yosys not found (needed for its primitive simulation models)")
    share = Path(yosys).resolve().parent.parent / "share" / "yosys"
    libs = [share / l for l in _SIM_LIBS[devices.family(proj.family)["synth"].split()[0]]]
    missing = [str(l) for l in libs if not l.exists()]
    if missing:
        raise FlowError(f"simulation models not found: {missing}")
    vcd = proj.build / "postsim.vcd"
    dump = proj.build / "dobby_dump_post.v"
    dump.write_text(f'module dobby_dump; initial begin $dumpfile("{vcd.as_posix()}"); '
                    f"$dumpvars(0, {proj.sim_top}); end endmodule\n")
    return [["iverilog", "-g2012", "-o", "build/postsim.vvp", "-grelative-include", "-DNO_ICE40_DEFAULT_ASSIGNMENTS", *_incdirs(proj),
             "-s", proj.sim_top, "-s", "dobby_dump", str(dump), netlist.as_posix(),
             *(l.as_posix() for l in libs), *proj.testbenches],
            ["vvp", "-n", "build/postsim.vvp"]]


def _formal_plan(proj):
    files = _hdl(proj, proj.sources, {".v", ".sv"})
    if not files:
        raise FlowError("formal verification needs Verilog/SystemVerilog sources with assertions")
    mode = proj.formal_mode if proj.formal_mode in ("prove", "bmc", "cover") else "prove"
    sby = proj.build / "formal.sby"
    proj.build.mkdir(parents=True, exist_ok=True)
    sby.write_text("\n".join([
        "[options]", f"mode {mode}", f"depth {int(proj.formal_depth)}", "",
        "[engines]", "smtbmc yices", "",
        "[script]", *(f"read -formal {Path(f).name}" for f in files), f"prep -top {proj.top}", "",
        "[files]", *(proj.abs(f).as_posix() for f in files), ""]))
    return [["sby", "-f", "build/formal.sby"]]


def formal_trace(proj):
    """Newest counterexample/cover trace from the last formal run, or None."""
    traces = sorted((proj.build / "formal").rglob("*.vcd"), key=lambda p: p.stat().st_mtime)
    return traces[-1] if traces else None


def vcd_path(proj):
    d = _dumpfile(proj)
    return proj.abs(d) if d else proj.build / "sim.vcd"


def _synth_plan(proj):
    fam = devices.family(proj.family)
    top = proj.top
    lines = _read_script(proj)  # synth_* runs hierarchy -check itself, after loading vendor primitives
    if fam["synth"] == "asic":
        lib = proj.abs(proj.liberty) if proj.liberty else None
        lines.append(f"synth -top {top} -flatten")
        if lib:
            lines += [f"dfflibmap -liberty {_q(lib)}", f"abc -liberty {_q(lib)}", "opt_clean",
                      f"tee -q -o build/stat.json stat -json -liberty {_q(lib)}"]
        else:
            lines += ["abc -g cmos2", "opt_clean", "tee -q -o build/stat.json stat -json -tech cmos"]
    else:
        cmd = fam["synth"]
        if proj.family == "Gowin":
            gf = devices.gowin_family(proj.part).lower()
            cmd += " -family " + ("gw5a" if gf.startswith("gw5") else "gw2a" if gf.startswith("gw2") else "gw1n")
        lines += [f"{cmd} -top {top}", "tee -q -o build/stat.json stat -json"]
    lines += [f"write_json build/{top}.json", f"write_verilog -noattr build/{top}_netlist.v",
              "tee -q -o build/utilization.rpt stat"]
    return [_ys(proj, "synth.ys", lines)]


# ASIC presets -> (LibreLane PDK, standard-cell library)
ASIC_PDKS = {"sky130_fd_sc_hd": ("sky130A", "sky130_fd_sc_hd"),
             "gf180mcu_fd_sc_mcu7t5v0": ("gf180mcuD", "gf180mcu_fd_sc_mcu7t5v0"),
             "ihp-sg13g2": ("ihp-sg13g2", "sg13g2_stdcell")}


LIBRELANE_IMAGE = "ghcr.io/librelane/librelane:3.0.19"


def _asic_pnr_plan(proj):
    """RTL to GDS with LibreLane (OpenROAD, Magic, KLayout, Netgen). Runs natively when LibreLane and
    OpenROAD are installed, otherwise in LibreLane's Docker image; the PDK is fetched on first use."""
    import json
    if proj.part not in ASIC_PDKS:
        raise FlowError(f"no place & route for '{proj.part}': pick a PDK preset ({', '.join(ASIC_PDKS)})")
    ll, docker = tools.find("librelane"), tools.find("docker")
    native = bool(ll and tools.find("openroad"))
    if not native and not docker:
        raise FlowError("ASIC place & route needs Docker (for LibreLane's image) or a native LibreLane with "
                        "OpenROAD; on Windows, run Dobby inside WSL")
    pdk, scl = ASIC_PDKS[proj.part]
    work = proj.build / "asic"
    work.mkdir(parents=True, exist_ok=True)
    cfg = {"DESIGN_NAME": proj.top, "VERILOG_FILES": [str(proj.abs(f)) for f in _hdl(proj, proj.sources, {".v", ".sv"})],
           "CLOCK_PORT": proj.clock_port, "CLOCK_PERIOD": round(1000 / proj.freq_mhz, 3)}
    (work / "config.json").write_text(json.dumps(cfg, indent=2))
    flow_args = ["--pdk", pdk, "--scl", scl, "--run-tag", "dobby", "--overwrite", "build/asic/config.json"]
    if native:
        argv = [ll, *flow_args]
    else:
        # not LibreLane's --dockerized: that asks Docker for a terminal, and Dobby runs tools through pipes
        pdk_root = Path.home() / ".dobby" / "pdk"
        pdk_root.mkdir(parents=True, exist_ok=True)
        user = [] if os.name == "nt" else ["-u", f"{os.getuid()}:{os.getgid()}"]
        d = str(proj.dir.resolve())
        argv = [docker, "run", "--rm", *user, "-e", "HOME=/tmp", "-v", f"{d}:{d}", "-w", d,
                "-v", f"{pdk_root}:/pdk", LIBRELANE_IMAGE, "librelane", "--pdk-root", "/pdk", *flow_args]

    def report(log):
        final = work / "runs" / "dobby" / "final"
        gds = sorted((final / "gds").glob("*.gds")) if final.exists() else []
        if not gds:
            raise FlowError("LibreLane finished without a GDS (see the log above)")
        log(f"GDS: {gds[0]}")
        try:
            m = json.loads((final / "metrics.json").read_text())
        except (OSError, ValueError):
            return
        for key, label in (("design__instance__count", "cells"), ("design__die__bbox", "die (um)"),
                           ("timing__setup__ws", "setup slack (ns)"), ("route__drc_errors", "routing DRC"),
                           ("magic__drc_error__count", "Magic DRC"), ("klayout__drc_error__count", "KLayout DRC"),
                           ("design__lvs_error__count", "LVS errors")):
            if key in m:
                log(f"  {label:<18} {m[key]}")
    return [argv, report]


def _pnr_plan(proj):
    if proj.family == "ASIC":
        return _asic_pnr_plan(proj)
    fam = devices.family(proj.family)
    pnr, top, f = fam.get("pnr"), proj.top, f"{proj.freq_mhz:g}"
    if not pnr:
        raise FlowError(f"{proj.family} has no open-source place & route; use the 'vendor' step "
                        f"({fam.get('vendor_tool') or 'no vendor bridge'})")
    js, rep = f"build/{top}.json", "build/report.json"
    common = ["--json", js, "--report", rep, "--freq", f, "-l", "build/pnr.log"]
    if pnr == "ice40":
        c = _cons(proj, ".pcf")
        return [["nextpnr-ice40", f"--{proj.part}", "--package", proj.package, *common,
                 "--asc", f"build/{top}.asc", *(["--pcf", c[0]] if c else ["--pcf-allow-unconstrained"])]]
    if pnr == "ecp5":
        c = _cons(proj, ".lpf")
        return [["nextpnr-ecp5", f"--{proj.part}", "--package", proj.package, *common,
                 "--textcfg", f"build/{top}.config", *(["--lpf", c[0]] if c else ["--lpf-allow-unconstrained"])]]
    if pnr == "nexus":
        c = _cons(proj, ".pdc")
        return [["nextpnr-nexus", "--device", proj.part, *common, "--fasm", f"build/{top}.fasm",
                 *(["--pdc", c[0]] if c else [])]]
    if pnr == "gowin":
        c = _cons(proj, ".cst")
        return [["nextpnr-himbaechel", "--device", proj.part,
                 "--vopt", f"family={devices.gowin_family(proj.part)}", *common, "--write", f"build/{top}_pnr.json",
                 *(["--vopt", f"cst={c[0]}"] if c else [])]]
    if pnr == "xilinx":  # 7-series: nextpnr-xilinx + Project X-Ray database
        xp = _xray_part(proj)
        chipdb = tools.data_dir("chipdb")
        if not chipdb or not (chipdb / f"{xp['device']}.bin").exists():
            raise FlowError(f"no nextpnr-xilinx chip database for {xp['device']} (expected chipdb/{xp['device']}.bin; "
                            f"generate it with nextpnr-xilinx's bbaexport.py + bbasm)")
        c = _cons(proj, ".xdc")
        return [["nextpnr-xilinx", "--chipdb", str(chipdb / f"{xp['device']}.bin"), *common,
                 "--fasm", f"build/{top}.fasm", *(["--xdc", c[0]] if c else [])]]
    raise FlowError(f"unsupported pnr backend {pnr}")


def _xray_part(proj):
    from ..bitstream import xc7
    root = tools.data_dir("prjxray-db")
    if not root:
        raise FlowError("Project X-Ray database not found (install prjxray-db into ~/.dobby/prjxray-db)")
    try:
        return xc7.find_part(root, proj.part)
    except KeyError as e:
        raise FlowError(str(e)) from None


def bitstream_path(proj):
    pnr, top = devices.family(proj.family).get("pnr"), proj.top
    ext = {"ice40": "bin", "ecp5": "bit", "nexus": "bit", "gowin": "fs", "xilinx": "bit"}.get(pnr)
    if proj.kind == "vendor":
        tool = devices.family(proj.family).get("vendor_tool")
        ext = {"vivado": "bit", "quartus": "sof", "gowin": "fs"}.get(tool, "bit")
        return proj.build / tool / f"{top}.{ext}"
    return proj.build / f"{top}.{ext}" if ext else None


def _bit_plan(proj):
    pnr, top = devices.family(proj.family).get("pnr"), proj.top
    if not pnr:
        raise FlowError("bitstream generation needs an open-flow family (vendor families: use the 'vendor' step)")
    out = f"build/{top}.{bitstream_path(proj).suffix[1:]}"
    if pnr == "ice40":
        return [["icepack", f"build/{top}.asc", out]]
    if pnr == "ecp5":
        return [["ecppack", "--compress", f"build/{top}.config", out]]
    if pnr == "nexus":
        return [["prjoxide", "pack", f"build/{top}.fasm", out]]
    if pnr == "xilinx":
        def pack(log):  # Dobby's own FASM -> frames -> bitstream (frame map, ECC, CRC all Dobby's)
            from ..bitstream import xc7
            from ..bitstream.frames import Device
            xp = _xray_part(proj)
            frames, unknown = xc7.XrayDB(xp["family_dir"], xp["fabric"]).fasm_to_frames(
                (proj.dir / f"build/{top}.fasm").read_text())
            if unknown:
                raise FlowError(f"{len(unknown)} FASM features not in the X-Ray database, e.g. {unknown[:3]}")
            Device.from_xray(xp["part_json"], proj.part).new_bitstream(frames).save(proj.dir / out)
            log(f"Dobby wrote {out} ({len(frames)} configured frames)")
        return [pack]
    return [["gowin_pack", "-d", devices.gowin_family(proj.part), "-o", out, f"build/{top}_pnr.json"]]


def _program_plan(proj):
    bit = bitstream_path(proj)
    if not bit or not bit.exists():
        raise FlowError("no bitstream yet — run 'bitstream' first")
    return [["openFPGALoader", *(["-b", proj.board] if proj.board else []), str(bit)]]


def _power_plan(proj):
    def run(log):
        try:
            log(power.write_report(proj, power.estimate(proj)))
        except RuntimeError as e:
            raise FlowError(str(e)) from None
    return [run]


def _lint_plan(proj):
    v = _hdl(proj, proj.sources, {".v", ".sv"})
    vb = tools.find("verilator_bin") or tools.find("verilator")
    if v and vb:
        return [[vb, "--lint-only", "-Wall", "-Wno-DECLFILENAME", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM",
                 "--top-module", proj.top, *_incdirs(proj), *v]]
    return [_ys(proj, "lint.ys", _read_script(proj) + [f"hierarchy -check -top {proj.top}", "proc", "check"])]


def plan(proj, step):
    if step == "lint":
        return _lint_plan(proj)
    if step == "sim" and proj.cocotb_test:
        return _cocotb_plan(proj)
    if step == "sim":
        if not proj.testbenches:
            raise FlowError("no simulation sources (testbench) in project")
        return _sim_plan(proj)
    if step == "postsim":
        return _postsim_plan(proj)
    if step == "formal":
        return _formal_plan(proj)
    if step == "rtl":
        # no -check: vendor primitives (PLLs, IO buffers) stay as black-box cells in the schematic
        return [_ys(proj, "rtl.ys", _read_script(proj) + [f"hierarchy -top {proj.top}", "proc", "opt_clean",
                                                          "write_json build/rtl.json"])]
    if step == "synth":
        return _synth_plan(proj)
    if step == "pnr":
        return _pnr_plan(proj)
    if step == "bitstream":
        return _bit_plan(proj)
    if step == "program":
        return _program_plan(proj)
    if step == "power":
        return _power_plan(proj)
    if step == "vendor":
        return [vendor.command(proj)]
    raise FlowError(f"unknown step {step!r}; steps: {', '.join(STEPS)}")


def steps_for(proj, step):
    """Expand 'build' into the steps the project's flow kind supports."""
    if step != "build":
        return [step]
    return {"open": BUILD_ALL, "vendor": ["vendor"], "asic": ["synth", "power"]}.get(proj.kind, ["synth"])


class Runner:
    """Runs steps sequentially; cancel() is safe to call from another thread."""

    def __init__(self, proj, log=print):
        self.proj, self.log = proj, log
        self.proc = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        if self.proc and self.proc.poll() is None:
            self.proc.kill()

    def exec(self, argv, env=None):
        """Run one tool, streaming its output to the log. Raises FlowError on failure."""
        exe = argv[0] if os.path.isabs(argv[0]) else tools.find(argv[0])
        if not exe or not os.path.exists(exe):
            raise FlowError(f"'{argv[0]}' not found. Install OSS CAD Suite (or the vendor tool) and "
                            f"add it under Tools > Settings > Tool directories.")
        self.log("$ " + " ".join(argv))
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.proc = subprocess.Popen([exe, *argv[1:]], cwd=self.proj.dir, env=env or tools.env(), text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, errors="replace", creationflags=flags)
        for line in self.proc.stdout:
            self.log(line.rstrip("\n"))
        rc = self.proc.wait()
        if self.cancelled:
            raise FlowError("cancelled")
        if rc:
            raise FlowError(f"{Path(exe).name} exited with code {rc}")

    def run_command(self, argv):
        """Console entry point: run an arbitrary tool in the project directory."""
        try:
            self.exec(argv)
            return True
        except FlowError as e:
            self.log(f"ERROR: {e}")
            return False
        finally:
            self.proc = None

    def run(self, steps):
        env = tools.env()
        for step in [s for st in steps for s in steps_for(self.proj, st)]:
            t0 = time.time()
            self.log(f"===== {STEPS.get(step, step)} [{step}] =====")
            try:
                items = plan(self.proj, step)
                for item in items:
                    if self.cancelled:
                        raise FlowError("cancelled")
                    if callable(item):
                        item(self.log)
                        continue
                    self.exec(item, env)
            except FlowError as e:
                self.log(f"ERROR: [{step}] {e}")
                self.log(f"===== {step} FAILED =====")
                return False
            finally:
                self.proc = None
            self.log(f"===== {step} completed in {time.time() - t0:.1f}s =====")
        return True
