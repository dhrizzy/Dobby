from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase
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
        self.cocotb = QLineEdit(proj.cocotb_test, placeholderText="optional, e.g. sim/test_top.py")
        self.cocotb.setToolTip("A cocotb test file (Python). When set, Simulate runs it against the design top "
                               "instead of the HDL testbench.")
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
        self.formal_mode = QComboBox()
        self.formal_mode.addItems(["prove", "bmc", "cover"])
        self.formal_mode.setCurrentText(proj.formal_mode)
        self.formal_depth = QDoubleSpinBox()
        self.formal_depth.setDecimals(0)
        self.formal_depth.setRange(1, 10000)
        self.formal_depth.setValue(proj.formal_depth)
        f = QFormLayout()
        f.addRow("Top module", self.top)
        f.addRow("Simulation top", self.sim_top)
        f.addRow("Simulator", self.sim_tool)
        f.addRow("cocotb test", self.cocotb)
        f.addRow("Backend", self.backend)
        f.addRow("Target clock", self.freq)
        f.addRow("Board", self.board)
        f.addRow("Liberty", self.liberty)
        f.addRow("Defines", self.defines)
        f.addRow("Formal mode", self.formal_mode)
        f.addRow("Formal depth", self.formal_depth)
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
        p.cocotb_test = self.cocotb.text().strip()
        p.freq_mhz, p.board, p.liberty = self.freq.value(), self.board.text().strip(), self.liberty.text().strip()
        p.defines = self.defines.text().split()
        p.formal_mode, p.formal_depth = self.formal_mode.currentText(), int(self.formal_depth.value())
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
        from PySide6.QtWidgets import QProgressBar
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.hide()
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
        lay.addWidget(self.bar)
        lay.addWidget(hint)
        lay.addWidget(self.table, 1)
        lay.addWidget(bb)
        self.rescan()

    def _install(self):
        import threading
        from collections import deque
        from PySide6.QtCore import QTimer
        self.install.setEnabled(False)
        self.bar.show()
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
                m = msgs.popleft()
                self.progress.setText(m)
                if m.strip().endswith("%") and m.strip()[:-1].isdigit():
                    self.bar.setValue(int(m.strip()[:-1]))
                elif m.startswith("Unpacking"):
                    self.bar.setRange(0, 0)  # busy while unpacking
            if "ok" in state:
                self.bar.setRange(0, 100)
                self.bar.setValue(100 if state["ok"] else 0)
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


class IPCatalogDialog(QDialog):
    """Pick an IP, set parameters, generate it into <project>/ip/ and add it to the sources."""

    def __init__(self, proj, parent=None):
        from PySide6.QtWidgets import QListWidget, QListWidgetItem, QMessageBox
        from ..core import ip
        super().__init__(parent)
        self.proj, self.ip, self.msg = proj, ip, QMessageBox
        self.setWindowTitle("IP Catalog")
        self.resize(820, 520)
        self.list = QListWidget()
        for name, (desc, _, _) in ip.CATALOG.items():
            it = QListWidgetItem(f"{name}\n  {desc}")
            it.setData(Qt.UserRole, name)
            self.list.addItem(it)
        self.list.currentItemChanged.connect(self._select)
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        gen = QPushButton("Generate && add to project")
        gen.setDefault(True)
        gen.clicked.connect(self._generate)
        right = QVBoxLayout()
        right.addWidget(self.form_host)
        right.addWidget(self.preview, 1)
        right.addWidget(gen)
        lay = QHBoxLayout(self)
        lay.addWidget(self.list, 1)
        lay.addLayout(right, 2)
        self.fields, self.created = {}, None
        self.list.setCurrentRow(0)

    def _select(self, it):
        while self.form.rowCount():
            self.form.removeRow(0)
        name = it.data(Qt.UserRole)
        self.name = name
        self.fields = {"__mod": QLineEdit(f"{name}_0")}
        self.form.addRow("Module name", self.fields["__mod"])
        for k, v in self.ip.CATALOG[name][1].items():
            self.fields[k] = QLineEdit(str(v))
            self.form.addRow(k, self.fields[k])
        for f in self.fields.values():
            f.textChanged.connect(self._preview)
        self._preview()

    def _values(self):
        return self.fields["__mod"].text().strip(), {k: f.text().strip() for k, f in self.fields.items()
                                                     if k != "__mod"}

    def _preview(self):
        try:
            self.preview.setPlainText(self.ip.generate(self.name, *self._values()))
        except (ValueError, KeyError) as e:
            self.preview.setPlainText(f"// {e}")

    def _generate(self):
        try:
            self.created = self.ip.add_to_project(self.proj, self.name, *self._values())
        except (ValueError, OSError) as e:
            self.msg.warning(self, "IP Catalog", str(e))
            return
        self.accept()


class ClockingWizardDialog(QDialog):
    def __init__(self, proj, parent=None):
        from PySide6.QtWidgets import QMessageBox
        from ..core import ip
        super().__init__(parent)
        self.proj, self.ip, self.msg, self.created = proj, ip, QMessageBox, None
        self.setWindowTitle(f"Clocking Wizard — {proj.family} {proj.part}")
        self.setMinimumWidth(560)
        self.fin, self.fout = QDoubleSpinBox(), QDoubleSpinBox()
        for s, v in ((self.fin, proj.freq_mhz), (self.fout, 100.0)):
            s.setDecimals(3)
            s.setRange(1, 1000)
            s.setSuffix(" MHz")
            s.setValue(v)
        self.mod = QLineEdit("sys_pll")
        self.out = QPlainTextEdit(readOnly=True)
        self.out.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        f = QFormLayout()
        f.addRow("Input clock", self.fin)
        f.addRow("Output clock", self.fout)
        f.addRow("Module name", self.mod)
        gen = QPushButton("Generate PLL")
        gen.setDefault(True)
        gen.clicked.connect(self._generate)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(gen)
        lay.addWidget(self.out, 1)

    def _generate(self):
        try:
            self.created, log = self.ip.pll(self.proj, self.fin.value(), self.fout.value(), self.mod.text().strip())
        except (ValueError, RuntimeError) as e:
            self.msg.warning(self, "Clocking Wizard", str(e))
            return
        self.out.setPlainText(log + f"\n\nWritten to {self.created} and added to the project.")


def parse_signals(text):
    """'state:4, count:8' -> [("state", 4), ("count", 8)] (LSB first); empty -> None."""
    out = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        name, _, width = part.partition(":")
        out.append((name.strip(), int(width or 1)))
    return out or None


class LogicAnalyserDialog(QDialog):
    """Add the capture core to the project, or read a capture from the board into the waveform viewer."""

    def __init__(self, proj, parent=None):
        from PySide6.QtWidgets import QMessageBox, QSpinBox
        super().__init__(parent)
        self.proj, self.msg, self.created, self.vcd = proj, QMessageBox, None, None
        self.setWindowTitle("Logic Analyser")
        self.setMinimumWidth(620)
        self.width_, self.depth, self.pre = QSpinBox(), QComboBox(), QSpinBox()
        self.width_.setRange(1, 32)
        self.width_.setValue(8)
        self.depth.addItems([str(1 << n) for n in range(6, 16)])
        self.depth.setCurrentText("1024")
        self.pre.setRange(0, 32766)
        self.pre.setValue(256)
        self.mask, self.value = QLineEdit("0"), QLineEdit("0")
        self.baud = QLineEdit("115200")
        self.signals = QLineEdit(placeholderText="e.g. state:4, count:4  (LSB first; default: one bus)")
        self.port = QLineEdit(placeholderText="COM3 or /dev/ttyUSB1")
        self.out = QPlainTextEdit(readOnly=True)
        self.out.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        f = QFormLayout()
        f.addRow("Probe width (bits)", self.width_)
        f.addRow("Samples", self.depth)
        f.addRow("Samples before trigger", self.pre)
        f.addRow("Trigger mask (hex)", self.mask)
        f.addRow("Trigger value (hex)", self.value)
        f.addRow("Baud rate", self.baud)
        f.addRow("Signal names", self.signals)
        f.addRow("Serial port", self.port)
        add = QPushButton("Add core to project")
        add.clicked.connect(self._add)
        read = QPushButton("Arm and read capture")
        read.clicked.connect(self._read)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(read)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Samples signals into block RAM around a trigger and sends them over the serial port. "
                             "Same idea as Manta and LiteScope, which do much more.", wordWrap=True))
        lay.addLayout(f)
        lay.addLayout(row)
        lay.addWidget(self.out, 1)

    def _add(self):
        from ..core import la
        try:
            text = la.core_verilog(self.width_.value(), int(self.depth.currentText()), self.pre.value(),
                                   int(self.mask.text() or "0", 16), int(self.value.text() or "0", 16),
                                   int(self.proj.freq_mhz * 1e6), int(self.baud.text()))
            sig = parse_signals(self.signals.text()) or [("probe_bus", self.width_.value())]
        except ValueError as e:
            self.msg.warning(self, "Logic Analyser", str(e))
            return
        out = self.proj.dir / "ip" / "dobby_la.v"
        out.parent.mkdir(exist_ok=True)
        out.write_text(text)
        self.proj.add_file(out)
        self.proj.save()
        self.created = out
        self.out.setPlainText(f"Written to {out} and added to the project.\n\nInstantiate it in your design and "
                              f"route la_tx/la_rx to the board's serial pins:\n\n{la_snippet(sig)}")

    def _read(self):
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtWidgets import QApplication
        from ..core import la
        if not self.port.text().strip():
            self.msg.warning(self, "Logic Analyser", "Enter the board's serial port first.")
            return
        QApplication.setOverrideCursor(_Qt.WaitCursor)
        try:
            width, pre, samples = la.read_serial(self.port.text().strip(), int(self.baud.text()))
            vcd = la.to_vcd(width, pre, samples, parse_signals(self.signals.text()), 1e9 / (self.proj.freq_mhz * 1e6))
        except (RuntimeError, ValueError, OSError) as e:
            self.msg.warning(self, "Logic Analyser", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.proj.build.mkdir(parents=True, exist_ok=True)
        self.vcd = self.proj.build / "la.vcd"
        self.vcd.write_text(vcd)
        self.accept()


def la_snippet(signals):
    from ..core import la
    return la.instance_snippet(signals)


class IOPlannerDialog(QDialog):
    """Pin + IO-standard table for every top-level port bit (ports come from the elaborated netlist)."""

    def __init__(self, proj, port_list, parent=None):
        from PySide6.QtWidgets import QMessageBox
        from ..core import io_plan
        super().__init__(parent)
        self.proj, self.io, self.msg, self.created = proj, io_plan, QMessageBox, None
        ext = io_plan.ext_for(proj.family)
        self.setWindowTitle(f"I/O Planner — {proj.family} {proj.part}  ({ext} constraints)")
        self.resize(720, 560)
        existing = io_plan.read(proj)
        default_std = io_plan.DEFAULT_STD.get(ext, "")
        self.table = QTableWidget(len(port_list), 4)
        self.table.setHorizontalHeaderLabels(["Port", "Direction", "Pin / site", "I/O standard"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        for r, (name, d) in enumerate(port_list):
            pin, std = existing.get(name, ("", ""))
            for c, text in enumerate([name, d, pin, std or (default_std if pin else "")]):
                it = QTableWidgetItem(text)
                if c < 2:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        hint = QLabel("Leave a pin empty to let the tools place that port. Saving writes "
                      f"constraints/io{ext}, which replaces any other {ext} file in the project.")
        hint.setWordWrap(True)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.table, 1)
        lay.addWidget(hint)
        lay.addWidget(bb)

    def rows(self):
        t = self.table
        return [tuple(t.item(r, c).text() for c in range(4)) for r in range(t.rowCount())]

    def _save(self):
        try:
            self.created = self.io.write(self.proj, self.rows())
        except ValueError as e:
            self.msg.warning(self, "I/O Planner", str(e))
            return
        self.accept()
