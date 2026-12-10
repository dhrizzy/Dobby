"""Schematic viewer for Yosys JSON netlists.

Layered left-to-right layout with orthogonal routing: every net gets its own vertical track in the
gap after its driver, wires to the next column drop straight in, and wires that skip columns or loop
back run in their own lane above/below the diagram, so no wire ever crosses a cell.
"""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QComboBox, QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene,
                               QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from .theme import C

PIN_H, MAX_CELLS, TRACK, LANE = 16, 4000, 9, 10
CELL_W, PORT_W, MIN_GAP = 150, 110, 56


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


def node_h(n):
    return max(1, len(n["ins"]), len(n["outs"])) * PIN_H + 22


def node_w(n):
    return CELL_W if n["kind"] == "cell" else PORT_W


def layers(nodes, edges):
    """Longest-path layering; cycles (through flops) are cut. Inputs left, outputs right."""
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
    return layer, preds


def layout(nodes, edges):
    """Returns (node -> (x, y), pin -> (x, y), [routed wire polylines], [junction points])."""
    layer, preds = layers(nodes, edges)
    cols = {}
    for n, l in layer.items():
        cols.setdefault(l, []).append(n)
    ys = {}
    for l in sorted(cols):  # barycentric ordering reduces crossings
        if l:
            cols[l].sort(key=lambda n: sum(ys.get(p, 0) for p in preds[n]) / max(1, len(preds[n])))
        y = 0.0
        for n in cols[l]:
            ys[n] = y
            y += node_h(nodes[n]) + 28
    nl = max(cols) + 1 if cols else 1
    # vertical tracks: one per net (driver pin) in the gap after its driver, one per sink pin in the gap
    # before its sink when the wire is long or loops back
    src_tracks = [{} for _ in range(nl)]
    dst_tracks = [{} for _ in range(nl)]
    lanes_up, lanes_down = {}, {}
    for s, sp, d, dp, _ in edges:
        ls, ld = layer[s], layer[d]
        src_tracks[ls].setdefault((s, sp), len(src_tracks[ls]) + len(dst_tracks[ls]))
        if ld != ls + 1:
            g = ld - 1
            dst_tracks[g].setdefault((d, dp), len(src_tracks[g]) + len(dst_tracks[g]))
            (lanes_down if ld <= ls else lanes_up).setdefault((s, sp), len(lanes_down if ld <= ls else lanes_up))
    xs, x = [], 0.0
    for l in range(nl):
        xs.append(x)
        w = max((node_w(nodes[n]) for n in cols.get(l, [])), default=PORT_W)
        x += w + max(MIN_GAP, 24 + TRACK * (len(src_tracks[l]) + len(dst_tracks[l])))
    pos = {n: (xs[layer[n]], ys[n]) for n in nodes}
    pins = {}
    for n, nd in nodes.items():
        x0, y0 = pos[n]
        for i, p in enumerate(nd["ins"]):
            pins[(n, p, "in")] = (x0, y0 + 22 + i * PIN_H)
        for i, p in enumerate(nd["outs"]):
            pins[(n, p, "out")] = (x0 + node_w(nd), y0 + 22 + i * PIN_H)
    top = min((y for _, y in pos.values()), default=0) - 30
    bottom = max((pos[n][1] + node_h(nodes[n]) for n in nodes), default=0) + 30

    def gap_x(l, k):
        w = max((node_w(nodes[n]) for n in cols.get(l, [])), default=PORT_W)
        return xs[l] + w + 14 + k * TRACK

    wires, fan = [], {}
    for s, sp, d, dp, width in edges:
        if (s, sp, "out") not in pins or (d, dp, "in") not in pins:
            continue
        (x1, y1), (x2, y2) = pins[(s, sp, "out")], pins[(d, dp, "in")]
        ls, ld = layer[s], layer[d]
        tx = gap_x(ls, src_tracks[ls][(s, sp)])
        if ld == ls + 1:
            pts = [(x1, y1), (tx, y1), (tx, y2), (x2, y2)]
        else:
            down = ld <= ls
            k = (lanes_down if down else lanes_up)[(s, sp)]
            lane = bottom + 14 + k * LANE if down else top - 14 - k * LANE
            dx = gap_x(ld - 1, dst_tracks[ld - 1][(d, dp)])
            pts = [(x1, y1), (tx, y1), (tx, lane), (dx, lane), (dx, y2), (x2, y2)]
        wires.append(((s, sp), (d, dp), width, pts))
        fan.setdefault((s, sp), []).append((tx, pts[2][1]))
    junctions = [(tx, y) for branches in fan.values() if len(branches) > 1 for tx, y in branches]
    return pos, pins, wires, junctions


class _Wire(QGraphicsPathItem):
    """A wire segment; hovering lights up every segment of the same net."""

    def __init__(self, path, pen, net, panel):
        super().__init__(path)
        self.base, self.net, self.panel = pen, net, panel
        self.setPen(pen)
        self.setAcceptHoverEvents(True)
        self.setZValue(-1)

    def hoverEnterEvent(self, e):
        self.panel.highlight({self.net})

    def hoverLeaveEvent(self, e):
        self.panel.highlight(set())


class SchematicView(QGraphicsView):
    """Ctrl+wheel / Ctrl +/- / Ctrl+0 zoom; plain wheel scrolls; drag to pan."""

    def __init__(self):
        super().__init__()
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setBackgroundBrush(QColor(C["bg"]))
        self.autofit = True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.autofit and self.scene():
            self.fit()

    def fit(self):
        r = self.scene().itemsBoundingRect().adjusted(-20, -20, 20, 20)
        self.fitInView(r, Qt.KeepAspectRatio)
        s = self.transform().m11()
        if s > 1.6:  # don't blow small designs up to giant boxes
            self.resetTransform()
            self.scale(1.6, 1.6)
        elif s < 0.45:  # big netlist: start readable at the inputs instead of an unreadable strip
            self.resetTransform()
            self.scale(0.8, 0.8)
            self.centerOn(r.left() + self.viewport().width() / 1.6, r.center().y())

    def zoom(self, f):
        self.autofit = False
        s = self.transform().m11() * f
        if 0.03 <= s <= 8:
            self.scale(f, f)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 if e.angleDelta().y() > 0 else 1 / 1.2)
        else:
            super().wheelEvent(e)


class SchematicPanel(QWidget):
    def __init__(self, path=None, parent=None):
        super().__init__(parent)
        self.data, self.path = {}, None
        self.modules = QComboBox()
        self.modules.currentTextChanged.connect(self.show_module)
        self.search = QLineEdit(placeholderText="Find cell / port…")
        self.search.returnPressed.connect(self.find)
        self.info = QLabel()
        self.view = SchematicView()
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Module"))
        bar.addWidget(self.modules, 1)
        bar.addWidget(self.search, 1)
        for text, tip, fn in (("−", "Zoom out (Ctrl + -  or  Ctrl + wheel)", lambda: self.view.zoom(1 / 1.25)),
                              ("+", "Zoom in (Ctrl + +  or  Ctrl + wheel)", lambda: self.view.zoom(1.25)),
                              ("Fit", "Fit the whole diagram (Ctrl + 0)", self.fit)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addWidget(self.info)
        for keys, fn in (((QKeySequence.ZoomIn, "Ctrl+="), lambda: self.view.zoom(1.25)),
                         ((QKeySequence.ZoomOut, "Ctrl+_"), lambda: self.view.zoom(1 / 1.25)),
                         (("Ctrl+0",), self.fit)):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn, context=Qt.WidgetWithChildrenShortcut)
        self.scene = QGraphicsScene()
        self.scene.selectionChanged.connect(self._selection)
        self.view.setScene(self.scene)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addLayout(bar)
        lay.addWidget(self.view, 1)
        self.items, self.wires, self.node_nets = {}, [], {}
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
        self.items, self.wires, self.node_nets = {}, [], {}
        mod = self.data.get("modules", {}).get(name)
        if not mod:
            return
        nodes, edges = build_graph(mod)
        if len(nodes) > MAX_CELLS:
            self.info.setText(f"{len(nodes)} nodes — too large to draw; view a submodule")
            return
        pos, pins, wires, junctions = layout(nodes, edges)
        font = QFont()
        font.setPointSize(8)
        for nid, n in nodes.items():
            x, y = pos[nid]
            h, w = node_h(n), node_w(n)
            color = {"cell": "#2f4257", "input": "#27523a", "output": "#5a2c2c", "inout": "#5d4a2e"}[n["kind"]]
            r = QGraphicsRectItem(QRectF(x, y, w, h))
            r.setPen(QPen(QColor(C["accent"] if n["kind"] == "cell" else "#9aa0a6"), 1.2))
            r.setBrush(QBrush(QColor(color)))
            r.setFlag(QGraphicsRectItem.ItemIsSelectable)
            r.setData(0, nid)
            r.setToolTip(f"{n.get('name', n['label'])}  ({n['label']})\nin: {', '.join(n['ins'])}\n"
                         f"out: {', '.join(n['outs'])}\nClick to highlight its connections")
            self.scene.addItem(r)
            self.items[nid] = r
            t = self.scene.addText(n["label"], font)
            t.setDefaultTextColor(QColor(C["text"]))
            t.setPos(x + 4, y + 1)
            if n["kind"] == "cell" and n.get("name") and not n["name"].startswith(("auto", "procdff", "procmux")):
                s = self.scene.addText(n["name"][:28], font)
                s.setDefaultTextColor(QColor(C["dim"]))
                s.setPos(x + 2, y + h + 1)
            if n["kind"] == "cell":
                for side, ports in (("in", n["ins"]), ("out", n["outs"])):
                    for p in ports:
                        px, py = pins[(nid, p, side)]
                        lt = self.scene.addText(p, font)
                        lt.setDefaultTextColor(QColor("#aeb4bb"))
                        lt.setPos(px + 3 if side == "in" else px - 9 - 6.5 * len(p), py - 10)
        for src, dst, width, pts in wires:
            path = QPainterPath()
            path.moveTo(*pts[0])
            for p in pts[1:]:
                path.lineTo(*p)
            pen = QPen(QColor(C["bus"] if width > 1 else C["wave"]), 2.4 if width > 1 else 1.3)
            item = _Wire(path, pen, src, self)
            item.setToolTip(f"{src[0].split(':', 1)[1]}.{src[1]} → {dst[0].split(':', 1)[1]}.{dst[1]}  "
                            f"[{width} bit{'s' if width > 1 else ''}]")
            self.scene.addItem(item)
            self.wires.append(item)
            self.node_nets.setdefault(src[0], set()).add(src)
            self.node_nets.setdefault(dst[0], set()).add(src)
        for x, y in junctions:
            dot = QGraphicsEllipseItem(x - 2.5, y - 2.5, 5, 5)
            dot.setBrush(QBrush(QColor(C["wave"])))
            dot.setPen(QPen(Qt.NoPen))
            self.scene.addItem(dot)
        self.info.setText(f"{sum(1 for n in nodes.values() if n['kind'] == 'cell')} cells, {len(edges)} nets")
        self.fit()

    def highlight(self, nets):
        for w in self.wires:
            if w.net in nets:
                w.setPen(QPen(QColor(C["cursor"]), w.base.widthF() + 1.6))
                w.setZValue(1)
            else:
                w.setPen(w.base)
                w.setZValue(-1)

    def _selection(self):
        sel = [i.data(0) for i in self.scene.selectedItems() if i.data(0)]
        self.highlight(set().union(*(self.node_nets.get(n, set()) for n in sel)) if sel else set())

    def fit(self):
        self.view.autofit = True
        self.view.fit()

    def find(self):
        q = self.search.text().lower()
        for nid, item in self.items.items():
            if q and q in nid.lower():
                self.scene.clearSelection()
                item.setSelected(True)
                self.view.centerOn(item)
                return
