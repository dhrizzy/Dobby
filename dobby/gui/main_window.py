"""Dobby main window: flow navigator, sources, tabbed editors/viewers, log + messages."""
import html
import re
import shlex
import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from ..core import devices, flow, power, project, reports
from . import dialogs
from .editor import EditorPane
from .schematic import SchematicPanel
from .theme import C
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
        self.settings = QSettings("Dobby", "Dobby")
        self.project = None
        self.runner = None
        self._thread = None
        self._after = None
        self._lines = deque()

        self.tabs = QTabWidget(tabsClosable=True, movable=True, documentMode=True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.setCentralWidget(self.tabs)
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
        groups = [
            ("PROJECT MANAGER", [("Project Settings…", self.project_settings), ("Add Sources…", self.add_sources),
                                 ("New Source File…", self.new_source), ("Toolchain Settings…", self.tool_settings)]),
            ("IP INTEGRATOR", [("IP Catalog…", self.ip_catalog), ("Clocking Wizard…", self.clocking_wizard)]),
            ("SIMULATION", [("Run Behavioral Simulation", lambda: self.run(["sim"], self._after_sim)),
                            ("Open Waveform", lambda: self.open_waveform(flow.vcd_path(self.project))),
                            ("Run Post-Synthesis Simulation", lambda: self.run(
                                ["synth", "postsim"], lambda: self.open_waveform(self.project.build / "postsim.vcd")))]),
            ("VERIFICATION", [("Run Formal Verification", self.run_formal),
                              ("Open Counterexample Trace", self._open_trace)]),
            ("RTL ANALYSIS", [("Run Linter", lambda: self.run(["lint"])),
                              ("I/O Planner…", self.io_planner),
                              ("Open Elaborated Schematic",
                               lambda: self.run(["rtl"], lambda: self.open_schematic(self.project.build / "rtl.json")))]),
            ("SYNTHESIS", [("Run Synthesis", lambda: self.run(["synth"])),
                           ("Synthesized Schematic", lambda: self.open_schematic(
                               self.project.build / f"{self.project.top}.json")),
                           ("Utilization Report", lambda: self.open_any(self.project.build / "utilization.rpt"))]),
            ("IMPLEMENTATION", [("Run Implementation", lambda: self.run(self.needed("pnr"))),
                                ("Implementation Log", lambda: self.open_any(self.project.build / "pnr.log"))]),
            ("PROGRAM AND DEBUG", [("Generate Bitstream", lambda: self.run(self.needed("bitstream"))),
                                   ("Program Device", lambda: self.run(["program"]))]),
            ("POWER", [("Report Power", lambda: self.run(
                (["synth"] if not (self.project.build / "stat.json").exists() else []) + ["power"],
                lambda: self.open_any(self.project.build / "power.rpt")))]),
            ("VENDOR TOOLS", [("Run in Vendor Tool", lambda: self.run(["vendor"])),
                              ("Open Vendor Script", self._open_vendor_script)]),
        ]
        for g, items in groups:
            top = QTreeWidgetItem([g])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setForeground(0, QColor(C["dim"]))
            for label, fn in items:
                it = QTreeWidgetItem([label])
                self._nav_actions[id(it)] = fn
                top.addChild(it)
            self.nav.addTopLevelItem(top)
            top.setExpanded(True)
        self.d_nav = self._dock("Flow Navigator", self.nav, Qt.LeftDockWidgetArea)

        self.src = QTreeWidget(headerHidden=True)
        self.src.itemDoubleClicked.connect(lambda it, _: it.data(0, Qt.UserRole) and
                                           self.open_any(self.project.abs(it.data(0, Qt.UserRole))))
        self.src.setContextMenuPolicy(Qt.CustomContextMenu)
        self.src.customContextMenuRequested.connect(self._src_menu)
        self.d_src = self._dock("Sources", self.src, Qt.LeftDockWidgetArea)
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
        act(m, "I/O Planner…", self.io_planner, "Ctrl+Shift+I")
        act(m, "Device Catalogue", self.device_catalogue)

        m = mb.addMenu("&View")
        for d in (self.d_nav, self.d_src, self.d_log, self.d_msg):
            m.addAction(d.toggleViewAction())
        act(m, "Project Summary", lambda: self.tabs.setCurrentWidget(self.summary))

        m = mb.addMenu("&Help")
        act(m, "Keyboard Shortcuts", self.shortcuts)
        act(m, "About Dobby", self.about)

        tb = self.addToolBar("Main")
        tb.setObjectName("main")
        tb.addAction("New", self.new_project)
        tb.addAction("Open", self.open_project_dialog)
        tb.addAction("Save", self.save_current)
        tb.addSeparator()
        tb.addAction("▶ Simulate", lambda: self.run(["sim"], self._after_sim))
        tb.addAction("Synthesize", lambda: self.run(["synth"]))
        tb.addAction("Implement", lambda: self.run(self.needed("pnr")))
        tb.addAction("Bitstream", lambda: self.run(self.needed("bitstream")))
        tb.addAction("Program", lambda: self.run(["program"]))
        tb.addAction("Power", lambda: self.run(["power"], lambda: self.open_any(self.project.build / "power.rpt")))
        tb.addSeparator()
        tb.addAction("■ Stop", self.cancel)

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
        if not p:
            self.st_label.setText("No project")
            self.summary.setHtml(WELCOME)
            return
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

    # ------------------------------------------------------------------ misc
    def shortcuts(self):
        QMessageBox.information(self, "Shortcuts", SHORTCUTS)

    def about(self):
        QMessageBox.about(self, "About Dobby",
                          f"<h3>Dobby {__version__}</h3><p>Cross-platform FPGA &amp; ASIC design suite.</p>"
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

WELCOME = f"""<div style="padding:24px">
<h1 style="color:{C['accent']}">Dobby</h1>
<p>FPGA &amp; ASIC design suite — simulation, synthesis, implementation, bitstreams, programming and power.</p>
<p><b>File → New Project</b> (Ctrl+Shift+N) to start from a template, or <b>File → Open Project</b>.</p>
<p>Check <b>Tools → Toolchain Settings</b> to see which tools were found.</p></div>"""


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
