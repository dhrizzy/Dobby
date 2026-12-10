"""HDL code editor: line numbers, syntax highlighting, find bar, save."""
import re
from pathlib import Path

from PySide6.QtCore import QRect, QRegularExpression, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QKeySequence, QPainter, QShortcut, QSyntaxHighlighter,
                           QTextCharFormat, QTextCursor, QTextDocument, QTextFormat)
from PySide6.QtWidgets import (QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTextEdit,
                               QVBoxLayout, QWidget)

from .theme import C

VERILOG_KW = """always always_comb always_ff always_latch and assign automatic begin bit buf byte case casex casez
cmos const default defparam disable do else end endcase endfunction endgenerate endinterface endmodule endpackage
endtask enum event for force forever fork function generate genvar if initial inout input int integer interface
join localparam logic longint module nand negedge nor not or output package parameter posedge pullup pulldown real
reg repeat return shortint signed struct supply0 supply1 task time tri typedef union unique unsigned void while wire
wor xnor xor import export modport priority""".split()
VHDL_KW = """abs access after alias all and architecture array assert attribute begin block body buffer bus case
component configuration constant downto else elsif end entity exit file for function generate generic group if
impure in inout is label library linkage literal loop map mod nand new next nor not null of on open or others out
package port postponed procedure process pure range record register reject rem report return rol ror select
severity signal shared sla sll sra srl subtype then to transport type unaffected units until use variable wait when
while with xnor xor std_logic std_logic_vector unsigned signed integer natural boolean rising_edge falling_edge""".split()
CONS_KW = """set_io set_property get_ports get_pins get_nets get_clocks create_clock create_generated_clock
set_input_delay set_output_delay set_false_path set_multicycle_path LOCATE COMP SITE IOBUF PORT IO_TYPE FREQUENCY
IO_LOC IO_PORT ldc_set_location ldc_set_port PACKAGE_PIN IOSTANDARD""".split()


def _fmt(color, bold=False, italic=False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Bold)
    f.setFontItalic(italic)
    return f


class Highlighter(QSyntaxHighlighter):
    def __init__(self, doc, lang):
        super().__init__(doc)
        self.lang = lang
        kws = {"verilog": VERILOG_KW, "vhdl": VHDL_KW}.get(lang, CONS_KW)
        flags = QRegularExpression.CaseInsensitiveOption if lang == "vhdl" else QRegularExpression.NoPatternOption
        self.rules = [(QRegularExpression(r"\b(" + "|".join(kws) + r")\b", flags), _fmt("#cc7832", True)),
                      (QRegularExpression(r"\b\d+'[sS]?[bBoOdDhH][0-9a-fA-FxXzZ_?]+|\b\d[\d_.]*\b"), _fmt("#6897bb")),
                      (QRegularExpression(r"[`$]\w+"), _fmt("#9876aa")),
                      (QRegularExpression(r'"[^"\n]*"'), _fmt("#6a8759"))]
        comment = r"--[^\n]*" if lang == "vhdl" else r"//[^\n]*" if lang == "verilog" else r"(#|//)[^\n]*"
        self.comment = (QRegularExpression(comment), _fmt("#7f8389", italic=True))
        self.block = _fmt("#7f8389", italic=True)

    def highlightBlock(self, text):
        for rx, f in [*self.rules, self.comment]:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), f)
        if self.lang != "verilog":
            return
        # /* ... */ spanning lines
        self.setCurrentBlockState(0)
        if self.previousBlockState() == 1:
            start, search = 0, 0
        else:
            start = text.find("/*")
            search = start + 2
        while start >= 0:
            end = text.find("*/", search)
            if end < 0:
                self.setCurrentBlockState(1)
                self.setFormat(start, len(text) - start, self.block)
                return
            self.setFormat(start, end + 2 - start, self.block)
            start = text.find("/*", end + 2)
            search = start + 2


def lang_for(path):
    ext = Path(path).suffix.lower()
    return "verilog" if ext in (".v", ".sv", ".vh", ".svh") else "vhdl" if ext in (".vhd", ".vhdl") else "cons"


class _Gutter(QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed

    def sizeHint(self):
        return QSize(self.ed.gutter_width(), 0)

    def paintEvent(self, e):
        self.ed.paint_gutter(e)


class CodeEditor(QPlainTextEdit):
    dirty_changed = Signal(bool)

    def __init__(self, path=None, parent=None):
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSize(10)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.path = Path(path) if path else None
        self.gutter = _Gutter(self)
        self.blockCountChanged.connect(lambda _: self.setViewportMargins(self.gutter_width(), 0, 0, 0))
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_line)
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        if self.path:
            self.setPlainText(self.path.read_text(encoding="utf-8", errors="replace"))
            self.highlighter = Highlighter(self.document(), lang_for(self.path))
        self.document().setModified(False)
        self.document().modificationChanged.connect(self.dirty_changed)
        self._highlight_line()

    # --- gutter ---
    def gutter_width(self):
        return 12 + self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount())))

    def _update_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, e):
        p = QPainter(self.gutter)
        p.fillRect(e.rect(), QColor(C["panel"]))
        block = self.firstVisibleBlock()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        cur = self.textCursor().blockNumber()
        while block.isValid() and top <= e.rect().bottom():
            bottom = top + round(self.blockBoundingRect(block).height())
            if block.isVisible() and bottom >= e.rect().top():
                p.setPen(QColor(C["text"] if block.blockNumber() == cur else C["dim"]))
                p.drawText(0, top, self.gutter.width() - 6, self.fontMetrics().height(), Qt.AlignRight,
                           str(block.blockNumber() + 1))
            block, top = block.next(), bottom

    def _highlight_line(self):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor("#2a2c30"))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])

    # --- editing helpers ---
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):  # keep indentation
            line = self.textCursor().block().text()
            indent = re.match(r"\s*", line).group(0)
            if re.search(r"\b(begin|module|case|function|task|generate|is|then|loop)\s*$", line.rstrip()):
                indent += "    "
            super().keyPressEvent(e)
            self.insertPlainText(indent)
            return
        if e.key() == Qt.Key_Tab and not self.textCursor().hasSelection():
            self.insertPlainText("    ")
            return
        super().keyPressEvent(e)

    def goto_line(self, line):
        block = self.document().findBlockByNumber(max(0, line - 1))
        c = QTextCursor(block)
        self.setTextCursor(c)
        self.centerCursor()
        self.setFocus()

    def save(self):
        if not self.path:
            return False
        self.path.write_text(self.toPlainText(), encoding="utf-8")
        self.document().setModified(False)
        return True

    @property
    def dirty(self):
        return self.document().isModified()


class EditorPane(QWidget):
    """Editor + find bar (Ctrl+F)."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.editor = CodeEditor(path, self)
        self.find = QLineEdit(placeholderText="Find (Enter = next, Shift+Enter = previous)")
        self.replace = QLineEdit(placeholderText="Replace with")
        rep = QPushButton("Replace all")
        rep.clicked.connect(self.replace_all)
        bar = QWidget()
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(4, 2, 4, 2)
        hl.addWidget(self.find, 2)
        hl.addWidget(self.replace, 1)
        hl.addWidget(rep)
        bar.hide()
        self.bar = bar
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.editor)
        lay.addWidget(bar)
        self.find.returnPressed.connect(lambda: self.find_next(False))
        QShortcut(QKeySequence.Find, self, activated=self.show_find)
        QShortcut(QKeySequence("Shift+Return"), self.find, activated=lambda: self.find_next(True))
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=bar.hide)

    def show_find(self):
        self.bar.show()
        sel = self.editor.textCursor().selectedText()
        if sel:
            self.find.setText(sel)
        self.find.setFocus()
        self.find.selectAll()

    def find_next(self, back):
        flags = QTextDocument.FindBackward if back else QTextDocument.FindFlag(0)
        if not self.editor.find(self.find.text(), flags):
            c = self.editor.textCursor()
            c.movePosition(QTextCursor.End if back else QTextCursor.Start)
            self.editor.setTextCursor(c)
            self.editor.find(self.find.text(), flags)

    def replace_all(self):
        needle = self.find.text()
        if not needle:
            return
        text = self.editor.toPlainText()
        n = text.count(needle)
        if n:
            c = self.editor.textCursor()
            c.select(QTextCursor.Document)
            c.insertText(text.replace(needle, self.replace.text()))  # single undo step
        QMessageBox.information(self, "Replace", f"Replaced {n} occurrence(s).")
