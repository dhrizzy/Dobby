"""Dobby main window: flow navigator, sources, tabbed editors/viewers, log + messages."""
import html
import re
import shlex
import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QStackedWidget, QStyle, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from ..core import devices, flow, power, project, reports, tools
from . import dialogs
from .editor import EditorPane
from .schematic import SchematicPanel
from .start import GLOSSARY, StartPage
from .theme import C, icon
from .waveform import WaveformPanel

RX_ERR = re.compile(r"\bERROR\b|\berror:|%Error|\bError:|\bFATAL\b")
RX_WARN = re.compile(r"\bWARNING\b|\bwarning:|%Warning|\bWarning:")
RX_LOC = re.compile(r"([\w./\\:-]+\.(?:sv|v|vh|vhd|vhdl|pcf|lpf|cst|xdc|pdc|sdc))[:(](\d+)")
HDL_FILTER = "HDL & constraints (*.v *.sv *.vh *.svh *.vhd *.vhdl *.pcf *.lpf *.cst *.xdc *.pdc *.sdc);;All files (*)"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Dobby {__version__}")
        self.resize(1440, 900)
        self.setAcceptDrops(True)
        self.settings = QSettings(QApplication.organizationName() or "Dobby", "Dobby")  # tests use their own store
        self.project = None
        self.runner = None
        self._thread = None
        self._after = None
        self._lines = deque()

        self.setWindowIcon(icon())
        self.tabs = QTabWidget(tabsClosable=True, movable=True, documentMode=True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.start = StartPage()
        self.start.new_project.connect(self.new_project)
        self.start.open_project.connect(self.open_project_dialog)
        self.start.open_example.connect(self.open_file_dialog)
        self.start.open_recent.connect(self._open_recent)
        self.start.setup_toolchain.connect(self.tool_settings)
        self.start.glossary.connect(self.glossary)
        self.start.open_example_project.connect(self.open_example)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)
        self.summary = QTextBrowser(openExternalLinks=False)
        self.summary.anchorClicked.connect(lambda u: self.open_any(u.toLocalFile()))
        self.summary.setOpenLinks(False)
        self.tabs.addTab(self.summary, "Project Summary")
        self.tabs.tabBar().setTabButton(0, self.tabs.tabBar().ButtonPosition.RightSide, None)

        self._build_docks()
        self._build_menus()
        self._build_status()
        self.timer = QTimer(self, interval=50, timeout=self._drain)
        self.timer.start()
        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self._file_changed)
        self.refresh()
        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    # ------------------------------------------------------------------ layout
    def _dock(self, title, widget, area):
        d = QDockWidget(title, self)
        d.setObjectName(title)
        d.setWidget(widget)
        self.addDockWidget(area, d)
        return d

    def _build_docks(self):
        self.nav = QTreeWidget(headerHidden=True)
        self.nav.itemActivated.connect(self._nav_activate)
        self.nav.itemDoubleClicked.connect(self._nav_activate)
        self._nav_actions = {}
        P = lambda: self.project
        steps = [
            ("1", "Write your design", "Your HDL files, the chip/board and which pins to use.", None, [
                ("Add or create source files…", self.add_sources, "Add existing Verilog/VHDL files to the project."),
                ("New source file…", self.new_source, "Create a new, empty Verilog module."),
                ("Board, chip and clock…", self.project_settings, "Change the FPGA, board, clock speed and top module."),
                ("Pick pins (I/O Planner)…", self.io_planner, "Choose which chip pin each input/output uses."),
                ("Check code for mistakes (lint)", lambda: self.run(["lint"]),
                 "Finds typos, width mismatches and other common HDL mistakes in seconds.")]),
            ("2", "Simulate", "Run the design on your PC and look at the signals — no board needed.", "sim", [
                ("Run simulation   F5", lambda: self.run(["sim"], self._after_sim),
                 "Runs your testbench and opens the waveform viewer."),
                ("Open waveform", lambda: self.open_waveform(flow.vcd_path(P())), "Show the last simulation result.")]),
            ("3", "Synthesize", "Turn your code into real logic: LUTs, flip-flops, RAM.", "synth", [
                ("Run synthesis   F7", lambda: self.run(["synth"]),
                 "Converts HDL into chip resources and reports how many are used."),
                ("View schematic", lambda: self.run(["rtl"], lambda: self.open_schematic(P().build / "rtl.json")),
                 "Draws your design as a circuit diagram."),
                ("Resource usage report", lambda: self.open_any(P().build / "utilization.rpt"),
                 "How many LUTs, flip-flops and other blocks your design needs.")]),
            ("4", "Place & route", "Fit the logic onto the chip, wire it up and check the speed.", "pnr", [
                ("Run place & route   F8", lambda: self.run(self.needed("pnr")),
                 "Places every element on the chip, routes the wires and reports the maximum clock speed."),
                ("Place & route log", lambda: self.open_any(P().build / "pnr.log"), "Detailed tool output.")]),
            ("5", "Program the board", "Create the bitstream and load it onto your FPGA.", "bitstream", [
                ("Generate bitstream   F9", lambda: self.run(self.needed("bitstream")),
                 "Creates the file that configures the FPGA (runs earlier steps if needed)."),
                ("Program device   F10", lambda: self.run(["program"]),
                 "Sends the bitstream to the board over USB. Set the board name in project settings.")]),
            ("+", "Advanced", "Power, IP blocks, verification and vendor tools.", None, [
                ("IP Catalog…", self.ip_catalog, "Ready-made blocks: FIFO, UART, SPI, PWM, RAM…"),
                ("Clocking Wizard (PLL)…", self.clocking_wizard, "Generate a different clock frequency."),
                ("Power estimate", lambda: self.run(
                    (["synth"] if not (P().build / "stat.json").exists() else []) + ["power"],
                    lambda: self.open_any(P().build / "power.rpt")), "Early estimate of how much power the design uses."),
                ("Post-synthesis simulation", lambda: self.run(
                    ["synth", "postsim"], lambda: self.open_waveform(P().build / "postsim.vcd")),
                 "Simulate the synthesized netlist instead of your source code."),
                ("Formal verification   F11", self.run_formal, "Mathematically prove your assertions always hold."),
                ("Open counterexample", self._open_trace, "Waveform showing how an assertion failed."),
                ("Synthesized schematic", lambda: self.open_schematic(P().build / f"{P().top}.json"),
                 "Circuit diagram after synthesis (chip primitives)."),
                ("Run in vendor tool", lambda: self.run(["vendor"]),
                 "Optional: use a vendor tool you already have installed (Vivado, Quartus…)."),
                ("Open vendor script", self._open_vendor_script, "The script Dobby writes for the vendor tool."),
                ("Toolchain settings…", self.tool_settings, "See which tools were found; download the toolchain.")]),
        ]
        self._steps = {}
        for num, title, tip, key, items in steps:
            top = QTreeWidgetItem([f"{num}  {title}"])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setToolTip(0, tip)
            top.setFlags(top.flags() & ~Qt.ItemIsSelectable)
            for label, fn, t in items:
                it = QTreeWidgetItem([label])
                it.setToolTip(0, t)
                self._nav_actions[id(it)] = fn
                top.addChild(it)
            self.nav.addTopLevelItem(top)
            top.setExpanded(num != "+")
            if key:
                self._steps[key] = (top, f"{num}  {title}")
        self.nav.setIndentation(14)
        self.d_nav = self._dock("Design flow", self.nav, Qt.LeftDockWidgetArea)

        self.src = QTreeWidget(headerHidden=True)
        self.src.itemDoubleClicked.connect(lambda it, _: it.data(0, Qt.UserRole) and
                                           self.open_any(self.project.abs(it.data(0, Qt.UserRole))))
        self.src.setContextMenuPolicy(Qt.CustomContextMenu)
        self.src.customContextMenuRequested.connect(self._src_menu)
        self.d_src = self._dock("Project files", self.src, Qt.LeftDockWidgetArea)
        self.splitDockWidget(self.d_nav, self.d_src, Qt.Vertical)

        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(50000)
        self.log.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.console = QLineEdit(placeholderText="Console: a step (sim, synth, pnr, bitstream, build…) or any tool "
                                                 "command, e.g.  yosys -p \"help synth_ice40\"")
        self.console.returnPressed.connect(self._console)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(self.log)
        lay.addWidget(self.console)
        self.d_log = self._dock("Log / Console", w, Qt.BottomDockWidgetArea)

        self.msgs = QTreeWidget()
        self.msgs.setHeaderLabels(["Severity", "Message", "Location"])
        self.msgs.setColumnWidth(0, 80)
        self.msgs.setColumnWidth(1, 800)
        self.msgs.itemDoubleClicked.connect(self._msg_open)
        self.d_msg = self._dock("Messages", self.msgs, Qt.BottomDockWidgetArea)
        self.tabifyDockWidget(self.d_log, self.d_msg)
        self.d_log.raise_()

    def _build_menus(self):
        mb = self.menuBar()

        def act(menu, text, fn, key=None):
            a = QAction(text, self)
            a.triggered.connect(fn)
            if key:
                a.setShortcut(QKeySequence(key))
            menu.addAction(a)
            return a

        m = mb.addMenu("&File")
        act(m, "New Project…", self.new_project, "Ctrl+Shift+N")
        act(m, "Open Project…", self.open_project_dialog, "Ctrl+O")
        self.recent = m.addMenu("Recent Projects")
        examples = m.addMenu("Open Example")
        for key, (name, desc, _) in project.EXAMPLES.items():
            a = examples.addAction(f"{name}  —  {desc}")
            a.triggered.connect(lambda _=False, k=key: self.open_example(k))
        self.recent.aboutToShow.connect(self._fill_recent)
        act(m, "Close Project", self.close_project)
        m.addSeparator()
        act(m, "New Source File…", self.new_source, "Ctrl+N")
        act(m, "Open File…", self.open_file_dialog, "Ctrl+Shift+O")
        act(m, "Save", self.save_current, QKeySequence.Save)
        act(m, "Save All", self.save_all, "Ctrl+Shift+S")
        m.addSeparator()
        act(m, "Open Waveform (VCD)…", lambda: self._open_filtered("Waveform", "VCD (*.vcd)"))
        act(m, "Open Netlist (Yosys JSON)…", lambda: self._open_filtered("Netlist", "Yosys JSON (*.json)"))
        m.addSeparator()
        act(m, "Exit", self.close, "Ctrl+Q")

        m = mb.addMenu("F&low")
        act(m, "Run Behavioral Simulation", lambda: self.run(["sim"], self._after_sim), "F5")
        act(m, "Run Linter", lambda: self.run(["lint"]), "F6")
        act(m, "Run Synthesis", lambda: self.run(["synth"]), "F7")
        act(m, "Run Implementation", lambda: self.run(self.needed("pnr")), "F8")
        act(m, "Generate Bitstream", lambda: self.run(self.needed("bitstream")), "F9")
        act(m, "Build All", lambda: self.run(["build"]), "Ctrl+B")
        act(m, "Program Device", lambda: self.run(["program"]), "F10")
        act(m, "Run Post-Synthesis Simulation", lambda: self.run(
            ["synth", "postsim"], lambda: self.open_waveform(self.project.build / "postsim.vcd")), "Shift+F5")
        act(m, "Run Formal Verification", self.run_formal, "F11")
        act(m, "Report Power", lambda: self.run(["power"], lambda: self.open_any(self.project.build / "power.rpt")))
        act(m, "Run in Vendor Tool", lambda: self.run(["vendor"]))
        m.addSeparator()
        act(m, "Cancel Running Step", self.cancel, "Ctrl+.")
        act(m, "Clean Build Directory", self.clean)

        m = mb.addMenu("&Tools")
        act(m, "Project Settings…", self.project_settings)
        act(m, "Toolchain Settings…", self.tool_settings)
        act(m, "IP Catalog…", self.ip_catalog, "Ctrl+I")
        act(m, "Clocking Wizard…", self.clocking_wizard)
        act(m, "Logic Analyser…", self.logic_analyser)
        act(m, "I/O Planner…", self.io_planner, "Ctrl+Shift+I")
        act(m, "Device Catalogue", self.device_catalogue)

        m = mb.addMenu("&View")
        for d in (self.d_nav, self.d_src, self.d_log, self.d_msg):
            m.addAction(d.toggleViewAction())
        act(m, "Project Summary", lambda: self.tabs.setCurrentWidget(self.summary))
        act(m, "Start page", self.show_start)

        m = mb.addMenu("&Help")
        act(m, "Getting started", self.show_start)
        act(m, "Glossary for beginners", self.glossary)
        act(m, "Keyboard Shortcuts", self.shortcuts)
        act(m, "About Dobby", self.about)

        tb = self.addToolBar("Main")
        tb.setObjectName("main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        st = self.style().standardIcon
        for ico, text, fn, tip in (
                (QStyle.SP_FileIcon, "New", self.new_project, "Create a new project from a working example"),
                (QStyle.SP_DialogOpenButton, "Open", self.open_project_dialog, "Open a project"),
                (QStyle.SP_DialogSaveButton, "Save", self.save_current, "Save the current file (Ctrl+S)"),
                (None, None, None, None),
                (QStyle.SP_MediaPlay, "Simulate", lambda: self.run(["sim"], self._after_sim),
                 "Step 2: run your testbench and open the waveform (F5)"),
                (QStyle.SP_FileDialogDetailedView, "Synthesize", lambda: self.run(["synth"]),
                 "Step 3: turn HDL into logic (F7)"),
                (QStyle.SP_FileDialogListView, "Place && route", lambda: self.run(self.needed("pnr")),
                 "Step 4: fit the design onto the chip (F8)"),
                (QStyle.SP_DriveHDIcon, "Bitstream", lambda: self.run(self.needed("bitstream")),
                 "Step 5: create the FPGA configuration file (F9)"),
                (QStyle.SP_ArrowUp, "Program", lambda: self.run(["program"]), "Load the bitstream onto the board (F10)"),
                (None, None, None, None),
                (QStyle.SP_MediaStop, "Stop", self.cancel, "Stop the running step (Ctrl+.)")):
            if ico is None:
                tb.addSeparator()
                continue
            a = tb.addAction(st(ico), text, fn)
            a.setToolTip(tip)

    def _build_status(self):
        self.st_label = QLabel()
        self.st_busy = QProgressBar(maximumWidth=160, maximumHeight=14)
        self.st_busy.setRange(0, 0)
        self.st_busy.hide()
        self.st_cancel = QPushButton("Cancel", clicked=self.cancel)
        self.st_cancel.hide()
        sb = self.statusBar()
        sb.addWidget(self.st_label, 1)
        sb.addPermanentWidget(self.st_busy)
        sb.addPermanentWidget(self.st_cancel)

    # ------------------------------------------------------------------ project
    def open_project(self, path):
        try:
            self.project = project.Project.load(path)
        except Exception as e:  # corrupt / unreadable project file
            QMessageBox.critical(self, "Open Project", f"Could not open {path}:\n{e}")
            return
        recent = [str(self.project.path)] + [r for r in self._recent() if r != str(self.project.path)]
        self.settings.setValue("recent", recent[:10])
        self.log_line(f"Opened project {self.project.path}")
        self.refresh()

    def _recent(self):
        r = self.settings.value("recent") or []
        return [r] if isinstance(r, str) else list(r)

    def _fill_recent(self):
        self.recent.clear()
        for r in self._recent():
            self.recent.addAction(r, lambda r=r: self.open_project(r))
        if not self._recent():
            self.recent.addAction("(none)").setEnabled(False)

    def new_project(self):
        d = dialogs.NewProjectDialog(self)
        if d.exec():
            fam, part, pkg = d.device.values()
            target = d.directory()
            if target.exists() and any(target.iterdir()) and QMessageBox.question(
                    self, "New Project", f"{target} is not empty. Create the project there anyway?") != \
                    QMessageBox.Yes:
                return
            p = project.create(target, d.name.text().strip() or "design", fam, part, pkg, d.template.isChecked())
            self.open_project(p.path)
            if p.sources:
                self.open_any(p.abs(p.sources[0]))

    def open_project_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open Project", str(Path.home()), "Dobby project (*.dobby)")
        if f:
            self.open_project(f)

    def close_project(self):
        if not self._confirm_close_editors():
            return
        while self.tabs.count() > 1:
            self.tabs.removeTab(1)
        self.project = None
        self.refresh()

    def project_settings(self):
        if not self._need_project():
            return
        d = dialogs.ProjectSettingsDialog(self.project, self)
        if d.exec():
            d.apply()
            self.refresh()

    def tool_settings(self):
        dialogs.ToolsDialog(self).exec()
        self.refresh()

    def add_sources(self):
        if not self._need_project():
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Add Sources", str(self.project.dir), HDL_FILTER)
        for f in files:
            self.project.add_file(f)
        self.project.save()
        self.refresh()

    def new_source(self):
        if not self._need_project():
            return
        name, ok = QInputDialog.getText(self, "New Source File", "File name (relative to project), e.g. rtl/uart.v")
        if not ok or not name.strip():
            return
        p = self.project.abs(name.strip())
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            mod = re.sub(r"\W", "_", p.stem)
            p.write_text(f"module {mod} (\n    input wire clk\n);\n\nendmodule\n" if p.suffix in (".v", ".sv") else "")
        self.project.add_file(p)
        self.project.save()
        self.refresh()
        self.open_any(p)

    def _src_menu(self, pos):
        it = self.src.itemAt(pos)
        rel = it.data(0, Qt.UserRole) if it else None
        if not rel:
            return
        m = QMenu(self)
        m.addAction("Open", lambda: self.open_any(self.project.abs(rel)))
        if Path(rel).suffix in (".v", ".sv", ".vhd", ".vhdl"):
            m.addAction("Set as top (module = file name)", lambda: self._set_top(Path(rel).stem))
        m.addAction("Remove from project", lambda: (self.project.remove_file(rel), self.project.save(),
                                                    self.refresh()))
        m.exec(self.src.viewport().mapToGlobal(pos))

    def _set_top(self, name):
        self.project.top = name
        self.project.save()
        self.refresh()

    def ip_catalog(self):
        if self._need_project():
            d = dialogs.IPCatalogDialog(self.project, self)
            if d.exec() and d.created:
                self.refresh()
                self.open_any(d.created)

    def clocking_wizard(self):
        if self._need_project():
            d = dialogs.ClockingWizardDialog(self.project, self)
            d.exec()
            if d.created:
                self.refresh()
                self.open_any(d.created)

    def logic_analyser(self):
        if self._need_project():
            d = dialogs.LogicAnalyserDialog(self.project, self)
            d.exec()
            if d.created:
                self.refresh()
            if d.vcd:
                self.open_any(d.vcd)

    def device_catalogue(self):
        rows = "".join(f"<tr><td><b>{html.escape(n)}</b></td><td>{html.escape(f['vendor'])}</td>"
                       f"<td>{devices.flow_kind(n)}</td><td>{html.escape(', '.join(f['parts']))}</td></tr>"
                       for n, f in devices.FAMILIES.items())
        b = QTextBrowser()
        b.setHtml(f"<h2>Device catalogue</h2><p>Any part number can be typed into Project Settings; these are the "
                  f"presets.</p><table cellpadding=4 border=0>{rows}</table>")
        self._add_tab(b, "Devices")

    # ------------------------------------------------------------------ files / tabs
    def _add_tab(self, w, title, tip=""):
        i = self.tabs.addTab(w, title)
        self.tabs.setTabToolTip(i, tip)
        self.tabs.setCurrentIndex(i)
        return w

    def _find_tab(self, key):
        for i in range(self.tabs.count()):
            if getattr(self.tabs.widget(i), "dobby_key", None) == key:
                return i
        return -1

    def open_any(self, path, line=None):
        path = Path(path)
        if not path.exists():
            self.log_line(f"WARNING: {path} does not exist yet — run the step that produces it.")
            return
        key = str(path.resolve())
        i = self._find_tab(key)
        if i >= 0:
            self.tabs.setCurrentIndex(i)
            w = self.tabs.widget(i)
            if line and isinstance(w, EditorPane):
                w.editor.goto_line(line)
            return w
        if path.suffix == ".dobby":
            return self.open_project(path)
        try:
            if path.suffix == ".vcd":
                w = WaveformPanel(path)
            elif path.suffix == ".json":
                w = SchematicPanel(path)
            else:
                w = EditorPane(path)
                w.editor.dirty_changed.connect(lambda d, w=w: self._mark(w, d))
                self.watcher.addPath(str(path))
        except Exception as e:  # unreadable or malformed file: report, never crash
            QMessageBox.warning(self, "Open", f"Could not open {path.name}:\n{e}")
            return
        w.dobby_key = key
        self._add_tab(w, path.name, key)
        if line and isinstance(w, EditorPane):
            w.editor.goto_line(line)
        return w

    def open_waveform(self, path):
        i = self._find_tab(str(Path(path).resolve()))
        if i >= 0:
            self.tabs.widget(i).reload()
            self.tabs.setCurrentIndex(i)
        else:
            self.open_any(path)

    def open_schematic(self, path):
        i = self._find_tab(str(Path(path).resolve()))
        if i >= 0:
            self.tabs.widget(i).load(path)
            self.tabs.setCurrentIndex(i)
        else:
            self.open_any(path)

    def _open_filtered(self, title, flt):
        f, _ = QFileDialog.getOpenFileName(self, f"Open {title}", str(self.project.dir if self.project else
                                                                       Path.home()), flt)
        if f:
            self.open_any(f)

    def open_file_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open File", str(self.project.dir if self.project else Path.home()),
                                           HDL_FILTER)
        if f:
            self.open_any(f)

    def _open_vendor_script(self):
        tool = devices.family(self.project.family).get("vendor_tool")
        self.open_any(self.project.build / (tool or "vendor") / "run.tcl")

    def _file_changed(self, path):
        """Reload editors whose file changed on disk; never discard unsaved edits."""
        i = self._find_tab(str(Path(path).resolve()))
        w = self.tabs.widget(i) if i >= 0 else None
        if not isinstance(w, EditorPane) or not Path(path).exists():
            return
        if Path(path) not in [Path(f) for f in self.watcher.files()]:
            self.watcher.addPath(path)  # editors that save via rename drop the watch
        disk = Path(path).read_text(encoding="utf-8", errors="replace")
        if disk == w.editor.toPlainText():
            return
        if w.editor.dirty:
            self.log_line(f"WARNING: {path} changed on disk; keeping your unsaved edits")
            return
        line = w.editor.textCursor().blockNumber() + 1
        w.editor.setPlainText(disk)
        w.editor.document().setModified(False)
        w.editor.goto_line(line)
        self.log_line(f"Reloaded {path} (changed on disk)")

    def io_planner(self):
        if not self._need_project():
            return

        def show():
            from ..core import io_plan
            try:
                ports = io_plan.ports(self.project.build / "rtl.json", self.project.top)
            except (OSError, ValueError, KeyError) as e:
                QMessageBox.warning(self, "I/O Planner", f"Could not read the top-level ports: {e}")
                return
            d = dialogs.IOPlannerDialog(self.project, ports, self)
            if d.exec() and d.created:
                self.refresh()
                self.open_any(d.created)

        self.run(["rtl"], show)

    def _mark(self, w, dirty):
        i = self.tabs.indexOf(w)
        if i >= 0:
            name = Path(w.dobby_key).name
            self.tabs.setTabText(i, name + (" *" if dirty else ""))

    def _editors(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count()) if isinstance(self.tabs.widget(i), EditorPane)]

    def save_current(self):
        w = self.tabs.currentWidget()
        if isinstance(w, EditorPane):
            w.editor.save()

    def save_all(self):
        for e in self._editors():
            if e.editor.dirty:
                e.editor.save()

    def close_tab(self, i):
        w = self.tabs.widget(i)
        if w is self.summary:
            return
        if isinstance(w, EditorPane) and w.editor.dirty:
            r = QMessageBox.question(self, "Unsaved changes", f"Save {Path(w.dobby_key).name}?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Save:
                w.editor.save()
        self.tabs.removeTab(i)
        if isinstance(w, EditorPane):
            self.watcher.removePath(str(w.editor.path))
        w.deleteLater()

    def _confirm_close_editors(self):
        dirty = [e for e in self._editors() if e.editor.dirty]
        if not dirty:
            return True
        r = QMessageBox.question(self, "Unsaved changes", f"{len(dirty)} file(s) have unsaved changes. Save them?",
                                 QMessageBox.SaveAll | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.SaveAll:
            self.save_all()
        return True

    # ------------------------------------------------------------------ running
    def _need_project(self):
        if self.project:
            return True
        QMessageBox.information(self, "Dobby", "Open or create a project first (File → New Project).")
        return False

    def needed(self, target):
        """Steps required to bring `target` up to date (skips stages whose outputs are newer than inputs)."""
        p = self.project
        if not p:
            return [target]
        order = ["synth", "pnr", "bitstream"]
        outs = {"synth": p.build / f"{p.top}.json", "pnr": p.build / "report.json",
                "bitstream": flow.bitstream_path(p)}
        inputs = [p.abs(f) for f in p.sources + p.constraints] + [p.path]
        newest = max((f.stat().st_mtime for f in inputs if f.exists()), default=0)
        steps = []
        for s in order[:order.index(target) + 1]:
            o = outs[s]
            if steps or not o or not o.exists() or o.stat().st_mtime < newest:
                steps.append(s)
            else:
                newest = o.stat().st_mtime
        return steps or [target]

    def run_formal(self):
        self.run(["formal"], after_fail=self._open_trace)

    def _open_trace(self):
        t = flow.formal_trace(self.project) if self.project else None
        if t:
            self.log_line(f"Counterexample / cover trace: {t}")
            self.open_waveform(t)
        else:
            self.log_line("No formal trace found (proof passed, or formal has not run).")

    def run(self, steps, after=None, raw=None, after_fail=None):
        if not self._need_project():
            return
        if self._thread and self._thread.is_alive():
            QMessageBox.information(self, "Dobby", "A step is already running (Flow → Cancel to stop it).")
            return
        self.save_all()
        self.msgs.clear()
        self.d_log.raise_()
        self.runner = flow.Runner(self.project, self._lines.append)
        self._after, self._after_fail = after, after_fail
        self._ok = None

        def work():
            try:
                self._ok = self.runner.run_command(raw) if raw else self.runner.run(steps)
            except Exception as e:  # never let a worker exception kill the UI
                self._lines.append(f"ERROR: internal: {e!r}")
                self._ok = False

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()
        self.st_busy.show()
        self.st_cancel.show()
        self.st_label.setText(f"Running: {' '.join(raw or steps)}")

    def cancel(self):
        if self.runner:
            self.runner.cancel()

    def clean(self):
        if not self.project or (self._thread and self._thread.is_alive()):
            return
        import shutil
        if QMessageBox.question(self, "Clean", f"Delete {self.project.build}?") == QMessageBox.Yes:
            shutil.rmtree(self.project.build, ignore_errors=True)
            self.refresh()

    def _console(self):
        text = self.console.text().strip()
        self.console.clear()
        if not text:
            return
        self.log_line(f"> {text}")
        words = text.split()
        if all(w in flow.STEPS or w == "build" for w in words):
            self.run(words, self._after_sim if words == ["sim"] else None)
        else:
            try:
                self.run([], raw=shlex.split(text, posix=True))
            except ValueError as e:
                self.log_line(f"ERROR: {e}")

    def _after_sim(self):
        self.open_waveform(flow.vcd_path(self.project))

    def _drain(self):
        n = 0
        while self._lines and n < 3000:
            self.log_line(self._lines.popleft())
            n += 1
        if self._thread and not self._thread.is_alive() and not self._lines:
            self._thread = None
            self.st_busy.hide()
            self.st_cancel.hide()
            ok = self._ok
            self.refresh()
            self.st_label.setText(self.st_label.text() + ("   ✔ done" if ok else "   ✘ failed — see Messages"))
            if not ok and self.msgs.topLevelItemCount():
                self.d_msg.raise_()
            after, fail = self._after, getattr(self, "_after_fail", None)
            self._after = self._after_fail = None
            if ok and after:
                after()
            elif not ok and fail:
                fail()

    def log_line(self, line):
        err, warn = RX_ERR.search(line), RX_WARN.search(line)
        if err or warn or line.startswith("====="):
            color = C["err"] if err else C["warn"] if warn else C["accent"]
            self.log.appendHtml(f'<span style="color:{color};white-space:pre">{html.escape(line)}</span>')
        else:
            self.log.appendPlainText(line)
        if err or warn:
            m = RX_LOC.search(line)
            it = QTreeWidgetItem(["Error" if err else "Warning", line.strip()[:400],
                                  f"{m.group(1)}:{m.group(2)}" if m else ""])
            it.setForeground(0, QColor(C["err"] if err else C["warn"]))
            self.msgs.addTopLevelItem(it)

    def _msg_open(self, it, _):
        loc = it.text(2)
        if loc and self.project:
            f, ln = loc.rsplit(":", 1)
            p = Path(f) if Path(f).is_absolute() else self.project.abs(f)
            self.open_any(p, int(ln))

    def _nav_activate(self, it, _col=0):
        fn = self._nav_actions.get(id(it))
        if fn and (self.project or fn in (self.tool_settings,)):
            fn()
        elif fn:
            self._need_project()

    # ------------------------------------------------------------------ summary
    def refresh(self):
        p = self.project
        self.setWindowTitle(f"Dobby {__version__}" + (f" — {p.name} [{p.path}]" if p else ""))
        self.src.clear()
        if bool(p) != getattr(self, "_docks_for_project", None):  # only on open/close, so docks the user hid stay hidden
            self._docks_for_project = bool(p)
            for d in (self.d_nav, self.d_src, self.d_log, self.d_msg):
                d.setVisible(bool(p))
        if not p:
            self.st_label.setText("No project open")
            self.start.refresh(self._recent(), bool(tools.find("yosys")))
            self.stack.setCurrentWidget(self.start)
            return
        self.stack.setCurrentWidget(self.tabs)
        done = {"sim": flow.vcd_path(p), "synth": p.build / "utilization.rpt", "pnr": p.build / "report.json",
                "bitstream": flow.bitstream_path(p)}
        for key, (item, text) in self._steps.items():
            ok = done[key] is not None and Path(done[key]).exists()
            item.setText(0, text + ("   ✔" if ok else ""))
            item.setForeground(0, QColor(C["ok"] if ok else C["text"]))
        self.st_label.setText(f"{p.name}  ·  {p.family} {p.part} {p.package}  ·  top: {p.top}  ·  {p.kind} flow")
        for title, lst in (("Design Sources", p.sources), ("Simulation Sources", p.testbenches),
                           ("Constraints", p.constraints)):
            g = QTreeWidgetItem([f"{title} ({len(lst)})"])
            for r in lst:
                c = QTreeWidgetItem([r + ("   (top)" if Path(r).stem == p.top and title == "Design Sources" else "")])
                c.setData(0, Qt.UserRole, r)
                if not p.abs(r).exists():
                    c.setForeground(0, QColor(C["err"]))
                g.addChild(c)
            self.src.addTopLevelItem(g)
            g.setExpanded(True)
        self.summary.setHtml(summary_html(p))

    def _open_recent(self, path):
        if self.project and str(self.project.path) == path:  # click + activate both fire on a double-click
            return
        if Path(path).exists():
            self.open_project(path)
        elif QMessageBox.question(self, "Missing project", f"{path} no longer exists. Remove it from the list?") \
                == QMessageBox.Yes:
            self.settings.setValue("recent", [r for r in self._recent() if r != path])
            self.refresh()

    def open_example(self, key):
        """Copy a bundled example into ~/DobbyProjects (never over an existing copy) and open it."""
        if self.project and not self._confirm_close_editors():
            return
        try:
            path = project.install_example(key, Path.home() / "DobbyProjects")
        except OSError as e:
            QMessageBox.warning(self, "Example", f"Could not copy the example: {e}")
            return
        self.open_project(path)
        readme = path.parent / "README.md"
        if readme.exists():
            self.open_any(readme)

    def show_start(self):
        if self.project:
            self.close_project()
        else:
            self.refresh()

    def glossary(self):
        b = QTextBrowser()
        b.setHtml("<div style='padding:12px'><h2>FPGA words, explained</h2><table cellpadding=6>" +
                  "".join(f"<tr><td valign=top><b>{html.escape(k)}</b></td><td>{v}</td></tr>" for k, v in GLOSSARY) +
                  "</table></div>")
        if self.project:
            self._add_tab(b, "Glossary")
        else:
            from PySide6.QtWidgets import QDialog, QVBoxLayout as V
            d = self._glossary_dlg = QDialog(self)
            d.setWindowTitle("Glossary")
            d.resize(720, 560)
            V(d).addWidget(b)
            d.show()

    # ------------------------------------------------------------------ misc
    def shortcuts(self):
        QMessageBox.information(self, "Shortcuts", SHORTCUTS)

    def about(self):
        QMessageBox.about(self, "About Dobby",
                          f"<h3>Dobby {__version__}</h3><p>Cross-platform FPGA &amp; ASIC design suite.</p>"
                          "<p>Made by <b>Dhruv Rohilla</b>.</p>"
                          "<p>Built on Yosys, nextpnr, Icarus Verilog, Verilator, GHDL and openFPGALoader; "
                          "bridges to Vivado, Quartus, Radiant, Gowin EDA and Libero.</p>")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            self.open_any(u.toLocalFile())

    def closeEvent(self, e):
        if not self._confirm_close_editors():
            e.ignore()
            return
        self.cancel()
        self.settings.setValue("geometry", self.saveGeometry())
        e.accept()


SHORTCUTS = """F5  Simulate        F6  Lint        F7  Synthesize
F8  Implement       F9  Bitstream   F10 Program     Ctrl+B Build all
Shift+F5 Post-synthesis simulation    F11 Formal verification    Ctrl+I IP catalog
Ctrl+.  Cancel      Ctrl+S Save     Ctrl+F Find     Ctrl+Shift+N New project

Waveform: Ctrl+wheel zoom · Shift+wheel pan · right-drag pan · click = cursor
          ←/→ jump to previous/next edge of selected signal · F fit · Del remove
Schematic: wheel zoom · drag to pan"""

def _row(cells, head=False):
    tag = "th" if head else "td"
    return "<tr>" + "".join(f"<{tag} align=left style='padding:3px 14px 3px 0'>{c}</{tag}>" for c in cells) + "</tr>"


def summary_html(p):
    b = p.build
    h = [f"<div style='padding:12px'><h2 style='color:{C['accent']}'>{html.escape(p.name)}</h2>",
         "<table>", _row(["Device", f"{html.escape(p.family)} {html.escape(p.part)} {html.escape(p.package)}"]),
         _row(["Flow", {"open": "Open-source (Yosys + nextpnr)", "vendor": "Vendor tool bridge",
                        "synth-only": "Synthesis + estimates", "asic": "ASIC"}[p.kind]]),
         _row(["Top / sim top", f"{html.escape(p.top)} / {html.escape(p.sim_top)}"]),
         _row(["Target clock", f"{p.freq_mhz:g} MHz"]), "</table>"]

    def status(label, f):
        if f and Path(f).exists():
            return _row([label, f"<span style='color:{C['ok']}'>✔ complete</span>",
                         f"<a href='{QUrl.fromLocalFile(str(f)).toString()}'>{Path(f).name}</a>"])
        return _row([label, f"<span style='color:{C['dim']}'>not run</span>", ""])

    h += ["<h3>Status</h3><table>", status("Simulation", flow.vcd_path(p)),
          status("Synthesis", b / "utilization.rpt"), status("Implementation", b / "report.json"),
          status("Bitstream", flow.bitstream_path(p)), status("Power", b / "power.rpt"), "</table>"]
    pnr = reports.load_pnr(b)
    if pnr.get("utilization"):
        h.append("<h3>Utilization (post-route)</h3><table>" + _row(["Resource", "Used", "Available", "%"], True))
        for k, (u, a) in sorted(pnr["utilization"].items(), key=lambda kv: -kv[1][0]):
            if u and a > 1:  # skip unused BELs and GND/VCC tie-offs
                pct = 100 * u / a
                col = C["err"] if pct > 90 else C["warn"] if pct > 70 else C["text"]
                h.append(_row([k, u, a, f"<span style='color:{col}'>{pct:.1f}%</span>"]))
        h.append("</table>")
    else:
        cells = reports.load_stat(b)
        if cells:
            h.append("<h3>Utilization (post-synthesis)</h3><table>" + _row(["Class", "Cells"], True))
            for k, n in sorted(reports.summarize(cells).items(), key=lambda kv: -kv[1]):
                h.append(_row([k, n]))
            extra = reports.stat_extra(b)
            for k, v in extra.items():
                h.append(_row([k.replace("_", " "), v]))
            h.append("</table>")
    if pnr.get("fmax"):
        h.append("<h3>Timing</h3><table>" + _row(["Clock", "Achieved", "Target", ""], True))
        for clk, (a, t) in pnr["fmax"].items():
            ok = a >= t
            h.append(_row([html.escape(clk), f"{a:.2f} MHz", f"{t:.2f} MHz",
                           f"<span style='color:{C['ok'] if ok else C['err']}'>{'MET' if ok else 'FAILED'}</span>"]))
        h.append("</table>")
        if pnr["paths"]:
            h.append("<p>Critical paths:</p><table>" + _row(["From", "To", "Delay", "Hops"], True))
            for cp in pnr["paths"][:5]:
                h.append(_row([html.escape(cp["src"]), html.escape(cp["dst"]), f"{cp['delay_ns']:.2f} ns",
                               cp["hops"]]))
            h.append("</table>")
    pw = power.load(b)
    if pw:
        tr = "%.1f%% (%s)" % (pw["alpha"] * 100, html.escape(pw["alpha_source"]))
        h.append("<h3>Power (estimate)</h3><table>" + _row(["Total", "<b>%.2f mW</b>" % pw["total_mw"]]) +
                 _row(["Dynamic", "%.2f mW" % pw["dynamic_mw"]]) + _row(["Static", "%.2f mW" % pw["static_mw"]]) +
                 _row(["Toggle rate", tr]) + "</table>")
    h.append("</div>")
    return "".join(h)
