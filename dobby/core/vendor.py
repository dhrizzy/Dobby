"""Batch scripts for vendor tools. Dobby writes the script, runs the tool headless,
and collects its reports under build/<tool>/."""
from pathlib import Path

from . import devices


def _b(p):
    return "{" + Path(p).as_posix() + "}"


def _split(proj):
    hdl = [proj.abs(s) for s in proj.sources]
    v = [p for p in hdl if p.suffix.lower() in (".v", ".sv")]
    vh = [p for p in hdl if p.suffix.lower() in (".vhd", ".vhdl")]
    return v, vh, [proj.abs(c) for c in proj.constraints]


def vivado(proj, out):
    v, vh, cons = _split(proj)
    t = [f"create_project -in_memory -part {proj.part}"]
    t += [f"read_verilog -sv {_b(p)}" for p in v] + [f"read_vhdl -vhdl2008 {_b(p)}" for p in vh]
    t += [f"read_xdc {_b(c)}" for c in cons if c.suffix.lower() == ".xdc"]
    t += [f"synth_design -top {proj.top} -part {proj.part}",
          f"report_utilization -file {_b(out / 'utilization_synth.rpt')}",
          "opt_design", "place_design", "phys_opt_design", "route_design",
          f"report_utilization -file {_b(out / 'utilization.rpt')}",
          f"report_timing_summary -max_paths 10 -file {_b(out / 'timing.rpt')}",
          f"report_power -file {_b(out / 'power.rpt')}",
          f"report_drc -file {_b(out / 'drc.rpt')}",
          f"write_checkpoint -force {_b(out / (proj.top + '.dcp'))}",
          f"write_bitstream -force {_b(out / (proj.top + '.bit'))}"]
    return t, ["vivado", "-mode", "batch", "-nojournal", "-log", str(out / "vivado.log"), "-source"]


def quartus(proj, out):
    v, vh, cons = _split(proj)
    t = ["load_package flow", f"project_new {proj.top} -overwrite",
         f'set_global_assignment -name FAMILY "{proj.family}"', f"set_global_assignment -name DEVICE {proj.part}",
         f"set_global_assignment -name TOP_LEVEL_ENTITY {proj.top}",
         f"set_global_assignment -name PROJECT_OUTPUT_DIRECTORY {_b(out)}"]
    t += [f"set_global_assignment -name {'SYSTEMVERILOG_FILE' if p.suffix == '.sv' else 'VERILOG_FILE'} {_b(p)}"
          for p in v]
    t += [f"set_global_assignment -name VHDL_FILE {_b(p)}" for p in vh]
    t += [f"set_global_assignment -name SDC_FILE {_b(c)}" for c in cons if c.suffix.lower() == ".sdc"]
    t += [f"source {_b(c)}" for c in cons if c.suffix.lower() in (".tcl", ".qsf")]
    t += ["execute_flow -compile", "project_close"]
    return t, ["quartus_sh", "-t"]


def radiant(proj, out):
    v, vh, cons = _split(proj)
    t = [f"prj_create -name {proj.top} -impl impl_1 -dev {proj.part} -performance 9_High-Performance_1.0V "
         f"-dir {_b(out)}"]
    t += [f"prj_add_source {_b(p)}" for p in v + vh + cons]
    t += [f"prj_set_top_module {proj.top}", "prj_save",
          "prj_run Synthesis -impl impl_1", "prj_run Map -impl impl_1", "prj_run PAR -impl impl_1",
          "prj_run Export -impl impl_1", "prj_close"]
    return t, ["radiantc"]


def gowin(proj, out):
    v, vh, cons = _split(proj)
    t = [f"set_device -name {devices.gowin_family(proj.part)} {proj.part}"]
    t += [f"add_file {_b(p)}" for p in v + vh + cons]
    t += [f"set_option -top_module {proj.top}", f"set_option -output_base_name {proj.top}",
          "set_option -verilog_std sysv2017", "run all"]
    return t, ["gw_sh"]


def libero(proj, out):
    v, vh, cons = _split(proj)
    die, pkg, speed = (proj.part.split(":") + ["", "", "STD"])[:3]
    fam = {"PolarFire": "PolarFire", "IGLOO2/SmartFusion2": "SmartFusion2" if die.startswith("M2S") else "IGLOO2"}
    t = [f"new_project -location {_b(out / 'libero')} -name {proj.top} -family {fam.get(proj.family, proj.family)} "
         f"-die {die} -package {pkg} -speed {speed} -hdl VERILOG"]
    t += [f"import_files -hdl_source {_b(p)}" for p in v + vh]
    t += [f"import_files -io_pdc {_b(c)}" for c in cons if c.suffix.lower() == ".pdc"]
    t += [f"import_files -sdc {_b(c)}" for c in cons if c.suffix.lower() == ".sdc"]
    t += ["build_design_hierarchy", f"set_root -module {{{proj.top}::work}}",
          "run_tool -name {SYNTHESIZE}", "run_tool -name {PLACEROUTE}", "run_tool -name {VERIFYTIMING}",
          "run_tool -name {GENERATEPROGRAMMINGDATA}", "save_project"]
    return t, ["libero", None]  # libero takes SCRIPT:<file>


GENERATORS = {"vivado": vivado, "quartus": quartus, "radiant": radiant, "gowin": gowin, "libero": libero}


def command(proj):
    """Write the batch script and return the argv that runs it."""
    tool = devices.family(proj.family).get("vendor_tool")
    if not tool:
        raise RuntimeError(f"{proj.family} has no vendor-tool bridge")
    out = proj.build / tool
    out.mkdir(parents=True, exist_ok=True)
    lines, argv = GENERATORS[tool](proj, out)
    script = out / "run.tcl"
    script.write_text("\n".join(lines) + "\n")
    if argv[-1] is None:
        return [argv[0], f"SCRIPT:{script.as_posix()}"]
    return argv + [str(script)]
