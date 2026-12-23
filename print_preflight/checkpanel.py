"""The Check panel: run the chain on a copy of the open project, list what it found, and mark each place on the model."""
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


def open_note(doc, part, back):
    """swap this form for the Print note form, and come back when that closes. Later, not now: the button that asks is in the form that goes"""
    def go():
        from .notepanel import NotePanel
        Gui.Control.closeDialog(); Gui.Control.showDialog(NotePanel(doc, part, lambda: QtCore.QTimer.singleShot(0, lambda: Gui.Control.showDialog(back(doc)))))
    QtCore.QTimer.singleShot(0, go)


class CheckPanel:
    WHAT = "Looks for places on your part that won't print well, the way up your print note says. It changes nothing."

    def __init__(self, doc):
        self.doc, self.marks, self.found = doc, Findings(doc), []
        self.form = W.QWidget(); self.form.setWindowTitle("Print check"); v = W.QVBoxLayout(self.form)
        what = label(); what.setText(self.WHAT); v.addWidget(what); self.head = label(True); v.addWidget(self.head)
        # one plain column that wraps: no table, because its headings can't be read in every theme and its cells cut the text off
        self.list = W.QListWidget(); self.list.setWordWrap(True); self.list.setTextElideMode(QtCore.Qt.ElideNone); self.list.setResizeMode(W.QListView.Adjust); self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.list.setSpacing(2)
        self.list.setStyleSheet("QListWidget::item:selected { background: #1f5fa8; color: white; }")      # a theme's own can be white on pale blue
        self.list.setMinimumHeight(220); self.list.currentRowChanged.connect(self.pick); v.addWidget(self.list)
        self.key = label(); self.key.setText("Click a line to see its place on the model. Red: to fix. Orange: look at it, and decide."); v.addWidget(self.key)
        self.note = W.QGroupBox("Still to fill in"); q = W.QVBoxLayout(self.note); self.gaps = label(); q.addWidget(self.gaps); v.addWidget(self.note)
        self.fill = W.QPushButton("Open the print note"); self.fill.clicked.connect(lambda *_: self.to_note()); q.addWidget(self.fill)
        row = W.QHBoxLayout(); v.addLayout(row); b = W.QPushButton("Check again"); b.clicked.connect(lambda *_: self.run()); row.addWidget(b)
        b = W.QPushButton("Printer..."); b.clicked.connect(lambda *_: self.choose()); row.addWidget(b)
        self.printer = label(); v.addWidget(self.printer); v.addStretch(); self.run()

    def run(self):
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor); p = where.profile(); self.printer.setText(f"Printer's numbers: {os.path.basename(p)}"); self.printer.setToolTip(p)
        self.marks.clear(); self.list.clear(); self.found = []; self.receipts = []; self.show()
        try: self.receipts = check(self.doc, p)
        except Exception as e: self.head.setText(f"The check stopped, so the shape isn't checked: {type(e).__name__}: {e}"); App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n"); return
        finally: W.QApplication.restoreOverrideCursor()
        self.show(); self.draw(-1)

    def show(self):
        many = len(self.receipts) > 1; vs = [(r, nf.verdict(r)) for r in self.receipts]; name = lambda r, sep: r["part"] + sep if many else ""
        self.head.setText("\n".join(name(r, ". ") + v["shape"] for r, v in vs)); seen = set()
        for r, v in vs:
            for text in v["problems"]: self.add(name(r, ": ") + "Load: " + text, None, RED)
            for key, colour in (("fails", RED), ("warns", ORANGE)):
                for f in r[key]:
                    if f["rule"] != "note": self.add(name(r, ": ") + nf.finding(f, f["rule"] not in seen), f.get("at"), colour); seen.add(f["rule"])
        for w in (self.list, self.key): w.setVisible(bool(self.found))
        gaps = [(r, v) for r, v in vs if v["gaps"]]; self.part = next((r["part"] for r, v in vs if v["gaps"] or v["problems"]), None); self.note.setVisible(self.part is not None)
        self.note.setTitle("Still to fill in: the print note" if gaps else "A load pulls the layers apart"); self.gaps.setVisible(bool(gaps))
        self.gaps.setText("\n\n".join((["This isn't a fault in the part."] if gaps else []) + [name(r, ": ") + g for r, v in gaps for g in v["gaps"]]))

    def add(self, text, at, colour):
        i = W.QListWidgetItem(text); m = QtGui.QPixmap(12, 12); m.fill(QtGui.QColor.fromRgbF(*colour)); i.setIcon(QtGui.QIcon(m)); self.list.addItem(i); self.found.append((at, colour))

    def to_note(self): self.marks.clear(); open_note(self.doc, self.part, CheckPanel)

    def draw(self, chosen):
        size = max([max(r["measured"]["size"]) for r in self.receipts if r.get("measured")] or [50.0])
        self.marks.show([(at, c, n == chosen) for n, (at, c) in enumerate(self.found) if at], max(0.4, size * 0.012))

    def pick(self, n):
        if not 0 <= n < len(self.found): return
        self.draw(n)
        if self.found[n][0]: self.marks.look_at(self.found[n][0])

    def choose(self):
        p, _ = W.QFileDialog.getOpenFileName(self.form, "The printer's print profile", os.path.dirname(where.profile()), "Print profile (*.json)")
        if p: where.set_profile(p); self.run()

    def reject(self): self.marks.clear(); Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
