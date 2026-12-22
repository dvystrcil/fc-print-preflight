"""The Check panel: run the chain on a copy of the open project, list what it found, and mark each place on the model."""
import os
import tempfile

import FreeCAD as App
import FreeCADGui as Gui
from pivy import coin
from PySide import QtCore, QtGui, QtWidgets as W

from . import noteform as nf, where

RED, ORANGE = (0.85, 0.1, 0.1), (0.95, 0.6, 0.1)


def check(doc, profile):
    """[receipt], from a copy: the open project isn't touched, and unsaved changes are checked too"""
    ch = where.chain(); only = len(ch.parts(doc)) == 1

    def note(label, _only):
        p = nf.note_path(doc.FileName, label, only)
        return ch.pn.load(p) if os.path.isfile(p) else None
    with tempfile.TemporaryDirectory(prefix="printchain-") as d:
        copy = os.path.join(d, os.path.basename(doc.FileName)); doc.saveCopy(copy)
        try: return ch.run(copy, note, ch.rc.load(profile), os.path.join(d, "out"))
        finally: App.setActiveDocument(doc.Name)


class Marks:
    """balls on the model at the findings, drawn over it; nothing is added to the project"""

    def __init__(self, doc): self.view = Gui.getDocument(doc.Name).ActiveView; self.root = None

    def show(self, spots, r):
        self.clear(); self.root = coin.SoAnnotation()
        for at, colour, big in spots:
            s = coin.SoSeparator(); m = coin.SoMaterial(); m.diffuseColor.setValue(*colour); m.emissiveColor.setValue(*(c * 0.6 for c in colour))
            t = coin.SoTranslation(); t.translation.setValue(*at); b = coin.SoSphere(); b.radius = r * (2.0 if big else 1.0)
            for n in (m, t, b): s.addChild(n)
            self.root.addChild(s)
        self.view.getSceneGraph().addChild(self.root)

    def look_at(self, at):
        cam = self.view.getCameraNode(); d = coin.SbVec3f(0, 0, -1); d = cam.orientation.getValue().multVec(d)
        cam.position.setValue(coin.SbVec3f(*at) - d * cam.focalDistance.getValue())

    def clear(self):
        if self.root is None: return
        try: self.view.getSceneGraph().removeChild(self.root)
        except Exception: App.Console.PrintLog("Print Chain: the view is gone, and its marks with it\n")
        self.root = None


class CheckPanel:
    def __init__(self, doc):
        self.doc, self.marks, self.found = doc, Marks(doc), []
        self.form = W.QWidget(); self.form.setWindowTitle("Print check"); v = W.QVBoxLayout(self.form)
        self.head = W.QLabel(); self.head.setWordWrap(True); v.addWidget(self.head)
        self.list = W.QTreeWidget(); self.list.setHeaderLabels(["Rule", "What"]); self.list.setMinimumHeight(260); self.list.setWordWrap(True); self.list.setRootIsDecorated(False)
        self.list.currentItemChanged.connect(lambda i, _: self.pick(i)); v.addWidget(self.list)
        v.addWidget(W.QLabel("Red: to fix. Orange: look at it. Click a line to go there."))
        row = W.QHBoxLayout(); v.addLayout(row); b = W.QPushButton("Check again"); b.clicked.connect(lambda *_: self.run()); row.addWidget(b)
        b = W.QPushButton("Printer..."); b.clicked.connect(lambda *_: self.choose()); row.addWidget(b)
        self.printer = W.QLabel(); self.printer.setWordWrap(True); v.addWidget(self.printer); self.run()

    def run(self):
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor); p = where.profile(); self.printer.setText(f"Printer's numbers: {os.path.basename(p)}"); self.printer.setToolTip(p)
        self.marks.clear(); self.list.clear(); self.found = []
        try: self.receipts = check(self.doc, p)
        except Exception as e: self.receipts = []; self.head.setText(f"The check stopped: {type(e).__name__}: {e}"); App.Console.PrintError(f"Print Chain: {type(e).__name__}: {e}\n"); return
        finally: W.QApplication.restoreOverrideCursor()
        text = [nf.headline(r) for r in self.receipts]
        if any(f["rule"] == "note" for r in self.receipts for f in r["fails"]): text.append("Use the Print note button first: the note is missing or not complete.")
        self.head.setText("\n".join(text))
        for r in self.receipts:
            for key, colour in (("fails", RED), ("warns", ORANGE)):
                for f in r[key]:
                    i = W.QTreeWidgetItem([f["rule"], (f"{r['part']}: " if len(self.receipts) > 1 else "") + f["text"]]); i.setForeground(0, QtGui.QBrush(QtGui.QColor.fromRgbF(*colour)))
                    i.setToolTip(1, f["text"]); self.list.addTopLevelItem(i); self.found.append((f.get("at"), colour))
        self.draw(-1)

    def draw(self, chosen):
        size = max([max(r["measured"]["size"]) for r in self.receipts if r.get("measured")] or [50.0])
        self.marks.show([(at, c, n == chosen) for n, (at, c) in enumerate(self.found) if at], max(0.4, size * 0.012))

    def pick(self, item):
        n = self.list.indexOfTopLevelItem(item) if item else -1
        if n < 0: return
        self.draw(n)
        if self.found[n][0]: self.marks.look_at(self.found[n][0])

    def choose(self):
        p, _ = W.QFileDialog.getOpenFileName(self.form, "The printer's print profile", os.path.dirname(where.profile()), "Print profile (*.json)")
        if p: where.set_profile(p); self.run()

    def reject(self): self.marks.clear(); Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
