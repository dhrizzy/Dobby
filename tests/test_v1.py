"""I/O planner, VCD robustness / performance."""
import json
import time

import pytest

from conftest import need
from dobby.core import flow, io_plan, project, vcd

RTL = {"modules": {"top": {"attributes": {"top": "00000000000000000000000000000001"}, "ports": {
    "clk": {"direction": "input", "bits": [2]},
    "led": {"direction": "output", "bits": [3, 4, 5, 6], "offset": 0},
    "btn_n": {"direction": "input", "bits": [7]}}, "cells": {}, "netnames": {}}}}


def test_ports_from_netlist(tmp_path):
    f = tmp_path / "rtl.json"
    f.write_text(json.dumps(RTL))
    names = [n for n, _ in io_plan.ports(f, "top")]
    assert names == ["clk", "led[3]", "led[2]", "led[1]", "led[0]", "btn_n"]


@pytest.mark.parametrize("fam", ["iCE40", "ECP5", "Gowin", "Nexus", "Artix-7", "Cyclone V"])
def test_io_roundtrip_every_format(tmp_path, fam):
    p = project.create(tmp_path / "p", "p", fam)
    before = io_plan.read(p)
    if fam in project.CONSTRAINTS:  # template pins are picked up from the existing file
        assert "clk" in before and before["clk"][0]
    rows = [("clk", "input", "A1", "LVCMOS33" if fam != "iCE40" else ""), ("led[0]", "output", "B2", ""),
            ("led[1]", "output", "", "")]
    path = io_plan.write(p, rows)
    back = io_plan.read(p)
    assert back["clk"][0] == "A1" and back["led[0]"][0] == "B2" and "led[1]" not in back
    if fam != "iCE40":
        assert back["clk"][1] == "LVCMOS33"
    ext = io_plan.ext_for(fam)
    assert [c for c in p.constraints if c.endswith(ext)] == [p.rel(path)]  # replaced the template file
    if fam == "Artix-7":
        assert "create_clock -period 10.000" in path.read_text()


def test_io_rejects_injection(tmp_path):
    p = project.create(tmp_path / "p", "p", "ECP5")
    with pytest.raises(ValueError):
        io_plan.write(p, [("clk", "input", 'G2"; LOCATE COMP', "")])


@need("yosys", "nextpnr-ecp5")
def test_io_planner_output_drives_pnr(tmp_path):
    p = project.create(tmp_path / "p", "p", "ECP5")
    assert flow.Runner(p, lambda _: None).run(["rtl"])
    ports = io_plan.ports(p.build / "rtl.json", p.top)
    pins = dict(io_plan.read(p))
    io_plan.write(p, [(n, d, pins.get(n, ("", ""))[0], "LVCMOS33") for n, d in ports])
    log = []
    assert flow.Runner(p, log.append).run(["synth", "pnr"]), "\n".join(log[-30:])


def test_truncated_vcd_does_not_crash(tmp_path):
    f = tmp_path / "t.vcd"
    f.write_text("$timescale 1ns $end\n$scope module tb $end\n$var wire 1 ! clk $end\n$var wire 8 \" bus")
    d = vcd.parse(f)
    assert [v.name for v in d.vars] == ["clk"]
    f.write_text("$scope module a $end $var wire 1 ! x $end $upscope $end $upscope $end $enddefinitions $end\n"
                 "#0\n1!\n#zz\n0!\n#5\n1!\n")
    d = vcd.parse(f)
    # corrupt "#zz" is skipped, so "0!" lands in timestep 0 and replaces "1!"
    assert d.changes(d.vars[0]) == ([0, 5], ["0", "1"]) and d.end == 5


def test_large_vcd_parse_and_render(tmp_path):
    """200k value changes: parse in a few seconds, paint bounded by pixels, not changes."""
    f = tmp_path / "big.vcd"
    lines = ["$timescale 1ps $end", "$scope module tb $end", "$var wire 1 ! clk $end",
             '$var wire 16 " cnt [15:0] $end', "$upscope $end", "$enddefinitions $end"]
    for t in range(100000):
        lines.append(f"#{t * 5}")
        lines.append(f"{t & 1}!")
        lines.append(f"b{t & 0xffff:b} \"")
    f.write_text("\n".join(lines) + "\n")
    t0 = time.perf_counter()
    d = vcd.parse(f)
    parse_s = time.perf_counter() - t0
    assert d.end == 499995 and len(d.changes(d.vars[1])[0]) == 100000
    assert parse_s < 10, parse_s
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from dobby.gui.waveform import WaveView
    w = WaveView()
    w.resize(1200, 300)
    w.set_vcd(d)
    for v in d.vars:
        w.add(v)
    t0 = time.perf_counter()
    w.grab()
    assert time.perf_counter() - t0 < 2.0
    app.processEvents()
