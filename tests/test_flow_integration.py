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


# SystemVerilog that Yosys's own parser rejects: a package with a typed localparam, a typedef
# enum, a packed struct used as a port type, always_ff and an assignment pattern.
SV_DESIGN = """
package traffic_pkg;
  typedef enum logic [1:0] {RED, GREEN, YELLOW} light_t;
  typedef struct packed { logic [7:0] count; light_t light; } state_t;
  localparam int unsigned GREEN_TICKS = 5;
endpackage

module traffic import traffic_pkg::*; (
  input  logic   clk,
  input  logic   rst,
  output state_t st
);
  always_ff @(posedge clk) begin
    if (rst) st <= '{count: '0, light: RED};
    else if (st.light == GREEN && st.count == GREEN_TICKS[7:0]) st <= '{count: '0, light: YELLOW};
    else if (st.light == YELLOW) st <= '{count: '0, light: RED};
    else if (st.light == RED) st <= '{count: '0, light: GREEN};
    else st.count <= st.count + 8'd1;
  end
endmodule
"""


@need("yosys")
def test_systemverilog_goes_through_slang(tmp_path):
    import subprocess
    from dobby.core import tools
    if not tools.yosys_plugin("slang"):
        pytest.skip("yosys slang plugin not installed")
    p = project.create(tmp_path / "s v", "sv", "ECP5", template=False)   # a space in the path on purpose
    (p.dir / "rtl").mkdir()
    (p.dir / "rtl" / "traffic.sv").write_text(SV_DESIGN)
    p.sources, p.top = ["rtl/traffic.sv"], "traffic"
    p.save()
    plain = subprocess.run([tools.find("yosys"), "-q", "-p", "read_verilog -sv rtl/traffic.sv"], cwd=p.dir,
                           capture_output=True, text=True, env=tools.env())
    assert plain.returncode != 0  # the reason for the slang path; if Yosys learns this, drop the check
    log = run(p, "synth")
    assert any("frontend: slang" in line for line in log)
    assert (p.build / "utilization.rpt").exists()


COCOTB_TEST = """
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge


@cocotb.test()
async def led_follows_the_counter(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await ClockCycles(dut.clk, 3)
    seen = set()
    for _ in range(64):
        await RisingEdge(dut.clk)
        seen.add(int(dut.led.value))
    assert seen == {0, 1}
"""


@need("iverilog", "vvp")
def test_cocotb_simulation(tmp_path):
    from dobby.core import tools
    py = tools.cocotb_python()
    if not py or "WindowsApps" in py:
        pytest.skip("no Python with cocotb that the simulator can load")
    p = project.create(tmp_path / "cc", "cc", "iCE40")
    (p.dir / "rtl" / "top.v").write_text(
        (p.dir / "rtl" / "top.v").read_text().replace("parameter WIDTH = 24", "parameter WIDTH = 4"))
    (p.dir / "sim" / "test_top.py").write_text(COCOTB_TEST)
    p.cocotb_test = "sim/test_top.py"
    p.save()
    log = run(p, "sim")
    assert any("cocotb: 1/1 tests passed" in line for line in log)
    assert (p.build / "sim.vcd").exists()
