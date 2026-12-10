from PySide6.QtGui import QColor, QPalette

C = dict(bg="#1e1f22", panel="#2b2d30", alt="#26282b", text="#dfe1e5", dim="#8c8f94", accent="#4e9cff",
         sel="#2f4a6d", err="#f26d6d", warn="#e8b85c", ok="#6cc679", wave="#5fd38d", bus="#e0c25c", x="#f26d6d",
         grid="#3a3c40", cursor="#ffb347")

QSS = f"""
QMainWindow, QDialog {{ background: {C['bg']}; }}
QDockWidget::title {{ background: {C['panel']}; padding: 4px 8px; font-weight: 600; }}
QTreeWidget, QListWidget, QPlainTextEdit, QTextBrowser, QTableWidget, QLineEdit, QComboBox, QDoubleSpinBox,
QSpinBox {{ background: {C['alt']}; border: 1px solid #3c3f44; selection-background-color: {C['sel']}; }}
QTabBar::tab {{ background: {C['panel']}; padding: 5px 12px; border: 1px solid #3c3f44; border-bottom: none; }}
QTabBar::tab:selected {{ background: {C['alt']}; border-top: 2px solid {C['accent']}; }}
QToolBar {{ background: {C['panel']}; border: none; spacing: 4px; padding: 2px; }}
QPushButton {{ background: #3a3d42; border: 1px solid #4a4d52; padding: 4px 12px; border-radius: 3px; }}
QPushButton:hover {{ background: #45494f; }}
QPushButton:default {{ border-color: {C['accent']}; }}
QHeaderView::section {{ background: {C['panel']}; border: none; padding: 4px; }}
QStatusBar {{ background: {C['panel']}; }}
"""


def apply(app):
    app.setStyle("Fusion")
    p = QPalette()
    for role, col in [(QPalette.Window, C["bg"]), (QPalette.WindowText, C["text"]), (QPalette.Base, C["alt"]),
                      (QPalette.AlternateBase, C["panel"]), (QPalette.Text, C["text"]), (QPalette.Button, "#3a3d42"),
                      (QPalette.ButtonText, C["text"]), (QPalette.Highlight, C["sel"]),
                      (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, C["panel"]),
                      (QPalette.ToolTipText, C["text"]), (QPalette.PlaceholderText, C["dim"]),
                      (QPalette.Link, C["accent"])]:
        p.setColor(role, QColor(col))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(C["dim"]))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(C["dim"]))
    app.setPalette(p)
    app.setStyleSheet(QSS)
