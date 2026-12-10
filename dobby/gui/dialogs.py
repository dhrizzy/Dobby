from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import devices, tools
from .theme import C

KIND_TEXT = {"open": "Full open-source flow: synthesis → P&R → bitstream → program",
             "vendor": "Vendor tool backend (needs the vendor tool installed); quick estimates with open synthesis",
             "synth-only": "Synthesis + resource/power estimates (no P&R backend for this family yet)",
             "asic": "ASIC: Yosys synthesis to a liberty library (or generic CMOS) + area/power estimate"}


class DeviceForm(QWidget):
    """Family / part / package pickers shared by the New-project and Settings dialogs."""

    def __init__(self, family="iCE40", part=None, package=None):
        super().__init__()
        self.family = QComboBox()
        for name, f in devices.FAMILIES.items():
            self.family.addItem(f"{name}  —  {f['vendor']}", name)
        self.part = QComboBox(editable=True)
        self.package = QComboBox(editable=True)
        self.kind = QLabel(wordWrap=True)
        self.kind.setStyleSheet(f"color: {C['dim']}")
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        f.addRow("Family", self.family)
        f.addRow("Part / device", self.part)
        f.addRow("Package", self.package)
        f.addRow("", self.kind)
        self.family.currentIndexChanged.connect(self._family_changed)
        self.part.currentTextChanged.connect(self._part_changed)
        self.family.setCurrentIndex(max(0, self.family.findData(family)))
        self._family_changed()
        if part:
            self.part.setCurrentText(part)
        if package is not None:
            self.package.setCurrentText(package)

    def _family_changed(self):
        fam = self.family.currentData()
        self.part.blockSignals(True)
        self.part.clear()
        self.part.addItems(list(devices.FAMILIES[fam]["parts"]))
        self.part.blockSignals(False)
        self._part_changed(self.part.currentText())
        self.kind.setText(KIND_TEXT[devices.flow_kind(fam)])

    def _part_changed(self, part):
        pk = devices.FAMILIES[self.family.currentData()]["parts"].get(part, [""])
        self.package.clear()
        self.package.addItems(pk)
        self.package.setEnabled(pk != [""])

    def values(self):
        return self.family.currentData(), self.part.currentText().strip(), self.package.currentText().strip()


class NewProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Project")
        self.setMinimumWidth(520)
        self.name = QLineEdit("my_design")
        self.loc = QLineEdit(str(Path.home() / "DobbyProjects"))
        browse = QPushButton("Browse…")
        browse.clicked.connect(lambda: self.loc.setText(QFileDialog.getExistingDirectory(self, "Location",
                                                                                          self.loc.text()) or
                                                        self.loc.text()))
        row = QHBoxLayout()
        row.addWidget(self.loc)
        row.addWidget(browse)
        self.device = DeviceForm()
        self.template = QCheckBox("Start from blinky template (RTL + testbench + board constraints)")
        self.template.setChecked(True)
        form = QFormLayout()
        form.addRow("Project name", self.name)
        form.addRow("Location", row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.device)
        lay.addWidget(self.template)
        lay.addWidget(bb)

    def directory(self):
        return Path(self.loc.text()) / self.name.text().strip()


class ProjectSettingsDialog(QDialog):
    def __init__(self, proj, parent=None):
        super().__init__(parent)
        self.proj = proj
        self.setWindowTitle(f"Project Settings — {proj.name}")
        self.setMinimumWidth(560)
        self.device = DeviceForm(proj.family, proj.part, proj.package)
        self.top = QLineEdit(proj.top)
        self.sim_top = QLineEdit(proj.sim_top)
        self.sim_tool = QComboBox()
        self.sim_tool.addItems(["auto", "iverilog", "verilator", "ghdl"])
        self.sim_tool.setCurrentText(proj.sim_tool)
        self.backend = QComboBox()
        self.backend.addItems(["auto", "open", "vendor"])
        self.backend.setCurrentText(proj.backend)
        self.freq = QDoubleSpinBox()
        self.freq.setDecimals(3)
        self.freq.setRange(0.001, 5000)
        self.freq.setSuffix(" MHz")
        self.freq.setValue(proj.freq_mhz)
        self.board = QLineEdit(proj.board, placeholderText="openFPGALoader board, e.g. icebreaker, ulx3s, tangnano9k")
        self.liberty = QLineEdit(proj.liberty, placeholderText="ASIC only: path to standard-cell .lib")
        self.defines = QLineEdit(" ".join(proj.defines), placeholderText="NAME or NAME=VALUE, space separated")
        f = QFormLayout()
        f.addRow("Top module", self.top)
        f.addRow("Simulation top", self.sim_top)
        f.addRow("Simulator", self.sim_tool)
        f.addRow("Backend", self.backend)
        f.addRow("Target clock", self.freq)
        f.addRow("Board", self.board)
        f.addRow("Liberty", self.liberty)
        f.addRow("Defines", self.defines)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.device)
        lay.addLayout(f)
        lay.addWidget(bb)

    def apply(self):
        p = self.proj
        p.family, p.part, p.package = self.device.values()
        p.top, p.sim_top = self.top.text().strip() or "top", self.sim_top.text().strip() or "tb"
        p.sim_tool, p.backend = self.sim_tool.currentText(), self.backend.currentText()
        p.freq_mhz, p.board, p.liberty = self.freq.value(), self.board.text().strip(), self.liberty.text().strip()
        p.defines = self.defines.text().split()
        p.save()


class ToolsDialog(QDialog):
    """Tool directories + live toolchain check."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings — Toolchain")
        self.resize(760, 560)
        self.dirs = QPlainTextEdit("\n".join(tools.load_config().get("tool_dirs", [])))
        self.dirs.setPlaceholderText("One directory per line, e.g.\nC:/oss-cad-suite\n/opt/Xilinx/Vivado/2024.2/bin")
        self.dirs.setMaximumHeight(110)
        add = QPushButton("Add directory…")
        add.clicked.connect(self._add)
        rescan = QPushButton("Re-scan")
        rescan.clicked.connect(self.rescan)
        self.install = QPushButton("Download open-source toolchain")
        self.install.setToolTip(f"Downloads the latest {tools.suite_asset_name()} (~600 MB) into ~/.dobby")
        self.install.clicked.connect(self._install)
        self.progress = QLabel()
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Tool", "Location"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        hint = QLabel('Open-source tools come from <a href="https://github.com/YosysHQ/oss-cad-suite-build/releases">'
                      "OSS CAD Suite</a>. Unpack it to ~/.dobby/oss-cad-suite (auto-detected) or list it above.")
        hint.setOpenExternalLinks(True)
        hint.setWordWrap(True)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(rescan)
        row.addWidget(self.install)
        row.addWidget(self.progress, 1)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Extra tool directories"))
        lay.addWidget(self.dirs)
        lay.addLayout(row)
        lay.addWidget(hint)
        lay.addWidget(self.table, 1)
        lay.addWidget(bb)
        self.rescan()

    def _install(self):
        import threading
        from collections import deque
        from PySide6.QtCore import QTimer
        self.install.setEnabled(False)
        msgs, state = deque(), {}

        def work():
            try:
                tools.install_oss_cad_suite(msgs.append)
                state["ok"] = True
            except Exception as e:  # network / disk errors are shown, not raised
                msgs.append(f"Failed: {e}")
                state["ok"] = False

        def poll():
            while msgs:
                self.progress.setText(msgs.popleft())
            if "ok" in state:
                self._timer.stop()
                self.install.setEnabled(True)
                self.rescan()

        threading.Thread(target=work, daemon=True).start()
        self._timer = QTimer(self, interval=200, timeout=poll)
        self._timer.start()

    def _add(self):
        d = QFileDialog.getExistingDirectory(self, "Tool directory")
        if d:
            self.dirs.appendPlainText(d)

    def _store(self):
        cfg = tools.load_config()
        cfg["tool_dirs"] = [l.strip() for l in self.dirs.toPlainText().splitlines() if l.strip()]
        tools.save_config(cfg)

    def rescan(self):
        self._store()
        rows = tools.report()
        self.table.setRowCount(len(rows))
        for i, (name, path) in enumerate(rows):
            a, b = QTableWidgetItem(name), QTableWidgetItem(path or "not found")
            b.setForeground(QColor(C["ok"] if path else C["dim"]))
            for it in (a, b):
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 0, a)
            self.table.setItem(i, 1, b)
        self.table.resizeColumnToContents(0)

    def save(self):
        self._store()
        self.accept()
