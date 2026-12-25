"""The Print Check panel: run the chain on a copy of the open project, list what it found, and mark each place on the model."""
import html
import os
import tempfile

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import noteform as nf, where
from .marks import Findings

RED, ORANGE = (0.85, 0.1, 0.1), (0.95, 0.6, 0.1)


def notes(doc):
    """how the chain finds each part's note: beside the project itself, not beside the copy it works on"""
    ch = where.chain(); only = len(ch.parts(doc)) == 1

    def note(label, _only):
        p = nf.note_path(doc.FileName, label, only)
        return ch.pn.load(p) if os.path.isfile(p) else None
    return note


def all_notes(doc):
    """every part's note, for a panel's first words. A file that can't be read is said where the note is used, so not here"""
    try: ps = where.chain().parts(doc); note = notes(doc); return [note(o.Label, len(ps) == 1) for o, _ in ps]
    except Exception: return []


def check(doc, profile):
    """[receipt], from a copy: the open project isn't touched, and unsaved changes are checked too"""
    ch = where.chain()
    with tempfile.TemporaryDirectory(prefix="print-preflight-") as d:
        copy = os.path.join(d, os.path.basename(doc.FileName)); doc.saveCopy(copy)
        try: return ch.run(copy, notes(doc), ch.rc.load(profile), os.path.join(d, "out"))
        finally: App.setActiveDocument(doc.Name)


def label(bold=False):
    l = W.QLabel(); l.setWordWrap(True); l.setMinimumWidth(60); l.setTextFormat(QtCore.Qt.PlainText)
    if bold: f = l.font(); f.setBold(True); l.setFont(f)
    return l


def _light(c): return sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), c.getRgbF()[:3]))


class Said(W.QLabel):
    """a result, with the lines that need a fix in bold red. Print Check and Export for Printing use the same"""
    REDS = [QtGui.QColor(c) for c in ("#c62828", "#a31212", "#ff6b6b", "#ff9d96", "#ffc2bc", "#ffcfca")]

    def __init__(self, bold=False):
        super().__init__(); self.setWordWrap(True); self.setMinimumWidth(60); self.what, self.warn = "", (); self.say("")
        if bold: f = self.font(); f.setBold(True); self.setFont(f)

    def say(self, text, *warn):
        """warn: the lines of text to draw in red"""
        self.what, self.warn = text, warn
        if not warn: self.setTextFormat(QtCore.Qt.PlainText); self.setText(text); return
        line = lambda t: f'<span style="color: {self.red()}; font-weight: bold">{html.escape(t, False)}</span>' if t in warn else html.escape(t, False)
        self.setTextFormat(QtCore.Qt.RichText); self.setText("<br>".join(map(line, text.split("\n"))))

    def red(self):
        """the first red that can be read here: a theme's background is known only from the picture"""
        w = self.window(); back = _light(w.grab(QtCore.QRect(self.mapTo(w, QtCore.QPoint(0, 0)), QtCore.QSize(1, 1))).toImage().pixelColor(0, 0))
        far = lambda c: (max(_light(c), back) + 0.05) / (min(_light(c), back) + 0.05); return next((c for c in self.REDS if far(c) >= 5), max(self.REDS, key=far)).name()

    def showEvent(self, e):
        super().showEvent(e)
        if self.warn: QtCore.QTimer.singleShot(0, self, lambda: self.say(self.what, *self.warn))      # said before it was in the window


def open_note(doc, part, back):
    """swap this form for the About Your Part panel, and come back when that closes. Later, not now: the button that asks is in the form that goes"""
    def go():
        from .notepanel import NotePanel
        Gui.Control.closeDialog(); Gui.Control.showDialog(NotePanel(doc, part, lambda: QtCore.QTimer.singleShot(0, lambda: Gui.Control.showDialog(back(doc)))))
    QtCore.QTimer.singleShot(0, go)


class _Room(W.QStyledItemDelegate):
    """keeps enough height for a line's whole text. A theme can put space round it and draw it in a heavier font than Qt measures it in;
    then the text wraps once more than Qt kept room for, and ends in "..." """

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index); f = QtGui.QFont(option.font); f.setBold(True); n = 0
        for part in str(index.data()).split("\n"):
            t = QtGui.QTextLayout(part, f); t.beginLayout()
            while (l := t.createLine()).isValid(): l.setLineWidth(max(option.rect.width() - 40, 40)); n += 1      # 40: the coloured square, and a theme's space
            t.endLayout()
        return QtCore.QSize(s.width(), max(s.height(), n * QtGui.QFontMetrics(f).lineSpacing() + 12))


class CheckPanel:
    WHAT = "Print Check finds places on your part that may not print well. It uses the settings you chose in the About Your Part panel. This will not alter your part."

    shown = None

    def __init__(self, doc):
        CheckPanel.shown = self
        self.doc, self.marks, self.found = doc, Findings(doc), []
        self.form = W.QWidget(); self.form.setWindowTitle("Print Check"); self.form.setWindowIcon(QtGui.QIcon(where.icon("check"))); v = W.QVBoxLayout(self.form)
        what = label(); what.setText(self.WHAT); v.addWidget(what); self.head = Said(True); v.addWidget(self.head)
        # one plain column that wraps: no table, because its headings can't be read in every theme and its cells cut the text off
        self.list = W.QListWidget(); self.list.setWordWrap(True); self.list.setTextElideMode(QtCore.Qt.ElideNone); self.list.setResizeMode(W.QListView.Adjust); self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.list.setSpacing(2); self.room = _Room(self.list); self.list.setItemDelegate(self.room)
        self.list.setStyleSheet("QListWidget::item:selected { background: #1f5fa8; color: white; }")      # a theme's own can be white on pale blue
        self.list.setMinimumHeight(220); self.list.currentRowChanged.connect(self.pick); v.addWidget(self.list)
        self.key = label(); self.key.setText("Click a finding to see it on the model. Red findings need a fix. Orange findings are for you to judge."); v.addWidget(self.key)
        self.hold = W.QGroupBox("Areas That Need Support"); q = W.QVBoxLayout(self.hold); l = label(); l.setText(nf.SUPPORT_WHY); q.addWidget(l); l = label(); l.setText("How will you support these areas?"); q.addWidget(l); self.asks = W.QVBoxLayout(); q.addLayout(self.asks); v.addWidget(self.hold)
        self.note = W.QGroupBox("About Your Part Isn't Finished"); q = W.QVBoxLayout(self.note); self.gaps = label(); q.addWidget(self.gaps); v.addWidget(self.note)
        self.fill = W.QPushButton("Open the About Your Part Panel"); self.fill.clicked.connect(lambda *_: self.to_note()); q.addWidget(self.fill)
        row = W.QHBoxLayout(); v.addLayout(row); b = W.QPushButton("Check Again"); b.clicked.connect(lambda *_: self.run()); row.addWidget(b)
        b = W.QPushButton("Printer Settings"); b.clicked.connect(lambda *_: self.choose()); row.addWidget(b)
        self.printer = label(); v.addWidget(self.printer); v.addStretch(); self.run()

    def run(self):
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor); p = where.profile(); self.printer.setText(f"Printer settings: {os.path.basename(p)}"); self.printer.setToolTip(p)
        self.marks.clear(); self.list.clear(); self.found = []; self.receipts = []; self.show()
        try: self.receipts = check(self.doc, p)
        except Exception as e: bad = f"Print Check stopped with an error, so your part isn't checked: {type(e).__name__}: {e}"; self.head.say(bad, *bad.split("\n")); App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n"); return
        finally: W.QApplication.restoreOverrideCursor()
        self.show(); self.draw(-1)

    def show(self):
        many = len(self.receipts) > 1; vs = [(r, nf.verdict(r)) for r in self.receipts]; name = lambda r, sep: r["part"] + sep if many else ""
        go = all(r["result"] == "OK" for r in self.receipts)      # one part that needs a fix holds the others up too
        lines = [(name(r, ". ") + v["shape"] + (" " + v["go"] if go else ""), v["problems"] or any(f["rule"] != "note" for f in r["fails"])) for r, v in vs]; self.head.say("\n".join(t for t, _ in lines), *(t for t, fix in lines if fix))
        for r, v in vs:
            for text in v["problems"]: self.add(name(r, ": ") + text, None, RED)
            fs = [(f, colour) for key, colour in (("fails", RED), ("warns", ORANGE)) for f in r[key] if f["rule"] != "note"]
            for (f, colour), text in zip(fs, nf.findings([f for f, _ in fs])): self.add(name(r, ": ") + text, f.get("at"), colour)
        for w in (self.list, self.key): w.setVisible(bool(self.found))
        self.ask([(r["part"], nf.support(r)) for r in self.receipts if nf.support(r) is not None], many)
        gaps = [(r, v) for r, v in vs if v["gaps"]]; self.part = next((r["part"] for r, v in vs if v["gaps"] or v["problems"]), None); self.note.setVisible(self.part is not None)
        self.note.setTitle("About Your Part Isn't Finished" if gaps else "A Load Pulls the Layers Apart"); self.gaps.setVisible(bool(gaps))
        self.gaps.setText("\n\n".join((["This isn't a fault in your part. These entries are still missing in the About Your Part panel:"] if gaps else []) + [name(r, ": ") + g for r, v in gaps for g in v["gaps"]]))

    def add(self, text, at, colour):
        i = W.QListWidgetItem(text); m = QtGui.QPixmap(12, 12); m.fill(QtGui.QColor.fromRgbF(*colour)); i.setIcon(QtGui.QIcon(m)); self.list.addItem(i); self.found.append((at, colour))

    def ask(self, parts, many):
        """one choice for each part where something still hangs; nothing at all when nothing does"""
        while self.asks.count(): w = self.asks.takeAt(0).widget(); w.hide(); w.deleteLater()
        self.choices = {}
        for part, now in parts:
            if many: l = label(); l.setText(part); self.asks.addWidget(l)
            c = W.QComboBox(); c.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon); c.setMinimumContentsLength(12); c.addItems([t for _, t in nf.SUPPORTS]); c.setCurrentIndex([k for k, _ in nf.SUPPORTS].index(now))
            c.activated.connect(lambda i, part=part: QtCore.QTimer.singleShot(0, lambda: self.held(part, nf.SUPPORTS[i][0]))); self.asks.addWidget(c); self.choices[part] = c      # later: the list is made anew, with this choice in it
        self.hold.setVisible(bool(parts))

    def held(self, part, choice):
        """write the choice in the part's note, and check again"""
        ch = where.chain(); p = nf.note_path(self.doc.FileName, part, len(ch.parts(self.doc)) == 1); note = ch.pn.load(p)
        if (note.get("support") or "") != choice: nf.save(p, nf.with_support(note, choice)); self.run()

    def to_note(self): self.marks.clear(); open_note(self.doc, self.part, CheckPanel)

    def draw(self, chosen):
        size = max([max(r["measured"]["size"]) for r in self.receipts if r.get("measured")] or [50.0])
        self.marks.show([(at, c, n == chosen) for n, (at, c) in enumerate(self.found) if at], max(0.4, size * 0.012))

    def pick(self, n):
        if not 0 <= n < len(self.found): return
        self.draw(n)
        if self.found[n][0]: self.marks.look_at(self.found[n][0])

    def choose(self):
        from .printerpanel import open_printer
        self.marks.clear(); open_printer(self.doc, CheckPanel)

    def reject(self): self.marks.clear(); Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
