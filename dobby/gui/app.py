import sys
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from .. import __version__
from . import theme


def run_gui(path=None):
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
    else:
        recent = w._recent()
        if recent and Path(recent[0]).exists():
            w.open_project(recent[0])
    w.show()
    return app.exec()
