"""The Layers panel: the part cut open at one layer, with that layer's printed lines on it (platform/freecad/layers.py). It shows the
part as it is printed, with the points, slopes and chamfers the chain adds. Nothing in the project changes."""
import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import noteform as nf, where
from .checkpanel import all_notes
from .marks import OneLayer


class LayersPanel:
    def __init__(self, doc):
        self.doc, self.parts, self.marks, self.s, self.profile = doc, where.chain().parts(doc), OneLayer(doc), None, where.chain().rc.load(where.profile())
        self.most = float(self.profile.get("air", {}).get("max_strand", 5.0))
        self.form = W.QWidget(); self.form.setWindowTitle("Layers"); self.form.setWindowIcon(QtGui.QIcon(where.icon("layers"))); v = W.QVBoxLayout(self.form)
        self.part = W.QComboBox(); self.part.addItems([o.Label for o, _ in self.parts]); self.part.setVisible(len(self.parts) > 1); v.addWidget(self.part)
        def text(): l = W.QLabel(); l.setWordWrap(True); l.setMinimumWidth(60); v.addWidget(l); return l
        text().setText(nf.layers_words(all_notes(doc))); self.way = text(); row = W.QHBoxLayout(); v.addLayout(row)
        self.slider = W.QSlider(QtCore.Qt.Horizontal); self.slider.setPageStep(10); row.addWidget(self.slider, 1); self.box = W.QSpinBox(); row.addWidget(self.box)
        self.words = text(); self.next = W.QPushButton("Next Layer With a Line in Mid-Air"); self.next.clicked.connect(lambda *_: self.go_next()); v.addWidget(self.next)
        self.above = W.QPushButton("Look From Above the Bed"); self.above.clicked.connect(lambda *_: self.look_down()); v.addWidget(self.above)
        text().setText("Orange lines are the walls. Blue is a strip too thin for a whole line. Red lines will print in mid-air. Grey is the inside, which your slicer fills.")
        text().setText("This is a close estimate. Your slicer's preview shows the real lines, with bridges and seams."); v.addStretch()
        self.slider.valueChanged.connect(self.box.setValue); self.box.valueChanged.connect(self.slider.setValue); self.slider.valueChanged.connect(lambda n: self.show(n - 1))
        self.part.currentIndexChanged.connect(self.load); self.load(0)

    def note(self, i):
        p = nf.note_path(self.doc.FileName, self.parts[i][0].Label, len(self.parts) == 1)
        return where.chain().pn.load(p) if os.path.isfile(p) else {}

    def load(self, i):
        self.marks.clear(); self.s = None; ok = False; W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try: self.slice(i); ok = True
        except Exception as e: self.way.setText(f"The layers can't be shown: {e}"); self.words.setText(""); App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n")
        finally: W.QApplication.restoreOverrideCursor()
        for w in (self.slider, self.box, self.next, self.above): w.setEnabled(ok)
        if not ok: return
        for w in (self.slider, self.box): w.blockSignals(True); w.setRange(1, self.s.count); w.setValue((self.s.count + 1) // 2); w.blockSignals(False)
        self.show(self.slider.value() - 1); self.face_it()

    def slice(self, i):
        ch = where.chain(); layers = ch.layers
        note = self.note(i); own = ch.tr.look(self.parts[i][0], note, self.profile); sh = own["shape"] if own else self.parts[i][0].Shape.copy(); up = ch.pn._vec(note.get("up")); said = "You chose this in the About Your Part panel."
        if len(sh.Solids) != 1: raise ValueError(f"the part must be one solid, and it is {len(sh.Solids)}")
        if up is None:
            o = where.orient(); found = o.rank(o.triangles(sh), overhang_deg=float(self.profile["teardrop"]["overhang_deg"]), bed=self.profile.get("bed_mm"), high=self.profile.get("height_mm"))
            if not found: raise ValueError("no print position was found. Choose one in the About Your Part panel first")
            up = found[0]["up"]; said = "This is a suggestion. You can choose another one in the About Your Part panel."
        self.up = tuple(up)
        try: new = sh.Solids[0] if own and own["by_hand"] else ch.prepare(sh.Solids[0], App.Vector(*self.up), note, self.profile, own and own["off"])[0]
        finally: App.setActiveDocument(self.doc.Name)          # the chamfers are cut in a project of their own, which closes after: without this no button works
        self.s = layers.Sliced(new, self.up, self.profile); self.bore = layers._in_a_bore(new, self.s); self.way.setText(f"{nf.prints(self.up)} {said}")

    def hangs(self, k):
        """(the lengths that count, how many are in a lying bore): Check leaves a bore's roof to its point, so this does too"""
        out, bores = [], 0
        for l in self.s.air(k):
            m = l.interpolate(0.5, normalized=True)
            if self.bore(self.s.back(m.x, m.y, (k + 0.5) * self.s.h)): bores += 1
            else: out.append(l.length)
        return out, bores

    def show(self, k):
        if self.s is None: return
        out, bores = self.hangs(k); self.words.setText(nf.layer_words(k, self.s.count, self.s.h, out, self.most) + ("\nRed lines at the top of a hole that lies on its side are normal, because the pointed relief closes it." if bores else ""))
        self.marks.show(self.s, k, self.up)

    def go_next(self):
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try: k = nf.next_hanging(self.slider.value() - 1, self.s.count, lambda n: max(self.hangs(n)[0], default=0.0), self.most)
        finally: W.QApplication.restoreOverrideCursor()
        if k is None: self.words.setText(self.words.text().split("\n")[0] + f"\nNo layer has a line longer than {self.most:g} mm in mid-air.")
        else: self.slider.setValue(k + 1); self.show(k); self.face_it()

    def face_it(self):
        """turn the view only when the cut faces away from it, or nearly: from there the layer can't be seen"""
        d = Gui.getDocument(self.doc.Name).ActiveView.getViewDirection()
        if sum(a * b for a, b in zip(d, self.up)) > -0.3: self.look_down()

    def look_down(self): v = Gui.getDocument(self.doc.Name).ActiveView; v.setViewDirection(tuple(-c for c in self.up)); v.fitAll()
    def reject(self): self.marks.clear(); Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
