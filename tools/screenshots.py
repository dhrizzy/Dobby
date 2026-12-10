"""Render screenshots of the main views (used for docs and visual checks): python tools/screenshots.py OUTDIR"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication  # noqa: E402

from dobby.core import flow, project  # noqa: E402
from dobby.gui import theme  # noqa: E402
from dobby.gui.main_window import MainWindow  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs")
out.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setOrganizationName("DobbyScreenshots")
from PySide6.QtCore import QSettings
QSettings("DobbyScreenshots", "Dobby").setValue("recent", [])  # never show real or temp paths
theme.apply(app)
w = MainWindow()
w.resize(1500, 920)
p = project.create(Path(tempfile.mkdtemp()) / "blinky", "blinky", sys.argv[2] if len(sys.argv) > 2 else "ECP5")
w.show()
app.processEvents()
w.grab().save(str(out / "start.png"))
w.open_project(p.path)


def run(steps, after=None):
    w.run(steps, after)
    while w._thread or w._lines:
        app.processEvents()
        w._drain()
        time.sleep(0.01)
    for _ in range(5):
        app.processEvents()


run(["build", "sim", "power"])
w.tabs.setCurrentWidget(w.summary)
w.grab().save(str(out / "summary.png"))
w.open_any(p.abs("rtl/top.v"))
app.processEvents()
w.grab().save(str(out / "editor.png"))
w._after_sim()
wave = w.tabs.currentWidget()
wave.add_all()
wave.view.cursor = wave.view.vcd.end * 0.3
app.processEvents()
w.grab().save(str(out / "waveform.png"))
run(["rtl"], lambda: w.open_schematic(p.build / "rtl.json"))
app.processEvents()
w.grab().save(str(out / "schematic.png"))
print("saved to", out)
