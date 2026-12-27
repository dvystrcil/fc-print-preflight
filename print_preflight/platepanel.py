"""The Make a Plate panel: the parts of an assembly, a tick and a number for each, and one 3MF with all of them. Only a part whose export is
finished and still true can be ticked; the panel can export the others again."""
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import tempfile

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import kit, noteform as nf, plate, where
from .checkpanel import Said, label
from .exportpanel import ToSlicer, keep, prepare


def unsaved(path):
    """is this project open with changes that aren't in its file?"""
    return any(d.FileName and os.path.realpath(d.FileName) == os.path.realpath(path) and Gui.getDocument(d.Name) and Gui.getDocument(d.Name).Modified for d in App.listDocuments().values())


def on_plates(plates, bed):
    """what lies where, in words"""
    lines = ["\n".join(f"{k} x {n}" for n, k in on) for on in plates]
    if len(lines) == 1: return "On the plate:\n" + lines[0]
    return f"These parts need {len(lines)} plates. All of them are in the one 3MF, and each is a print of its own. The printer you choose in your slicer must have the same bed, {bed[0]:g} x {bed[1]:g} mm, or the parts don't lie in the middle of their plates.\n\n" + "\n\n".join(f"Plate {i}:\n{t}" for i, t in enumerate(lines, 1))


class Row(W.QWidget):
    def __init__(self, key, n, want, changed):
        super().__init__(); self.key, self.want, self.state = key, want, None; g = W.QGridLayout(self); g.setContentsMargins(0, 2, 0, 2); g.setColumnStretch(0, 1)
        self.tick = W.QCheckBox(key[1]); self.tick.setToolTip(key[0]); self.n = W.QSpinBox(); self.n.setRange(1, 99); self.n.setValue(n); self.n.setToolTip("How many of this part to print")
        self.why = label(); self.why.setIndent(22); g.addWidget(self.tick, 0, 0); g.addWidget(self.n, 0, 1); g.addWidget(self.why, 1, 0, 1, 2)
        self.tick.clicked.connect(lambda on: (setattr(self, "want", on), changed())); self.n.valueChanged.connect(lambda *_: changed())

    def look(self, profile):
        s = plate.state(*self.key, profile); self.state = s._replace(ready=False, export=False, why="The project has changes that aren't saved. Save it first.") if unsaved(self.key[0]) else s
        s = self.state; self.tick.setEnabled(s.ready); self.tick.setChecked(s.ready and self.want); self.n.setEnabled(s.ready); self.why.setText(s.why); self.why.setVisible(bool(s.why))


class PlatePanel(ToSlicer):
    NAME = "Make a Plate"; shown = None

    def __init__(self, doc):
        PlatePanel.shown = self; self.doc = doc; self.form = W.QWidget(); self.form.setWindowTitle(self.NAME); self.form.setWindowIcon(QtGui.QIcon(where.icon("plate"))); v = W.QVBoxLayout(self.form); self.rows = []; self.found = {}
        def button(name, f): b = W.QPushButton(name); b.clicked.connect(lambda *_: f()); v.addWidget(b); return b
        self.what = label(); v.addWidget(self.what); self.lost = Said(); v.addWidget(self.lost); self.list = W.QVBoxLayout(); v.addLayout(self.list)
        self.again = button("", self.export); self.add = button("Add Project…", self.ask); self.go = button("", self.run); self.state = Said(); v.addWidget(self.state); self.slicer_buttons(v, button)
        self.folder = button("Open the Folder", lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(plate.folder(doc.FileName)))); v.addStretch()
        self.made = None; old = plate.saved(doc.FileName); self.found, lost = kit.parts(doc)
        for key, n in self.found.items(): self.row(key, old.get(key, n), not old or key in old)
        for key, n in old.items():
            if key not in self.found: self.row(key, n, True)
        self.what.setText("Make a Plate puts the parts of this assembly together in one 3MF for your slicer. The numbers come from the assembly: change them if you need more." if self.found else
                          "Make a Plate puts parts from several projects together in one 3MF for your slicer. This project has no links to parts, so add the projects yourself.")
        if lost: words = "The part file isn't found for: " + ", ".join(lost) + ". Keep the part files where the assembly looks for them, then open it again."; self.lost.say(words, words)
        self.lost.setVisible(bool(lost))
        if not Gui.getDocument(doc.Name).Modified and plate.current(doc.FileName, where.chain().rc.load(where.profile())): self.made = {(p, n, k) for (p, n), k in old.items()}
        self.look()

    def row(self, key, n=1, want=True): r = Row(key, n, want, self.words); self.rows.append(r); self.list.addWidget(r); return r

    def look(self):
        p = where.chain().rc.load(where.profile())
        for r in self.rows: r.look(p)
        self.words()

    def words(self):
        some = [r for r in self.rows if r.tick.isChecked()]; todo = self.todo(); k = sum(r.n.value() for r in some); mod = Gui.getDocument(self.doc.Name).Modified
        self.go.setText(("Save the Project and Make the Plate" if mod else "Make the Plate") + (f" ({k} part{'s' * (k != 1)})" if k else "")); self.go.setEnabled(bool(some))
        self.again.setText(f"Check and Export {len(todo)} Project{'s' * (len(todo) != 1)}"); self.again.setVisible(bool(todo)); self.folder.setEnabled(os.path.isdir(plate.folder(self.doc.FileName)))
        self.open.setVisible(bool(some) and {(*r.key, r.n.value()) for r in some} == self.made); self.offer()      # only for what is in the 3MF

    def todo(self): return sorted({r.key[0] for r in self.rows if r.state.export})

    def ask(self):
        ps, _ = W.QFileDialog.getOpenFileNames(self.form, "Add Projects", os.path.dirname(self.doc.FileName), "FreeCAD projects (*.FCStd)")
        self.take(ps)

    def take(self, paths):
        """add the parts of these projects to the list"""
        bad = []
        for p in map(os.path.normpath, paths):
            try: names = kit.labels(p)
            except Exception as e: bad.append(f"{os.path.basename(p)} can't be opened: {e}"); continue
            if not names: bad.append(f"There is no part in {os.path.basename(p)}.")
            for n in names:
                if (p, n) not in [r.key for r in self.rows]: self.row((p, n))
        self.state.say("\n".join(bad), *bad); self.look()

    def export(self):
        """what Export for Printing does, for every project that needs it. A part with something to fix gets no files"""
        good, bad = [], []; W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            for p in self.todo():
                name = os.path.basename(p)
                try:
                    with tempfile.TemporaryDirectory(prefix="print-preflight-") as tmp:
                        rs, made = prepare(p, where.profile(), tmp)
                        if all(r["result"] == "OK" for r in rs): keep(made, plate.export_folder(p)); good.append(f"{name}: exported.")
                        else: bad += [f"{name}: {nf.headline(r).splitlines()[0]}" for r in rs if r["result"] != "OK"]
                except Exception as e: bad.append(f"{name} stopped with an error: {type(e).__name__}: {e}"); App.Console.PrintError(f"Print Preflight: {bad[-1]}\n")
        finally: App.setActiveDocument(self.doc.Name); W.QApplication.restoreOverrideCursor()
        self.state.say("\n".join(good + bad + (["", "Open that project and click Print Check to see what to do."] if bad else [])), *bad); self.look()

    def run(self):
        self.made = None; self.sent.say(""); rows = [(*r.key, r.n.value()) for r in self.rows if r.tick.isChecked()]
        try:
            if Gui.getDocument(self.doc.Name).Modified: self.doc.save(); Gui.getDocument(self.doc.Name).Modified = False
            p = where.chain().rc.load(where.profile()); path, plates = plate.write(self.doc.FileName, rows, p)
        except (plate.NotReady, OSError, ValueError) as e: bad = str(e); self.state.say(bad, *bad.split("\n")); self.look(); return
        self.made = set(rows); self.look(); self.state.say(on_plates(plates, p.get("bed_mm") or plate.threemf.BED) + f"\n\nSaved as {os.path.basename(path)} in the folder {os.path.basename(plate.folder(self.doc.FileName))}.\n\nClick Open in My Slicer, or open the 3MF yourself.")

    def plate(self): return os.path.join(plate.folder(self.doc.FileName), os.path.splitext(os.path.basename(self.doc.FileName))[0] + ".3mf")
    def reject(self): Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
