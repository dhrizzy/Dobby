"""Logic analyser: simulate the generated core on a counter and decode what it sends."""
import subprocess

from conftest import need
from dobby.core import la, tools, vcd

TB = """
`timescale 1ns/1ps
module tb;
    reg clk = 0, rx = 1;
    always #5 clk = ~clk;
    reg [7:0] count = 0;
    always @(posedge clk) count <= count + 1;
    wire tx;
    dobby_la #(.WIDTH(8), .DEPTH(32), .PRE(8), .TRIG_MASK(8'hFF), .TRIG_VALUE(8'd100),
               .CLK_HZ(1000), .BAUD(100)) la (.clk(clk), .probe(count), .uart_rx(rx), .uart_tx(tx));
    // decode the 8N1 line (10 clocks per bit) into bytes
    integer f, i;
    reg [7:0] b;
    initial begin
        f = $fopen("la.bin", "wb");
        forever begin
            @(negedge tx);
            #(50 + 100);
            for (i = 0; i < 8; i = i + 1) begin b[i] = tx; #100; end
            $fwrite(f, "%c", b);
        end
    end
    initial begin #(300000); $fclose(f); $finish; end
endmodule
"""


@need("iverilog", "vvp")
def test_logic_analyser_capture(tmp_path):
    (tmp_path / "dobby_la.v").write_text(la.core_verilog())
    (tmp_path / "tb.v").write_text(TB)
    subprocess.run([tools.find("iverilog"), "-g2012", "-o", "tb.vvp", "tb.v", "dobby_la.v"], cwd=tmp_path,
                   check=True, env=tools.env())
    subprocess.run([tools.find("vvp"), "-n", "tb.vvp"], cwd=tmp_path, check=True, env=tools.env(),
                   capture_output=True)
    width, pre, samples = la.decode((tmp_path / "la.bin").read_bytes())
    assert (width, pre, len(samples)) == (8, 8, 32)
    assert samples[pre] == 100                                  # the trigger sample sits at index PRE
    assert samples == [(100 - pre + k) & 0xFF for k in range(32)]
    (tmp_path / "la.vcd").write_text(la.to_vcd(width, pre, samples, [("low", 4), ("high", 4)]))
    d = vcd.parse(tmp_path / "la.vcd")
    assert {v.name for v in d.vars} == {"low", "high", "trigger"}


def test_logic_analyser_rejects_bad_parameters():
    import pytest
    for kw in ({"width": 0}, {"depth": 1000}, {"depth": 16, "pre": 15}):
        with pytest.raises(ValueError):
            la.core_verilog(**kw)
    assert "dobby_la #(.WIDTH(12))" in la.instance_snippet([("state", 4), ("count[7:0]", 8)])
