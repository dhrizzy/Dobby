from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPalette

C = dict(bg="#1b1c1f", panel="#24262a", alt="#202226", card="#26282d", text="#e3e5e8", dim="#8d9198",
         accent="#4e9cff", accent2="#7c5cff", sel="#2c4870", err="#f26d6d", warn="#e8b85c", ok="#5fd38d",
         wave="#5fd38d", bus="#e0c25c", x="#f26d6d", grid="#34363b", cursor="#ffb347", border="#34373d")


def asset(name):
    return Path(__file__).resolve().parents[1] / "assets" / name


def icon():
    return QIcon(str(asset("icon.png")))


QSS = f"""
QMainWindow, QDialog {{ background: {C['bg']}; }}
QWidget {{ font-size: 10pt; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {C['panel']}; padding: 6px 10px; font-weight: 600; color: {C['dim']}; }}
QTreeWidget, QListWidget, QPlainTextEdit, QTextBrowser, QTableWidget, QLineEdit, QComboBox, QDoubleSpinBox,
QSpinBox {{ background: {C['alt']}; border: 1px solid {C['border']}; border-radius: 6px;
           selection-background-color: {C['sel']}; }}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {{ padding: 4px 6px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {C['accent']}; }}
QTreeWidget::item, QListWidget::item {{ padding: 3px 2px; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: #2a2d33; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {C['dim']}; padding: 7px 14px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {C['text']}; border-bottom: 2px solid {C['accent']}; }}
QTabBar::tab:hover {{ color: {C['text']}; }}
QToolBar {{ background: {C['panel']}; border: none; border-bottom: 1px solid {C['border']}; spacing: 2px;
           padding: 4px 6px; }}
QToolButton {{ padding: 5px 9px; border-radius: 6px; }}
QToolButton:hover {{ background: #33363d; }}
QPushButton {{ background: #33363d; border: 1px solid #40444b; padding: 6px 14px; border-radius: 6px; }}
QPushButton:hover {{ background: #3c4048; }}
QPushButton:default {{ border-color: {C['accent']}; }}
QPushButton#primaryAction {{ background: {C['accent']}; color: white; border: none; text-align: left;
                            padding: 10px 16px; font-weight: 600; }}
QPushButton#primaryAction:hover {{ background: #67acff; }}
QPushButton#action {{ text-align: left; padding: 10px 16px; }}
QPushButton#link {{ background: transparent; border: none; color: {C['accent']}; padding: 2px 0; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QFrame#card {{ background: {C['card']}; border: 1px solid {C['border']}; border-radius: 12px; }}
QLabel#cardTitle {{ font-size: 12pt; font-weight: 700; }}
QLabel#hero {{ font-size: 28pt; font-weight: 800; color: {C['text']}; }}
QLabel#tagline {{ font-size: 12pt; color: {C['dim']}; }}
QLabel#muted {{ color: {C['dim']}; }}
QLabel#stepNum {{ background: {C['accent']}; color: white; border-radius: 14px; font-weight: 700; }}
QWidget#startBody {{ background: {C['bg']}; }}
QListWidget#recentList {{ background: transparent; border: none; }}
QListWidget#recentList::item {{ padding: 8px 6px; border-radius: 6px; }}
QHeaderView::section {{ background: {C['panel']}; border: none; padding: 5px; }}
QStatusBar {{ background: {C['panel']}; border-top: 1px solid {C['border']}; }}
QProgressBar {{ background: {C['alt']}; border: none; border-radius: 4px; }}
QProgressBar::chunk {{ background: {C['accent']}; border-radius: 4px; }}
QToolTip {{ background: {C['panel']}; color: {C['text']}; border: 1px solid {C['border']}; padding: 6px; }}
QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; border: none; width: 10px; height: 10px; }}
QScrollBar::handle {{ background: #3a3d44; border-radius: 5px; min-height: 24px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QMenu {{ background: {C['panel']}; border: 1px solid {C['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {C['sel']}; }}
"""


def apply(app):
    app.setStyle("Fusion")
    app.setWindowIcon(icon())
    p = QPalette()
    for role, col in [(QPalette.Window, C["bg"]), (QPalette.WindowText, C["text"]), (QPalette.Base, C["alt"]),
                      (QPalette.AlternateBase, C["panel"]), (QPalette.Text, C["text"]), (QPalette.Button, "#33363d"),
                      (QPalette.ButtonText, C["text"]), (QPalette.Highlight, C["sel"]),
                      (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, C["panel"]),
                      (QPalette.ToolTipText, C["text"]), (QPalette.PlaceholderText, C["dim"]),
                      (QPalette.Link, C["accent"])]:
        p.setColor(role, QColor(col))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(C["dim"]))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(C["dim"]))
    app.setPalette(p)
    app.setStyleSheet(QSS)
