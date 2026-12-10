"""dobby [project.dobby|file.vcd]      open the GUI
dobby new DIR [--board B | --family F --part P --package K] [--name N]
dobby run PROJECT STEP [STEP...]      steps: lint sim rtl synth pnr bitstream program power vendor build
dobby tools | dobby devices | dobby install-tools   (downloads OSS CAD Suite to ~/.dobby)"""
import argparse
import sys

from . import __version__

COMMANDS = {"new", "run", "tools", "devices", "install-tools"}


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
    sub.add_parser("install-tools")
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
    elif a.cmd == "devices":
        for fam, f in devices.FAMILIES.items():
            print(f"{fam:<24} {f['vendor']:<14} {devices.flow_kind(fam):<11} {', '.join(f['parts'])}")
    return 0
