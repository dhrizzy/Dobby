"""Waveform viewer for VCD files.

Rendering cost is bounded by pixels, not by value changes: when many changes fall
inside one pixel we bisect forward to the next pixel and draw a dense block.
"""
import math
import re
from bisect import bisect_left, bisect_right
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QScrollBar,
                               QSplitter, QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import vcd as vcdmod
from .theme import C

NAME_W, ROW_H, RULER_H = 230, 24, 26
_UNITS = {"s": 1, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12, "fs": 1e-15}


def timescale_seconds(ts):
    m = re.match(r"(\d+)\s*([munpf]?s)", ts.strip())
    return int(m.group(1)) * _UNITS[m.group(2)] if m else 1e-9


def fmt_time(seconds):
    if seconds == 0:
        return "0"
    for u in ("s", "ms", "us", "ns", "ps", "fs"):
        if abs(seconds) >= _UNITS[u] or u == "fs":
            v = seconds / _UNITS[u]
            return f"{v:.4g} {u}"


class WaveView(QWidget):
    cursor_moved = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(120)
        f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        f.setPointSize(9)
        self.setFont(f)
        self.vcd = None
        self.traces = []      # [{"var": Var, "radix": "hex"}]
        self.t0, self.scale = 0.0, 1.0   # left edge time, time units per pixel
        self.cursor = None
        self.row0 = 0
        self.sel = -1
        self.ts = 1e-9
        self._drag = None
        self._autofit = True  # keep "zoom fit" across resizes until the user zooms/pans

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._autofit and self.vcd:
            self.fit()

    # --- coordinates ---
    def wave_w(self):
        return max(10, self.width() - NAME_W)

    def x_of(self, t):
        return NAME_W + (t - self.t0) / self.scale

    def t_of(self, x):
        return self.t0 + (x - NAME_W) * self.scale

    def visible_rows(self):
        return max(1, (self.height() - RULER_H) // ROW_H)

    def set_vcd(self, v):
        keep = [t["var"].full for t in self.traces]
        self.vcd = v
        self.ts = timescale_seconds(v.timescale)
        by = {x.full: x for x in v.vars}
        self.traces = [{"var": by[k], "radix": "hex"} for k in keep if k in by]
        self.fit()

    def fit(self):
        end = max(1, self.vcd.end if self.vcd else 1)
        self.t0, self.scale = 0.0, end / self.wave_w()
        self._autofit = True
        self.update()

    def zoom(self, factor, at_x=None):
        at_x = NAME_W + self.wave_w() / 2 if at_x is None else at_x
        t = self.t_of(at_x)
        self.scale = max(1e-6, self.scale * factor)
        self.t0 = t - (at_x - NAME_W) * self.scale
        self.clamp()

    def clamp(self):
        self._autofit = False
        end = self.vcd.end if self.vcd else 1
        self.t0 = max(0.0, min(self.t0, max(0.0, end - self.wave_w() * self.scale * 0.5)))
        self.update()

    def remove_selected(self):
        if 0 <= self.sel < len(self.traces):
            del self.traces[self.sel]
            self.sel = min(self.sel, len(self.traces) - 1)
            self.update()

    def add(self, var):
        if all(t["var"] is not var for t in self.traces):
            self.traces.append({"var": var, "radix": "hex"})
            self.update()

    def value_at(self, var, t):
        times, vals = self.vcd.changes(var)
        i = bisect_right(times, t) - 1
        return vals[i] if i >= 0 else "x"

    def edge(self, direction):
        """Move the cursor to the previous/next transition of the selected trace."""
        if not (0 <= self.sel < len(self.traces)) or self.cursor is None:
            return
        times, _ = self.vcd.changes(self.traces[self.sel]["var"])
        if direction > 0:
            i = bisect_right(times, self.cursor)
            if i < len(times):
                self.cursor = times[i]
        else:
            i = bisect_left(times, self.cursor) - 1
            if i >= 0:
                self.cursor = times[i]
        if not (self.t0 <= self.cursor <= self.t_of(self.width())):
            self.t0 = self.cursor - self.wave_w() * self.scale / 2
            self.clamp()
        self.cursor_moved.emit(self.cursor)
        self.update()

    # --- painting ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["bg"]))
        p.fillRect(0, 0, NAME_W, self.height(), QColor(C["panel"]))
        if not self.vcd:
            p.setPen(QColor(C["dim"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Run a simulation or open a .vcd file")
            return
        self._ruler(p)
        fm = p.fontMetrics()
        for row in range(self.row0, min(len(self.traces), self.row0 + self.visible_rows())):
            tr = self.traces[row]
            y = RULER_H + (row - self.row0) * ROW_H
            if row == self.sel:
                p.fillRect(0, y, self.width(), ROW_H, QColor(C["sel"]))
            var = tr["var"]
            label = var.full.split(".", 1)[1] if "." in var.full else var.full  # drop tb scope
            if self.cursor is not None:
                label += " = " + vcdmod.fmt(self.value_at(var, self.cursor), var.width, tr["radix"])
            p.setPen(QColor(C["text"]))
            p.drawText(6, y, NAME_W - 10, ROW_H, Qt.AlignVCenter, fm.elidedText(label, Qt.ElideMiddle, NAME_W - 12))
            p.setClipRect(NAME_W, y, self.wave_w(), ROW_H)
            self._trace(p, tr, y + 4, y + ROW_H - 4, fm)
            p.setClipping(False)
            p.setPen(QColor(C["grid"]))
            p.drawLine(0, y + ROW_H, self.width(), y + ROW_H)
        p.setPen(QColor(C["grid"]))
        p.drawLine(NAME_W, 0, NAME_W, self.height())
        if self.cursor is not None and self.cursor >= self.t0:
            x = self.x_of(self.cursor)
            p.setPen(QPen(QColor(C["cursor"]), 1))
            p.drawLine(QPointF(x, RULER_H), QPointF(x, self.height()))
            txt = fmt_time(self.cursor * self.ts)
            w = fm.horizontalAdvance(txt) + 8
            p.fillRect(int(x), 2, w, RULER_H - 6, QColor(C["cursor"]))
            p.setPen(QColor("#000"))
            p.drawText(int(x) + 4, 2, w, RULER_H - 6, Qt.AlignVCenter, txt)

    def _ruler(self, p):
        span = self.wave_w() * self.scale
        raw = span / max(1, self.wave_w() / 110)
        mag = 10 ** math.floor(math.log10(max(raw, 1e-12)))
        step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
        t = math.ceil(self.t0 / step) * step
        p.setPen(QColor(C["dim"]))
        while t <= self.t0 + span:
            x = self.x_of(t)
            p.drawLine(QPointF(x, RULER_H - 6), QPointF(x, RULER_H))
            p.drawText(QPointF(x + 3, RULER_H - 9), fmt_time(t * self.ts))
            p.setPen(QColor(C["grid"]))
            p.drawLine(QPointF(x, RULER_H), QPointF(x, self.height()))
            p.setPen(QColor(C["dim"]))
            t += step

    def _trace(self, p, tr, hi, lo, fm):
        var = tr["var"]
        times, vals = self.vcd.changes(var)
        if not times:
            return
        ta, tb = self.t0, self.t_of(self.width())
        end = max(self.vcd.end, times[-1])
        n, j = len(times), max(0, bisect_right(times, ta) - 1)
        mid = (hi + lo) / 2
        scalar = var.width == 1 and var.kind != "real"
        wave, bus, xcol = QColor(C["wave"]), QColor(C["bus"]), QColor(C["x"])
        while j < n and times[j] <= tb:
            t1 = times[j]
            t2 = times[j + 1] if j + 1 < n else end
            x1, x2 = self.x_of(max(t1, ta)), self.x_of(min(t2, tb))
            if x2 - x1 < 2 and j + 1 < n:  # sub-pixel activity: draw a block, skip to the next pixel
                k = bisect_left(times, self.t_of(x1 + 2), j + 1)
                p.fillRect(int(x1), int(hi), 2, int(lo - hi), wave if scalar else bus)
                j = max(k - 1, j + 1)
                continue
            v = vals[j]
            if scalar:
                col = wave if v in "01" else xcol
                p.setPen(QPen(col, 1.5))
                y = hi if v == "1" else lo if v == "0" else mid
                p.drawLine(QPointF(x1, y), QPointF(x2, y))
                if t1 >= ta and j > 0:
                    p.drawLine(QPointF(x1, hi), QPointF(x1, lo))
            else:
                bad = "x" in v or "z" in v
                p.setPen(QPen(xcol if bad else bus, 1.2))
                s = 3 if t1 >= ta else 0
                e = 3 if t2 <= tb else 0
                p.drawPolyline(QPolygonF([QPointF(x2, hi), QPointF(x2 - e, hi), QPointF(x1 + s, hi),
                                          QPointF(x1, mid), QPointF(x1 + s, lo), QPointF(x2 - e, lo),
                                          QPointF(x2, mid if e else lo)]))
                txt = vcdmod.fmt(v, var.width, tr["radix"])
                if fm.horizontalAdvance(txt) < x2 - x1 - 8:
                    p.setPen(QColor(C["text"]))
                    p.drawText(QPointF(max(x1, NAME_W) + 5, mid + fm.ascent() / 2 - 1), txt)
            j += 1

    # --- interaction ---
    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(0.8 if d > 0 else 1.25, e.position().x())
        elif e.modifiers() & Qt.ShiftModifier or e.angleDelta().x():
            self.t0 -= d / 120 * self.wave_w() * self.scale * 0.15
            self.clamp()
        else:
            self.row0 = max(0, min(len(self.traces) - 1, self.row0 - int(d / 120) * 2))
            self.update()

    def mousePressEvent(self, e):
        self.setFocus()
        y = e.position().y()
        if y > RULER_H:
            r = self.row0 + int((y - RULER_H) // ROW_H)
            self.sel = r if r < len(self.traces) else -1
        if e.button() == Qt.LeftButton and e.position().x() > NAME_W and self.vcd:
            self.cursor = max(0.0, self.t_of(e.position().x()))
            self.cursor_moved.emit(self.cursor)
        elif e.button() in (Qt.MiddleButton, Qt.RightButton):
            self._drag = (e.position().x(), self.t0)
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag:
            x0, t0 = self._drag
            self.t0 = t0 - (e.position().x() - x0) * self.scale
            self.clamp()
        elif e.buttons() & Qt.LeftButton and e.position().x() > NAME_W and self.vcd:
            self.cursor = max(0.0, self.t_of(e.position().x()))
            self.cursor_moved.emit(self.cursor)
            self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(0.5)
        elif k == Qt.Key_Minus:
            self.zoom(2.0)
        elif k == Qt.Key_F:
            self.fit()
        elif k == Qt.Key_Right:
            self.edge(1)
        elif k == Qt.Key_Left:
            self.edge(-1)
        elif k == Qt.Key_Up and self.sel > 0:
            self.sel -= 1
            self.update()
        elif k == Qt.Key_Down and self.sel < len(self.traces) - 1:
            self.sel += 1
            self.update()
        elif k == Qt.Key_Delete:
            self.remove_selected()
        else:
            super().keyPressEvent(e)


class WaveformPanel(QWidget):
    def __init__(self, path=None, parent=None):
        super().__init__(parent)
        self.path = None
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Signal", "Width"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.itemDoubleClicked.connect(self._add_item)
        self.filter = QLineEdit(placeholderText="Filter signals…")
        self.filter.textChanged.connect(self._populate)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.filter)
        ll.addWidget(self.tree)

        self.view = WaveView()
        self.hbar = QScrollBar(Qt.Horizontal)
        self.hbar.setRange(0, 1000)
        self.hbar.valueChanged.connect(self._hscroll)
        tb = QToolBar()
        tb.addAction("Add selected", self.add_selected)
        tb.addAction("Add all", self.add_all)
        tb.addAction("Remove", self.view.remove_selected)
        tb.addAction("Clear", self.clear)
        tb.addSeparator()
        tb.addAction("Zoom in", lambda: self.view.zoom(0.5))
        tb.addAction("Zoom out", lambda: self.view.zoom(2.0))
        tb.addAction("Zoom fit", self.view.fit)
        tb.addAction("◀ edge", lambda: self.view.edge(-1))
        tb.addAction("edge ▶", lambda: self.view.edge(1))
        tb.addSeparator()
        self.radix = QComboBox()
        self.radix.addItems(["hex", "dec", "sdec", "bin"])
        self.radix.currentTextChanged.connect(self._set_radix)
        tb.addWidget(QLabel(" Radix "))
        tb.addWidget(self.radix)
        tb.addAction("Reload", self.reload)
        self.info = QLabel()
        tb.addWidget(self.info)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(tb)
        rl.addWidget(self.view, 1)
        rl.addWidget(self.hbar)

        sp = QSplitter()
        sp.addWidget(left)
        sp.addWidget(right)
        sp.setSizes([240, 900])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(sp)
        if path:
            self.load(path)

    def load(self, path):
        self.path = Path(path)
        v = vcdmod.parse(self.path)
        self.view.set_vcd(v)
        if not self.view.traces:  # first open: show top-level signals of the first scope
            first = next(iter(v.scopes().values()), [])
            for var in first[:32]:
                self.view.add(var)
        self._populate()
        self.info.setText(f"  {len(v.vars)} signals · {fmt_time(v.end * self.view.ts)} · {self.path.name}")

    def reload(self):
        if self.path and self.path.exists():
            self.load(self.path)

    def _populate(self):
        self.tree.clear()
        v = self.view.vcd
        if not v:
            return
        flt = self.filter.text().lower()
        for scope, vars_ in v.scopes().items():
            match = [x for x in vars_ if flt in x.full.lower()]
            if not match:
                continue
            it = QTreeWidgetItem([scope or "(root)", ""])
            for x in match:
                c = QTreeWidgetItem([x.name, str(x.width)])
                c.setData(0, Qt.UserRole, x)
                it.addChild(c)
            self.tree.addTopLevelItem(it)
            it.setExpanded(bool(flt) or self.tree.topLevelItemCount() == 1)

    def _add_item(self, item, _col=0):
        var = item.data(0, Qt.UserRole)
        if var:
            self.view.add(var)
        else:
            for i in range(item.childCount()):
                self.view.add(item.child(i).data(0, Qt.UserRole))

    def add_selected(self):
        for it in self.tree.selectedItems():
            self._add_item(it)

    def add_all(self):
        for v in (self.view.vcd.vars if self.view.vcd else []):
            self.view.add(v)

    def clear(self):
        self.view.traces.clear()
        self.view.sel = -1
        self.view.update()

    def _set_radix(self, r):
        v = self.view
        if 0 <= v.sel < len(v.traces):
            v.traces[v.sel]["radix"] = r
        else:
            for t in v.traces:
                t["radix"] = r
        v.update()

    def _hscroll(self, val):
        v = self.view
        if v.vcd:
            v.t0 = val / 1000 * max(0.0, v.vcd.end - v.wave_w() * v.scale)
            v.update()

