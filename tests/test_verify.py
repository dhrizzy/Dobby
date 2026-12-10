"""Post-synthesis simulation and formal verification."""
import pytest

from conftest import need
from dobby.core import flow, project, vcd

COUNTER = """module top (input wire clk, input wire rst, output reg [3:0] q);
    initial q = 0;
    always @(posedge clk) if (rst || q == {LIMIT}) q <= 0; else q <= q + 1'b1;
`ifdef FORMAL
    always @(*) assert (q <= 9);
`endif
endmodule
"""


def run(p, *steps):
    log = []
    ok = flow.Runner(p, log.append).run(list(steps))
    return ok, "\n".join(log)


@pytest.mark.parametrize("fam", ["iCE40", "ECP5", "Gowin", "Nexus", "Artix-7"])
@need("yosys", "iverilog", "vvp")
def test_post_synthesis_simulation(tmp_path, fam):
    p = project.create(tmp_path / "p", "p", fam)
    ok, log = run(p, "synth", "postsim")
    assert not ok and "overrides parameters" in log  # template tb uses #(.WIDTH(4))
    tb = p.abs("sim/tb.v")
    tb.write_text(tb.read_text().replace("top #(.WIDTH(4)) dut", "top dut"))
    ok, log = run(p, "postsim")
    assert ok, log[-3000:]
    d = vcd.parse(p.build / "postsim.vcd")
    clk = next(v for v in d.vars if v.name == "clk")
    assert d.toggles(clk) > 100


@need("yosys", "sby", "yices-smt2")
@pytest.mark.parametrize("limit,expect", [(9, True), (12, False)])
def test_formal(tmp_path, limit, expect):
    p = project.create(tmp_path / "p", "p", "iCE40", template=False)
    (p.dir / "top.v").write_text(COUNTER.replace("{LIMIT}", str(limit)))
    p.sources = ["top.v"]
    ok, log = run(p, "formal")
    assert ok is expect, log[-3000:]
    if not expect:
        assert flow.formal_trace(p) is not None  # counterexample waveform
