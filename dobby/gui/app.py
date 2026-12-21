import sys
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from .. import __version__
from . import theme


def run_gui(path=None, setup_toolchain=False):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Dobby")
    app.setOrganizationName("Dobby")
    app.setApplicationVersion(__version__)
    theme.apply(app)
    from .main_window import MainWindow
    w = MainWindow()

    def excepthook(t, v, tb):  # report unexpected errors instead of crashing the session
        text = "".join(traceback.format_exception(t, v, tb))
        sys.stderr.write(text)
        w.log_line(f"ERROR: internal error: {v!r}")
        QMessageBox.critical(w, "Dobby — unexpected error", text[-3000:])

    sys.excepthook = excepthook
    if path:
        p = Path(path)
        w.open_project(p) if p.suffix == ".dobby" else w.open_any(p)
    w.show()
    from PySide6.QtCore import QSettings, QTimer
    s = QSettings("Dobby", "Dobby")
    QTimer.singleShot(300, lambda: first_run(w, s, setup_toolchain))
    return app.exec()


def first_run(w, s, setup_toolchain=False):
    """Installer hand-off / first launch: get the open-source toolchain without any manual steps.
    Returns the toolchain dialog it opened, or None."""
    from ..core import tools
    from . import dialogs
    if tools.find("yosys"):
        return None
    if not setup_toolchain:
        if s.value("toolchain_prompted"):
            return None
        s.setValue("toolchain_prompted", 1)
        if QMessageBox.question(w, "Welcome to Dobby",
                                "Dobby uses free open-source FPGA tools (Yosys, nextpnr, Icarus Verilog …).\n\n"
                                "Download and set them up now? (about 600 MB, one time)") != QMessageBox.Yes:
            return None
    d = dialogs.ToolsDialog(w)
    d.show()
    d._install()
    d.finished.connect(w.refresh)
    return d
