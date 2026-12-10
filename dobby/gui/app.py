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
    from ..core import tools
    from . import dialogs
    s = QSettings("Dobby", "Dobby")

    def first_run():
        """Installer hand-off / first launch: get the open-source toolchain without any manual steps."""
        if tools.find("yosys"):
            return
        if not setup_toolchain:
            if s.value("toolchain_prompted"):
                return
            s.setValue("toolchain_prompted", 1)
            if QMessageBox.question(w, "Welcome to Dobby",
                                    "Dobby uses free open-source FPGA tools (Yosys, nextpnr, Icarus Verilog …).\n\n"
                                    "Download and set them up now? (about 600 MB, one time)") != QMessageBox.Yes:
                return
        d = dialogs.ToolsDialog(w)
        d.show()
        d._install()
        d.finished.connect(w.refresh)

    QTimer.singleShot(300, first_run)
    return app.exec()
