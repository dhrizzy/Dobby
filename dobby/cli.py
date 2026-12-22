"""dobby [project.dobby|file.vcd]      open the GUI
dobby new DIR [--board B | --family F --part P --package K] [--name N]
dobby run PROJECT STEP [STEP...]      steps: lint sim rtl synth pnr bitstream program power vendor build
dobby tools | dobby devices | dobby install-tools   (downloads OSS CAD Suite to ~/.dobby)
dobby la-core OUT.v [--width W --depth D --pre P --mask M --value V --clk-hz F --baud B]
dobby la-read PORT -o OUT.vcd [--baud B] [--signals name:bits,...] [--period-ns T]"""
import argparse
import sys

from . import __version__

COMMANDS = {"new", "run", "tools", "devices", "install-tools", "la-core", "la-read"}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-V", "--version"):
        print(f"Dobby {__version__}")
        return 0
    if argv and argv[0] == "--setup-toolchain":  # used by the installers' "finish" page
        from .gui.app import run_gui
        return run_gui(None, setup_toolchain=True)
    if not argv or argv[0] not in COMMANDS and argv[0] not in ("-h", "--help"):
        from .gui.app import run_gui
        return run_gui(argv[0] if argv else None)

    from .core import devices, flow, project, tools
    ap = argparse.ArgumentParser(prog="dobby", description="Dobby EDA " + __version__, usage=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("dir")
    n.add_argument("--name")
    n.add_argument("--family", default="iCE40", choices=list(devices.FAMILIES))
    n.add_argument("--part")
    n.add_argument("--package")
    n.add_argument("--board", choices=list(project.BOARDS), help="board preset (sets family, part and pins)")
    r = sub.add_parser("run")
    r.add_argument("project")
    r.add_argument("steps", nargs="+", choices=[*flow.STEPS, "build"])
    sub.add_parser("tools")
    sub.add_parser("devices")
    it = sub.add_parser("install-tools")
    it.add_argument("--xilinx", action="store_true", help="also fetch the xc7a35t chip database and X-Ray data")
    c = sub.add_parser("la-core")
    c.add_argument("out")
    for opt, d in (("--width", 8), ("--depth", 1024), ("--pre", 256), ("--clk-hz", 25_000_000), ("--baud", 115_200)):
        c.add_argument(opt, type=int, default=d)
    c.add_argument("--mask", default="0")
    c.add_argument("--value", default="0")
    rd = sub.add_parser("la-read")
    rd.add_argument("port")
    rd.add_argument("-o", "--out", required=True)
    rd.add_argument("--baud", type=int, default=115_200)
    rd.add_argument("--signals", default="")
    rd.add_argument("--period-ns", type=float, default=40.0)
    a = ap.parse_args(argv)

    if a.cmd == "new":
        from pathlib import Path
        p = project.create(a.dir, a.name or Path(a.dir).resolve().name, a.family, a.part, a.package, board=a.board)
        print(f"created {p.path}")
    elif a.cmd == "run":
        return 0 if flow.Runner(project.Project.load(a.project)).run(a.steps) else 1
    elif a.cmd == "tools":
        for name, path in tools.report():
            print(f"{'OK ' if path else '-- '} {name:<32} {path or 'not found'}")
    elif a.cmd == "install-tools":
        tools.install_oss_cad_suite()
        if a.xilinx:
            tools.install_xilinx_data()
    elif a.cmd == "la-core":
        from pathlib import Path
        from .core import la
        Path(a.out).write_text(la.core_verilog(a.width, a.depth, a.pre, int(a.mask, 16), int(a.value, 16),
                                               a.clk_hz, a.baud))
        print(f"wrote {a.out}")
    elif a.cmd == "la-read":
        from pathlib import Path
        from .core import la
        sig = [(n.strip(), int(w)) for n, _, w in (s.partition(":") for s in a.signals.split(",") if s.strip())]
        width, pre, samples = la.read_serial(a.port, a.baud)
        Path(a.out).write_text(la.to_vcd(width, pre, samples, sig or None, a.period_ns))
        print(f"wrote {a.out}: {len(samples)} samples of {width} bits, trigger at {pre}")
    elif a.cmd == "devices":
        for fam, f in devices.FAMILIES.items():
            print(f"{fam:<24} {f['vendor']:<14} {devices.flow_kind(fam):<11} {', '.join(f['parts'])}")
    return 0
