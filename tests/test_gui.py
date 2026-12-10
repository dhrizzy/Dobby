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
