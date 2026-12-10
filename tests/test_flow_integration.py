"""End-to-end runs with the real open-source toolchain (skipped when tools are missing)."""
import pytest

from conftest import need
from dobby.core import flow, power, project, reports, vcd


def run(p, *steps):
    log = []
    ok = flow.Runner(p, log.append).run(list(steps))
    assert ok, "\n".join(log[-40:])
    return log


@need("iverilog", "vvp")
def test_simulation_produces_vcd(tmp_path):
    p = project.create(tmp_path / "p", "p", "iCE40")
    run(p, "sim")
    d = vcd.parse(p.build / "sim.vcd")
    led = next(v for v in d.vars if v.name == "led")
    assert d.toggles(led) >= 2  # WIDTH=4 counter: led toggles every 8 clocks
    assert power.activity(d) > 0


@need("yosys")
def test_lint_and_rtl(tmp_path):
    p = project.create(tmp_path / "p", "p", "ECP5")
    run(p, "rtl")
    assert (p.build / "rtl.json").exists()


@pytest.mark.parametrize("fam,tools_", [
    ("iCE40", ("yosys", "nextpnr-ice40", "icepack")),
    ("ECP5", ("yosys", "nextpnr-ecp5", "ecppack")),
    ("Gowin", ("yosys", "nextpnr-himbaechel", "gowin_pack")),
    ("Nexus", ("yosys", "nextpnr-nexus", "prjoxide")),
])
def test_full_open_flow(tmp_path, fam, tools_):
    if not all(flow.tools.find(t) for t in tools_):
        pytest.skip(f"missing {tools_}")
    p = project.create(tmp_path / "p", "p", fam)
    run(p, "build")
    assert flow.bitstream_path(p).stat().st_size > 1000
    pnr = reports.load_pnr(p.build)
    assert pnr["utilization"] and pnr["fmax"]
    run(p, "power")
    assert (p.build / "power.rpt").exists()


@need("yosys")
@pytest.mark.parametrize("fam", ["Artix-7", "ASIC", "Cyclone V"])
def test_estimate_synthesis(tmp_path, fam):
    p = project.create(tmp_path / "p", "p", fam)
    run(p, "synth", "power")
    assert sum(reports.load_stat(p.build).values()) > 0
