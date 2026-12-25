"""The Printer form: which printer the parts are for (printer.py has the questions). It opens by itself the first time a button needs
the numbers, and from the Print Check panel later."""
import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import printer as pr, where


def open_printer(doc, back):
    """swap this form for the Printer form, and come back when that closes. Later, not now: the button that asks is in the form that goes"""
    def go(): Gui.Control.closeDialog(); Gui.Control.showDialog(PrinterPanel(doc, back, back))
    QtCore.QTimer.singleShot(0, go)


NEED = "The other panels use these settings to check and prepare your part, so they need to match your printer and your slicer settings."


class PrinterPanel:
    shown = None

    def __init__(self, doc, then, back=None):
        """then: the panel to open when there is a printer; back: the one to open on Cancel"""
        PrinterPanel.shown = self; self.doc, self.then, self.back = doc, then, back; self.path, why = where.printer(); self.old = where.chain().rc.load(self.path) if self.path else None
        self.form = W.QWidget(); self.form.setWindowTitle("Printer Settings"); self.form.setWindowIcon(QtGui.QIcon(where.icon("check"))); v = W.QVBoxLayout(self.form)
        def text(t="", small=False):
            l = W.QLabel(t); l.setWordWrap(True); l.setMinimumWidth(60); v.addWidget(l)
            if small: f = l.font(); f.setPointSizeF(f.pointSizeF() * 0.9); l.setFont(f)
            return l
        self.head = text(why + " " if why else ""); self.fields, self.wrong = {}, {}
        self.head.setText(self.head.text() + (self._from() if self.old else
            NEED + " These are the usual values for a 0.4 mm nozzle. Compare them with your slicer, and change what is different."))
        a = pr.answers(self.old) if self.old else pr.START
        for q in pr.QUESTIONS:
            row = W.QHBoxLayout(); l = W.QLabel(q.label); row.addWidget(l, 1); e = self.fields[q.key] = W.QLineEdit(a[q.key]); e.setMaximumWidth(90); e.setToolTip(q.why); l.setBuddy(e); row.addWidget(e); row.addWidget(W.QLabel("mm")); v.addLayout(row)
            text(q.why, True); self.wrong[q.key] = text(); self.wrong[q.key].setStyleSheet("font-weight: bold"); self.wrong[q.key].hide()
        self.fields["nozzle"].textEdited.connect(self.nozzle); self.usual = pr.lines(a["nozzle"])
        b = W.QPushButton("Use a Settings File…"); b.setToolTip("Uses a file with printer settings, for example one that somebody gave you"); b.clicked.connect(lambda *_: self.choose()); v.addWidget(b)
        text("To change these settings later, open Print Check and click Printer Settings.", True); v.addStretch()

    def _from(self):
        n = os.path.basename(self.path); return NEED + f" They were loaded from {n}." + ("" if where.is_own(self.path) else f" Your changes are saved in a new file, and {n} stays as it is.")

    def answers(self): return {k: e.text() for k, e in self.fields.items()}

    def nozzle(self, text):
        """another nozzle brings its usual line widths, unless somebody typed their own"""
        new = pr.lines(text)
        if new and self.usual == (self.fields["line_outer"].text(), self.fields["line_inner"].text()): self.fields["line_outer"].setText(new[0]); self.fields["line_inner"].setText(new[1]); self.usual = new

    def accept(self):
        a = self.answers(); bad = pr.problems(a)
        for k, l in self.wrong.items(): l.setText(bad.get(k, "")); l.setVisible(k in bad); self.fields[k].setStyleSheet("border: 2px solid #d9372c" if k in bad else "")
        if bad: self.fields[next(iter(bad))].setFocus(); return False
        if self.old is None or pr.profile(a, self.old) != self.old:
            p = self.path if self.path and where.is_own(self.path) else where.new_own()
            try: pr.save(p, pr.profile(a, self.old))
            except OSError as e: self.head.setText(f"The printer settings couldn't be saved: {e}"); return False
            where.set_profile(p)
        self.leave(self.then); return True

    def choose(self):
        p, _ = W.QFileDialog.getOpenFileName(self.form, "Printer Settings File", os.path.dirname(self.path or App.getUserAppDataDir()), "Printer settings (*.json)")
        if p: self.use(p)

    def use(self, p):
        bad = pr.unusable(p)
        if bad: self.head.setText(bad + " Choose another file, or fill in the settings here."); return
        where.set_profile(p); self.leave(self.then)

    def leave(self, to):
        Gui.Control.closeDialog(); PrinterPanel.shown = None
        if to: QtCore.QTimer.singleShot(0, lambda: Gui.Control.showDialog(to(self.doc)))

    def reject(self): self.leave(self.back); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel
