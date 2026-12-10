"""Schematic viewer for Yosys JSON netlists (layered left-to-right layout)."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QComboBox, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from .theme import C

COL_W, PIN_H, MAX_CELLS = 240, 16, 4000


def build_graph(mod):
    """Nodes: {id: {kind, label, ins:[port], outs:[port]}}; edges: [(src, sport, dst, dport, width)]."""
    nodes, drivers = {}, {}
    for name, port in mod.get("ports", {}).items():
        d = port["direction"]
        nid = f"port:{name}"
        nodes[nid] = dict(kind=d, label=name, ins=[] if d == "input" else [name],
                          outs=[name] if d == "input" else [], width=len(port["bits"]))
        if d == "input":
            for b in port["bits"]:
                drivers[b] = (nid, name)
    for cname, cell in mod.get("cells", {}).items():
        dirs = cell.get("port_directions", {})
        conns = cell.get("connections", {})
        ins = [p for p in conns if dirs.get(p, "input") == "input"]
        outs = [p for p in conns if dirs.get(p) == "output"]
        nid = f"cell:{cname}"
        nodes[nid] = dict(kind="cell", label=cell["type"].lstrip("$\\"), name=cname.lstrip("$\\"), ins=ins, outs=outs)
        for p in outs:
            for b in conns[p]:
                drivers[b] = (nid, p)
    edges = {}

    def connect(dst, dport, bits):
        for b in bits:
            if isinstance(b, str):  # constant '0'/'1'/'x'
                continue
            if b in drivers:
                s, sp = drivers[b]
                key = (s, sp, dst, dport)
                edges[key] = edges.get(key, 0) + 1

    for name, port in mod.get("ports", {}).items():
        if port["direction"] != "input":
            connect(f"port:{name}", name, port["bits"])
    for cname, cell in mod.get("cells", {}).items():
        dirs = cell.get("port_directions", {})
        for p, bits in cell.get("connections", {}).items():
            if dirs.get(p, "input") == "input":
                connect(f"cell:{cname}", p, bits)
    return nodes, [(s, sp, d, dp, w) for (s, sp, d, dp), w in edges.items()]


def layout(nodes, edges):
    """Longest-path layering (cycles through flops are cut), then barycentric ordering."""
    preds = {n: [] for n in nodes}
    for s, _, d, _, _ in edges:
        if s != d:
            preds[d].append(s)
    layer, busy = {}, set()

    def depth(n):
        if n in layer:
            return layer[n]
        if n in busy or nodes[n]["kind"] == "input":
            return 0
        busy.add(n)
        layer[n] = 1 + max((depth(p) for p in preds[n]), default=-1) if preds[n] else 1
        busy.discard(n)
        return layer[n]

    sys.setrecursionlimit(max(10000, len(nodes) * 4))
    for n in nodes:
        depth(n)
    for n in nodes:
        if nodes[n]["kind"] == "input":
            layer[n] = 0
    last = max(layer.values(), default=0) + 1
    for n in nodes:
        if nodes[n]["kind"] == "output":
            layer[n] = last
    cols = {}
    for n, l in layer.items():
        cols.setdefault(l, []).append(n)
    pos = {}
    for l in sorted(cols):
        col = cols[l]
        if l:
            def bary(n):
                ys = [pos[p][1] for p in preds[n] if p in pos]
                return sum(ys) / len(ys) if ys else 0
            col.sort(key=bary)
        y = 0.0
        for n in col:
            h = node_h(nodes[n])
            pos[n] = (l * COL_W, y)
            y += h + 24
    return pos


def node_h(n):
    return max(1, len(n["ins"]), len(n["outs"])) * PIN_H + 22


class SchematicView(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(C["bg"]))

    autofit = True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.autofit and self.scene():
            self.fit()

    def fit(self):
        self.fitInView(self.scene().itemsBoundingRect().adjusted(-20, -20, 20, 20), Qt.KeepAspectRatio)
        if self.transform().m11() > 1.6:  # don't blow small designs up to giant boxes
            self.resetTransform()
            self.scale(1.6, 1.6)

    def wheelEvent(self, e):
        self.autofit = False
        f = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)


class SchematicPanel(QWidget):
    def __init__(self, path=None, parent=None):
        super().__init__(parent)
        self.data, self.path = {}, None
        self.modules = QComboBox()
        self.modules.currentTextChanged.connect(self.show_module)
        self.search = QLineEdit(placeholderText="Find cell / port…")
        self.search.returnPressed.connect(self.find)
        fit = QPushButton("Fit")
        fit.clicked.connect(self.fit)
        self.info = QLabel()
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Module"))
        bar.addWidget(self.modules, 1)
        bar.addWidget(self.search, 1)
        bar.addWidget(fit)
        bar.addWidget(self.info)
        self.scene = QGraphicsScene()
        self.view = SchematicView()
        self.view.setScene(self.scene)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addLayout(bar)
        lay.addWidget(self.view, 1)
        self.items = {}
        if path:
            self.load(path)

    def load(self, path, top=None):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text())
        mods = self.data.get("modules", {})
        tops = [m for m, d in mods.items() if d.get("attributes", {}).get("top")]
        self.modules.blockSignals(True)
        self.modules.clear()
        self.modules.addItems(sorted(mods))
        self.modules.blockSignals(False)
        self.modules.setCurrentText(top or (tops[0] if tops else next(iter(mods), "")))
        self.show_module(self.modules.currentText())

    def show_module(self, name):
        self.scene.clear()
        self.items = {}
        mod = self.data.get("modules", {}).get(name)
        if not mod:
            return
        nodes, edges = build_graph(mod)
        if len(nodes) > MAX_CELLS:
            self.info.setText(f"{len(nodes)} nodes — too large to draw; view a submodule")
            return
        pos = layout(nodes, edges)
        font = QFont()
        font.setPointSize(8)
        pin = {}
        for nid, n in nodes.items():
            x, y = pos[nid]
            h = node_h(n)
            w = 150 if n["kind"] == "cell" else 110
            color = {"cell": "#34495e", "input": "#2e5d3a", "output": "#5d2e2e", "inout": "#5d4a2e"}[n["kind"]]
            r = self.scene.addRect(QRectF(x, y, w, h), QPen(QColor(C["accent"] if n["kind"] == "cell" else "#888")),
                                   QBrush(QColor(color)))
            r.setToolTip(f"{n.get('name', n['label'])}  ({n['label']})\nin: {', '.join(n['ins'])}\n"
                         f"out: {', '.join(n['outs'])}")
            self.items[nid] = r
            t = self.scene.addText(n["label"], font)
            t.setDefaultTextColor(QColor(C["text"]))
            t.setPos(x + 4, y + 1)
            if n["kind"] == "cell" and n.get("name") and not n["name"].startswith(("auto", "procdff", "procmux")):
                s = self.scene.addText(n["name"][:24], font)
                s.setDefaultTextColor(QColor(C["dim"]))
                s.setPos(x + 4, y + h)
            for i, p in enumerate(n["ins"]):
                py = y + 22 + i * PIN_H
                pin[(nid, p, "in")] = (x, py)
                if n["kind"] == "cell":
                    lt = self.scene.addText(p, font)
                    lt.setDefaultTextColor(QColor(C["dim"]))
                    lt.setPos(x + 2, py - 10)
            for i, p in enumerate(n["outs"]):
                py = y + 22 + i * PIN_H
                pin[(nid, p, "out")] = (x + w, py)
                if n["kind"] == "cell":
                    lt = self.scene.addText(p, font)
                    lt.setDefaultTextColor(QColor(C["dim"]))
                    lt.setPos(x + w - 8 - 7 * len(p), py - 10)
        for k, (s, sp, d, dp, width) in enumerate(edges):
            if (s, sp, "out") not in pin or (d, dp, "in") not in pin:
                continue
            x1, y1 = pin[(s, sp, "out")]
            x2, y2 = pin[(d, dp, "in")]
            path = QPainterPath()
            path.moveTo(x1, y1)
            if x2 > x1:
                xm = x1 + 12 + (k % 7) * 6
                path.lineTo(xm, y1)
                path.lineTo(xm, y2)
            else:  # feedback wire: route below
                path.lineTo(x1 + 14, y1)
                path.lineTo(x1 + 14, y1 + 30)
                path.lineTo(x2 - 14, y1 + 30)
                path.lineTo(x2 - 14, y2)
            path.lineTo(x2, y2)
            pen = QPen(QColor(C["bus"] if width > 1 else C["wave"]), 2.2 if width > 1 else 1.1)
            item = self.scene.addPath(path, pen)
            item.setToolTip(f"{sp} → {dp}  [{width} bit{'s' if width > 1 else ''}]")
            item.setZValue(-1)
        self.info.setText(f"{sum(1 for n in nodes.values() if n['kind'] == 'cell')} cells, {len(edges)} nets")
        self.fit()

    def fit(self):
        self.view.autofit = True
        self.view.fit()

    def find(self):
        q = self.search.text().lower()
        for nid, item in self.items.items():
            if q and q in nid.lower():
                self.scene.clearSelection()
                self.view.centerOn(item)
                item.setPen(QPen(QColor(C["cursor"]), 3))
                return
