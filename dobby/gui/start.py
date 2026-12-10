"""Start page: shown whenever no project is open (first launch, after closing a project)."""
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .theme import C, asset

STEPS = [
    ("1", "Describe", "Write what your circuit should do in Verilog or VHDL (Dobby gives you a working example)."),
    ("2", "Simulate", "Run it on your computer first and look at the waveforms — no board needed."),
    ("3", "Synthesize", "Dobby turns your code into real logic gates, flip-flops and LUTs."),
    ("4", "Place & route", "The gates are placed on the chip and wired together; timing is checked."),
    ("5", "Program", "A bitstream is generated and loaded onto your FPGA board over USB."),
]


def card(title=None):
    f = QFrame(objectName="card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(8)
    if title:
        t = QLabel(title, objectName="cardTitle")
        lay.addWidget(t)
    return f, lay


class StartPage(QScrollArea):
    new_project = Signal()
    open_project = Signal()
    open_recent = Signal(str)
    open_example = Signal()
    setup_toolchain = Signal()
    open_example_project = Signal(str)
    glossary = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget(objectName="startBody")
        self.setWidget(body)
        outer = QVBoxLayout(body)
        outer.setContentsMargins(48, 36, 48, 36)
        outer.setSpacing(22)

        # header
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(asset("logo_light.png"))).scaled(84, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        head.addWidget(logo)
        titles = QVBoxLayout()
        titles.addWidget(QLabel("Dobby", objectName="hero"))
        titles.addWidget(QLabel("Design, simulate and program FPGAs — free and open source.", objectName="tagline"))
        head.addLayout(titles, 1)
        outer.addLayout(head)

        grid = QGridLayout()
        grid.setSpacing(18)
        outer.addLayout(grid, 1)

        # actions
        act, al = card("Start")
        for text, sub, sig, primary in (
                ("New project", "Pick your board and get a working blinking-LED example", self.new_project, True),
                ("Open project…", "Continue an existing .dobby project", self.open_project, False),
                ("Open a file…", "Look at a waveform (.vcd), netlist or HDL file", self.open_example, False)):
            b = QPushButton(f"{text}\n{sub}", objectName="primaryAction" if primary else "action")
            b.setMinimumHeight(58)
            b.clicked.connect(sig)
            al.addWidget(b)
        al.addStretch()
        grid.addWidget(act, 0, 0)

        # recents
        rec, rl = card("Recent projects")
        self.recent = QListWidget(objectName="recentList")
        self.recent.setIconSize(QSize(18, 18))
        self.recent.setTextElideMode(Qt.ElideMiddle)
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent.itemActivated.connect(lambda it: self.open_recent.emit(it.data(Qt.UserRole)))
        self.recent.itemClicked.connect(lambda it: self.open_recent.emit(it.data(Qt.UserRole)))
        self.empty = QLabel("No recent projects yet — create one to get started.", objectName="muted")
        rl.addWidget(self.recent, 1)
        rl.addWidget(self.empty)
        rl.addStretch()  # keeps the title at the top when the list is empty
        grid.addWidget(rec, 0, 1)

        # how FPGA design works
        how, hl = card("New to FPGAs? Here is the whole journey")
        for num, name, text in STEPS:
            row = QHBoxLayout()
            n = QLabel(num, objectName="stepNum")
            n.setAlignment(Qt.AlignCenter)
            n.setFixedSize(28, 28)
            row.addWidget(n)
            lab = QLabel(f"<b>{name}</b> — {text}", wordWrap=True)
            row.addWidget(lab, 1)
            hl.addLayout(row)
        g = QPushButton("What do all these words mean? (glossary)", objectName="link")
        g.clicked.connect(self.glossary)
        hl.addWidget(g, alignment=Qt.AlignLeft)
        grid.addWidget(how, 1, 0)

        # toolchain status
        tc, tl = card("Your toolchain")
        self.tc_text = QLabel(wordWrap=True)
        self.tc_btn = QPushButton("Set up the toolchain (one click)", objectName="primaryAction")
        self.tc_btn.clicked.connect(self.setup_toolchain)
        tl.addWidget(self.tc_text)
        tl.addWidget(self.tc_btn)
        tl.addStretch()
        grid.addWidget(tc, 1, 1)
        # example projects
        ex, el = card("Example projects: real designs to explore")
        row = QHBoxLayout()
        row.setSpacing(12)
        from ..core.project import EXAMPLES
        for key, (name, desc, detail) in EXAMPLES.items():
            b = QPushButton(f"{name}\n{desc}", objectName="action")
            b.setMinimumHeight(74)
            b.setToolTip(f"{detail}.\nCopies {name} into your DobbyProjects folder and opens it.")
            b.clicked.connect(lambda _=False, k=key: self.open_example_project.emit(k))
            row.addWidget(b, 1)
        el.addLayout(row)
        grid.addWidget(ex, 2, 0, 1, 2)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)

    def refresh(self, recents, toolchain_ok):
        self.recent.clear()
        for r in recents:
            p = Path(r)
            it = QListWidgetItem(f"{p.stem}\n{p.parent}")
            it.setData(Qt.UserRole, r)
            it.setToolTip(r)
            if not p.exists():
                it.setText(f"{p.stem}  (missing)\n{p.parent}")
                it.setForeground(Qt.gray)
            self.recent.addItem(it)
        self.empty.setVisible(not recents)
        self.recent.setVisible(bool(recents))
        if toolchain_ok:
            self.tc_text.setText(f"<span style='color:{C['ok']}'>✔ Ready.</span> Simulation, synthesis, place &amp; "
                                 "route and programming tools were found.")
            self.tc_btn.setText("Check toolchain…")
            self.tc_btn.setObjectName("action")
        else:
            self.tc_text.setText("Dobby uses free open-source tools (Yosys, nextpnr, Icarus Verilog…). They are not "
                                 "installed yet — Dobby can download them for you (about 600 MB, once).")
            self.tc_btn.setText("Set up the toolchain (one click)")
            self.tc_btn.setObjectName("primaryAction")
        self.tc_btn.style().unpolish(self.tc_btn)
        self.tc_btn.style().polish(self.tc_btn)


GLOSSARY = [
    ("FPGA", "A chip full of configurable logic. You describe a circuit and the FPGA becomes that circuit."),
    ("HDL (Verilog / VHDL)", "A language for describing hardware. It looks like code, but it describes wires and "
                             "gates that all run at the same time."),
    ("Module / top", "A building block of your design. The <i>top</i> module is the one connected to the chip's pins."),
    ("Testbench", "A small HDL file that only exists for simulation: it creates a clock and inputs, and checks the "
                  "outputs of your design."),
    ("Simulation", "Running your design on the PC to see how signals change over time (shown as waveforms)."),
    ("Waveform", "A graph of every signal over time — the main way to debug digital logic."),
    ("Synthesis", "Turning HDL into a netlist of basic elements: LUTs, flip-flops, RAM and DSP blocks."),
    ("LUT", "Look-up table: a tiny memory that can implement any logic function of up to 6 inputs."),
    ("Flip-flop", "A 1-bit memory that updates on the clock edge. Counters and state machines are built from them."),
    ("Constraints", "A file that says which chip pin each signal uses and how fast the clock is (.pcf/.lpf/.xdc…)."),
    ("Place & route", "Choosing where on the chip each element goes and how they are wired together."),
    ("Timing / Fmax", "The fastest clock your design can run at. If it is below your target, timing fails."),
    ("Bitstream", "The final file loaded into the FPGA to configure it."),
    ("Programming", "Sending the bitstream to the board over USB/JTAG."),
]
