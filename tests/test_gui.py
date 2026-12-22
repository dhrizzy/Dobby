"""GUI smoke tests, run headless (QT_QPA_PLATFORM=offscreen)."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from conftest import need  # noqa: E402
from dobby.core import flow, project  # noqa: E402
from dobby.gui import theme  # noqa: E402
from dobby.gui.editor import EditorPane  # noqa: E402
from dobby.gui.main_window import MainWindow  # noqa: E402
from dobby.gui.schematic import SchematicPanel  # noqa: E402
from dobby.gui.waveform import WaveformPanel  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    a.setOrganizationName("DobbyTests")  # never touch the user's recent-projects list
    theme.apply(a)
    return a


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow()
    p = project.create(tmp_path / "gui", "gui", "iCE40")
    w.open_project(p.path)
    w.show()
    yield w
    for e in w._editors():
        e.editor.document().setModified(False)
    w.close()


def wait(app, w, timeout=120):
    t = time.time()
    while (w._thread or w._lines) and time.time() - t < timeout:
        app.processEvents()
        w._drain()
        time.sleep(0.01)
    return w._ok


def test_window_and_editor(app, win):
    assert win.src.topLevelItemCount() == 3
    ed = win.open_any(win.project.abs("rtl/top.v"))
    assert isinstance(ed, EditorPane) and "module top" in ed.editor.toPlainText()
    ed.editor.insertPlainText("// edit\n")
    assert win.tabs.tabText(win.tabs.currentIndex()).endswith("*")
    win.save_current()
    assert "// edit" in win.project.abs("rtl/top.v").read_text()
    assert not ed.editor.dirty
    ed.editor.goto_line(3)
    assert ed.editor.textCursor().blockNumber() == 2
    assert "Status" in win.summary.toHtml()
    win.device_catalogue()
    win.grab()


@need("iverilog", "vvp", "yosys")
def test_gui_runs_flow_and_opens_viewers(app, win):
    win.run(["sim"], win._after_sim)
    assert wait(app, win) is True
    i = win._find_tab(str(flow.vcd_path(win.project).resolve()))
    assert i >= 0
    wave = win.tabs.widget(i)
    assert isinstance(wave, WaveformPanel) and wave.view.traces
    wave.view.cursor = 100
    wave.view.zoom(0.5)
    wave.view.edge(1)
    wave.add_all()
    wave.grab()  # paints every trace
    win.run(["rtl"], lambda: win.open_schematic(win.project.build / "rtl.json"))
    assert wait(app, win) is True
    sch = win.tabs.currentWidget()
    assert isinstance(sch, SchematicPanel) and sch.items
    sch.grab()
    win.run(["synth", "power"])
    assert wait(app, win) is True
    assert "Power (estimate)" in win.summary.toHtml()


def test_failed_step_reports_message(app, win):
    win.project.abs("rtl/top.v").write_text("module top(input clk; endmodule\n")
    win.run(["rtl"])
    assert wait(app, win) is False
    assert win.msgs.topLevelItemCount() >= 1


def test_console_unknown_tool(app, win):
    win.console.setText("definitely-not-a-tool --x")
    win._console()
    assert wait(app, win) is False


def test_ip_dialogs(app, win):
    from dobby.gui import dialogs
    d = dialogs.IPCatalogDialog(win.project, win)
    d.list.setCurrentRow(1)
    assert "module uart_0_tx" in d.preview.toPlainText()
    d.fields["BAUD"].setText("0")
    assert d.preview.toPlainText().startswith("//")
    d.fields["BAUD"].setText("9600")
    d._generate()
    assert d.created and "ip/uart_0.v" in win.project.sources
    c = dialogs.ClockingWizardDialog(win.project, win)
    c.grab()


@need("yosys", "sby")
def test_formal_failure_opens_trace(app, win):
    from test_verify import COUNTER
    win.project.abs("rtl/top.v").write_text(COUNTER.replace("{LIMIT}", "12"))
    win.run_formal()
    assert wait(app, win) is False
    w = win.tabs.currentWidget()
    assert isinstance(w, WaveformPanel) and w.view.vcd.vars


def test_settings_dialog_roundtrip(app, win):
    from dobby.gui import dialogs
    d = dialogs.ProjectSettingsDialog(win.project, win)
    d.formal_mode.setCurrentText("bmc")
    d.apply()
    assert project.Project.load(win.project.path).formal_mode == "bmc"


def test_reload_on_external_change(app, win):
    ed = win.open_any(win.project.abs("rtl/top.v"))
    win.project.abs("rtl/top.v").write_text("// changed outside\n")
    win._file_changed(str(win.project.abs("rtl/top.v")))
    assert ed.editor.toPlainText() == "// changed outside\n" and not ed.editor.dirty
    ed.editor.insertPlainText("mine ")
    win.project.abs("rtl/top.v").write_text("// again\n")
    win._file_changed(str(win.project.abs("rtl/top.v")))
    assert "mine" in ed.editor.toPlainText()  # unsaved edits are never discarded


@need("yosys")
def test_io_planner_dialog(app, win):
    from dobby.core import io_plan
    from dobby.gui import dialogs
    assert flow.Runner(win.project, lambda _: None).run(["rtl"])
    d = dialogs.IOPlannerDialog(win.project, io_plan.ports(win.project.build / "rtl.json", "top"), win)
    rows = d.rows()
    assert ("clk", "input", "35", "") in rows  # pre-filled from the template's pins.pcf
    d._save()
    assert d.created.name == "io.pcf" and "constraints/io.pcf" in win.project.constraints


def test_start_page_on_launch_and_after_close(app, tmp_path):
    w = MainWindow()
    assert w.stack.currentWidget() is w.start  # never auto-opens the last project
    assert not w.d_nav.isVisible()
    p = project.create(tmp_path / "s", "s", "iCE40")
    w.open_project(p.path)
    assert w.stack.currentWidget() is w.tabs
    assert w.start.recent.count() >= 0
    w.close_project()
    assert w.stack.currentWidget() is w.start
    assert any(w.start.recent.item(i).data(0x0100) == str(p.path) for i in range(w.start.recent.count()))
    w.glossary()
    w.close()


def _crossings(nodes, pos, wires):
    """Wire segments that pass through the inside of any cell box."""
    from dobby.gui.schematic import node_h, node_w
    bad = 0
    for _, _, _, pts in wires:
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            for n, (rx, ry) in pos.items():
                rw, rh = node_w(nodes[n]), node_h(nodes[n])
                if ya == yb and ry < ya < ry + rh and min(xa, xb) < rx + rw and max(xa, xb) > rx:
                    bad += 1
                if xa == xb and rx < xa < rx + rw and min(ya, yb) < ry + rh and max(ya, yb) > ry:
                    bad += 1
    return bad


def test_schematic_wires_never_cross_cells():
    from dobby.gui.schematic import build_graph, layout
    cell = lambda t, ins, outs: {"type": t, "port_directions": {**{p: "input" for p in ins}, **{p: "output" for p in outs}},
                                 "connections": {**ins, **outs}}
    mod = {"ports": {"clk": {"direction": "input", "bits": [2]}, "a": {"direction": "input", "bits": [3]},
                     "led": {"direction": "output", "bits": [6]}},
           "cells": {"add": cell("$add", {"A": [5], "B": [3]}, {"Y": [4]}),     # feedback from dff
                     "dff": cell("$dff", {"CLK": [2], "D": [4]}, {"Q": [5]}),   # clk skips a column
                     "inv": cell("$not", {"A": [5]}, {"Y": [6]})}}              # fanout of Q
    nodes, edges = build_graph(mod)
    pos, pins, wires, junctions = layout(nodes, edges)
    assert len(wires) == len(edges) and junctions  # Q fans out -> junction dots
    assert _crossings(nodes, pos, wires) == 0


@need("yosys")
def test_schematic_real_netlists(app, win):
    import json
    from dobby.gui.schematic import build_graph, layout
    assert flow.Runner(win.project, lambda _: None).run(["rtl", "synth"])
    for f in ("rtl.json", "top.json"):
        mod = json.loads((win.project.build / f).read_text())["modules"]["top"]
        nodes, edges = build_graph(mod)
        pos, _, wires, _ = layout(nodes, edges)
        assert _crossings(nodes, pos, wires) == 0, f
    sch = win.open_any(win.project.build / "top.json")
    s0 = sch.view.transform().m11()
    sch.view.zoom(1.25)
    assert abs(sch.view.transform().m11() - s0 * 1.25) < 1e-6
    sch.fit()


def test_open_example_from_gui(app, tmp_path, monkeypatch):
    monkeypatch.setattr(project.Path, "home", staticmethod(lambda: tmp_path))
    w = MainWindow()
    w.open_example("bzbz")
    assert w.project and w.project.name == "bzbz" and w.stack.currentWidget() is w.tabs
    assert (tmp_path / "DobbyProjects" / "BZBZ" / "bzbz.dobby").exists()
    w.close()


def test_first_run_asks_once_and_installer_handoff_installs(app, monkeypatch):
    from PySide6.QtCore import QSettings
    from dobby.core import tools
    from dobby.gui import app as gui_app, dialogs
    monkeypatch.setattr(tools, "find", lambda name: None)
    monkeypatch.setattr(dialogs.ToolsDialog, "_install", lambda self: None)
    asked = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        lambda *a: asked.append(1) or QtWidgets.QMessageBox.No)
    s = QSettings("DobbyTests", "first_run")
    s.clear()
    w = MainWindow()
    assert gui_app.first_run(w, s) is None and gui_app.first_run(w, s) is None
    assert len(asked) == 1  # declined once, never nagged again
    d = gui_app.first_run(w, s, setup_toolchain=True)  # Setup.exe hand-off: no question, straight to install
    assert d is not None and len(asked) == 1
    d.close()
    w.close()


def test_recent_double_click_opens_once(app, tmp_path):
    w = MainWindow()
    p = project.create(tmp_path / "r", "r", "iCE40")
    opened = []
    real = w.open_project
    w.open_project = lambda path: opened.append(path) or real(path)
    w._open_recent(str(p.path))
    w._open_recent(str(p.path))  # itemClicked + itemActivated from the same double-click
    assert len(opened) == 1
    w.close()


def test_logic_analyser_dialog_adds_core(app, tmp_path):
    from dobby.gui import dialogs
    p = project.create(tmp_path / "la", "la", "iCE40")
    d = dialogs.LogicAnalyserDialog(p)
    d.signals.setText("state:4, count:4")
    d._add()
    assert (p.dir / "ip" / "dobby_la.v").exists() and "ip/dobby_la.v" in p.sources
    assert "dobby_la #(.WIDTH(8))" in d.out.toPlainText()
    assert dialogs.parse_signals("a:3, b") == [("a", 3), ("b", 1)]
