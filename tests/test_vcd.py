from dobby.core import vcd

SAMPLE = """$date today $end
$timescale 1 ps $end
$scope module tb $end
$var wire 1 ! clk $end
$var reg 4 " cnt [3:0] $end
$scope module dut $end
$var wire 1 ! clk $end
$var real 1 # v $end
$upscope $end
$upscope $end
$enddefinitions $end
$comment ignore me $end
#0
$dumpvars
0!
b0 "
r0.5 #
$end
#5
1!
#10
0!
b11 "
#15
1!
b1x "
"""


def test_parse(tmp_path):
    f = tmp_path / "a.vcd"
    f.write_text(SAMPLE)
    d = vcd.parse(f)
    assert d.timescale == "1ps"
    assert d.end == 15
    names = [v.full for v in d.vars]
    assert names == ["tb.clk", "tb.cnt[3:0]", "tb.dut.clk", "tb.dut.v"]
    clk = d.vars[0]
    assert d.changes(clk) == ([0, 5, 10, 15], ["0", "1", "0", "1"])
    assert d.changes(d.vars[2]) is d.changes(clk)  # aliased code shares data
    assert d.changes(d.vars[1])[1] == ["b0", "b11", "b1x"]
    assert d.toggles(clk) == 3
    assert d.toggles(d.vars[1]) == 2  # 0000 -> 0011, then x is ignored
    assert set(d.scopes()) == {"tb", "tb.dut"}


def test_fmt():
    assert vcd.fmt("b1111", 4) == "f"
    assert vcd.fmt("b1111", 4, "sdec") == "-1"
    assert vcd.fmt("b101", 3, "dec") == "5"
    assert vcd.fmt("b1x", 2) == "X"
    assert vcd.fmt("r2.5", 1) == "2.5"
