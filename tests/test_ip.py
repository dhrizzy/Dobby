import subprocess

import pytest

from conftest import need
from dobby.core import flow, ip, project, tools


def sim(tmp_path, files, top):
    env = tools.env()
    out = tmp_path / "a.vvp"
    r = subprocess.run([tools.find("iverilog"), "-g2012", "-o", str(out), "-s", top, *map(str, files)],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([tools.find("vvp"), "-n", str(out)], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def test_generate_validates():
    with pytest.raises(ValueError):
        ip.generate("pwm", "bad name", {})
    with pytest.raises(ValueError):
        ip.generate("pwm", "p", {"WIDTH": "0"})
    assert "module my_pwm" in ip.generate("pwm", "my_pwm", {"WIDTH": 10})


@need("yosys")
@pytest.mark.parametrize("name", list(ip.CATALOG))
def test_every_ip_synthesizes(tmp_path, name):
    p = project.create(tmp_path / "p", "p", "ECP5", template=False)
    path = ip.add_to_project(p, name, f"ip_{name}", {})
    top = f"ip_{name}_tx" if name == "uart" else f"ip_{name}"
    p.top = top
    assert path.exists() and p.sources == [f"ip/ip_{name}.v"]
    assert flow.Runner(p, lambda _: None).run(["synth"])


TB_UART = """
module tb;
  reg clk = 0, start = 0; reg [7:0] d; wire line, busy, valid; wire [7:0] q;
  always #1 clk = ~clk;
  u_tx tx(.clk(clk), .rst(1'b0), .start(start), .data(d), .tx(line), .busy(busy));
  u_rx rx(.clk(clk), .rst(1'b0), .rx(line), .data(q), .valid(valid));
  integer i, got = 0; reg [7:0] exp [0:2];
  initial begin exp[0] = 8'hA5; exp[1] = 8'h00; exp[2] = 8'hFF; end
  always @(posedge clk) if (valid) begin
    if (q !== exp[got]) begin $display("FAIL got %h want %h", q, exp[got]); $finish; end
    got = got + 1;
  end
  initial begin
    for (i = 0; i < 3; i = i + 1) begin
      @(negedge clk); wait (!busy); @(negedge clk); d = exp[i]; start = 1; @(negedge clk); start = 0;
    end
    wait (got == 3); $display("PASS"); $finish;
  end
  initial begin #200000 $display("FAIL timeout got=%0d", got); $finish; end
endmodule
"""

TB_FIFO = """
module tb;
  reg clk = 0, rst = 1, we = 0, re = 0; reg [7:0] din = 0; wire [7:0] dout; wire full, empty; wire [4:0] count;
  always #1 clk = ~clk;
  f dut(.clk(clk), .rst(rst), .wr_en(we), .rd_en(re), .din(din), .dout(dout), .full(full), .empty(empty), .count(count));
  integer i;
  initial begin
    @(negedge clk) rst = 0;
    for (i = 0; i < 20; i = i + 1) begin we = 1; din = i; @(negedge clk); end
    we = 0;
    if (!full || count != 16) begin $display("FAIL full=%b count=%0d", full, count); $finish; end
    for (i = 0; i < 16; i = i + 1) begin re = 1; @(negedge clk);
      if (dout != i) begin $display("FAIL dout %0d want %0d", dout, i); $finish; end end
    re = 0;
    if (!empty) begin $display("FAIL not empty"); $finish; end
    $display("PASS"); $finish;
  end
endmodule
"""

TB_SPI = """
module tb;
  reg clk = 0, start = 0; wire sclk, cs_n, mosi, done; wire [7:0] rx;
  always #1 clk = ~clk;
  s dut(.clk(clk), .rst(1'b0), .start(start), .tx_data(8'h3C), .rx_data(rx), .done(done),
        .sclk(sclk), .cs_n(cs_n), .mosi(mosi), .miso(mosi));
  initial begin
    @(negedge clk) start = 1; @(negedge clk) start = 0;
    wait (done); @(negedge clk);
    if (rx !== 8'h3C) $display("FAIL rx=%h", rx); else $display("PASS");
    $finish;
  end
  initial begin #10000 $display("FAIL timeout"); $finish; end
endmodule
"""


@need("iverilog", "vvp")
@pytest.mark.parametrize("name,mod,params,tb", [
    ("uart", "u", {"CLK_HZ": 1000000, "BAUD": 100000}, TB_UART),
    ("sync_fifo", "f", {"WIDTH": 8, "DEPTH_LOG2": 4}, TB_FIFO),
    ("spi_master", "s", {"WIDTH": 8, "CLK_DIV": 2}, TB_SPI),
])
def test_ip_behaviour(tmp_path, name, mod, params, tb):
    (tmp_path / "ip.v").write_text(ip.generate(name, mod, params))
    (tmp_path / "tb.v").write_text(tb)
    out = sim(tmp_path, [tmp_path / "ip.v", tmp_path / "tb.v"], "tb")
    assert "PASS" in out and "FAIL" not in out, out


@pytest.mark.parametrize("fam,fin,fout,tool", [("iCE40", 12, 48, "icepll"), ("ECP5", 25, 100, "ecppll"),
                                               ("Gowin", 27, 100, "gowin_pll")])
def test_clocking_wizard(tmp_path, fam, fin, fout, tool):
    if not (tools.find(tool) and tools.find("yosys")):
        pytest.skip(f"{tool} missing")
    p = project.create(tmp_path / "p", "p", fam, template=False)
    path, log = ip.pll(p, fin, fout, "sys_pll")
    assert "module sys_pll" in path.read_text()
    p.top = "sys_pll"
    assert flow.Runner(p, lambda _: None).run(["synth"])


def test_pll_device_names():
    assert ip.gowin_pll_device("GW1NR-LV9QN88PC6/I5") == "GW1NR-9 C6/I5"
    assert ip.gowin_pll_device("GW2A-LV18PG256C8/I7") == "GW2A-18 C8/I7"
    p = project.Project(path=project.Path("x.dobby"), family="Artix-7")
    with pytest.raises(ValueError):
        ip.pll(p, 100, 200)
