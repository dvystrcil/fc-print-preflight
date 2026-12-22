"""The Print note form, a task panel. What it saves is noteform.build(); the problems it lists are printnote.problems()."""
import os

import FreeCADGui as Gui
import Part
from PySide import QtWidgets as W

from . import noteform as nf, where


def direction(edge_ok, parts):
    """the direction of the selected face (its way out) or straight edge, in the project's own axes, or None"""
    for s in Gui.Selection.getSelectionEx("", 1):
        for sub in s.SubObjects:
            if isinstance(sub, Part.Face) and isinstance(sub.Surface, Part.Plane): v = sub.normalAt(0, 0)
            elif edge_ok and isinstance(sub, Part.Edge) and isinstance(sub.Curve, Part.Line): v = sub.valueAt(sub.LastParameter) - sub.valueAt(sub.FirstParameter); v.normalize()
            else: continue
            for body, _ in parts:                       # a feature picked inside a body is in the body's own axes
                if body is not s.Object and s.Object in getattr(body, "Group", []): v = body.Placement.Rotation.multVec(v)
            return tuple(v)
    return None


class Table(W.QWidget):
    """rows of text, with Add and Remove; pick: fill column 1 of the current row from the selection"""

    def __init__(self, heads, widths, changed, pick=None):
        super().__init__(); self.changed = changed; box = W.QVBoxLayout(self); box.setContentsMargins(0, 0, 0, 0)
        self.t = W.QTableWidget(0, len(heads)); self.t.setHorizontalHeaderLabels(heads); self.t.verticalHeader().hide(); self.t.setFixedHeight(110)
        self.t.horizontalHeader().setStretchLastSection(True); self.t.setWordWrap(True)
        for i, w in enumerate(widths): self.t.setColumnWidth(i, w)
        self.t.itemChanged.connect(lambda i: i.setToolTip(i.text()) if i.toolTip() != i.text() else changed()); box.addWidget(self.t); row = W.QHBoxLayout(); box.addLayout(row)
        for text, fn in [("Add", lambda: self.add()), ("Remove", self.remove)] + ([("Direction from selected face or edge", pick)] if pick else []):
            b = W.QPushButton(text); b.clicked.connect(lambda _=False, f=fn: f()); row.addWidget(b)

    def add(self, cells=None):
        r = self.t.rowCount(); self.t.insertRow(r)
        for c in range(self.t.columnCount()): self.t.setItem(r, c, W.QTableWidgetItem(cells[c] if cells else ""))
        self.t.setCurrentCell(r, 0)

    def remove(self):
        if self.t.currentRow() >= 0: self.t.removeRow(self.t.currentRow()); self.changed()

    def rows(self):
        text = lambda r, c: self.t.item(r, c).text() if self.t.item(r, c) else ""
        return [tuple(text(r, c) for c in range(self.t.columnCount())) for r in range(self.t.rowCount())]

    def fill(self, rows):
        self.t.setRowCount(0)
        for r in rows: self.add(r)


class NotePanel:
    def __init__(self, doc):
        self.doc, self.parts, self.old, self.busy = doc, where.chain().parts(doc), {}, True
        self.form = W.QWidget(); self.form.setWindowTitle("Print note"); v = W.QVBoxLayout(self.form)
        self.part = W.QComboBox(); self.part.addItems([o.Label for o, _ in self.parts]); self.part.setVisible(len(self.parts) > 1); v.addWidget(self.part)
        self.state = W.QLabel(); self.state.setWordWrap(True); v.addWidget(self.state)
        g = W.QGroupBox("Print direction"); f = W.QFormLayout(g); v.addWidget(g)
        self.up = W.QLineEdit(); self.up.setPlaceholderText("x, y, z"); b = W.QPushButton("Selected face goes on the bed"); b.clicked.connect(lambda *_: self.on_bed())
        self.why = W.QLineEdit(); self.why.setPlaceholderText("so the hook's shape is drawn in every layer")
        f.addRow(b); f.addRow("Up while printing", self.up); f.addRow("Why this way up", self.why)
        g = W.QGroupBox("Loads: what pulls, bends or clamps it (across the layers? say why it holds)"); q = W.QVBoxLayout(g); v.addWidget(g)
        self.loads = Table(["What", "Stretches along", "Why it holds"], [150, 115], self.changed, self.pick_load); q.addWidget(self.loads)
        self.loads_none = W.QLineEdit(); self.loads_none.setPlaceholderText("No loads? Say why: a cover, nothing pushes on it"); q.addWidget(self.loads_none)
        g = W.QGroupBox("Fits: what goes into it or onto it"); q = W.QVBoxLayout(g); v.addWidget(g)
        self.fits = Table(["What", "Clearance, mm", "Why"], [150, 115], self.changed); q.addWidget(self.fits)
        self.fits_none = W.QLineEdit(); self.fits_none.setPlaceholderText("No fits? Say why: it only lies on the desk"); q.addWidget(self.fits_none)
        for e in (self.up, self.why, self.loads_none, self.fits_none): e.textChanged.connect(lambda *_: self.changed())
        self.shown = 0; self.part.currentIndexChanged.connect(self.switch); self.load()

    def path(self, i=None): return nf.note_path(self.doc.FileName, self.parts[self.shown if i is None else i][0].Label, len(self.parts) == 1)

    def load(self):
        import printnote
        self.busy = True; self.old = printnote.load(self.path()) if os.path.isfile(self.path()) else {}; f = nf.form(self.old)
        self.up.setText(f["up"]); self.why.setText(f["why_up"]); self.loads.fill(f["loads"]); self.fits.fill(f["fits"])
        self.loads_none.setText(f["loads_none"]); self.fits_none.setText(f["fits_none"]); self.busy = False; self.changed()

    def switch(self, i):
        nf.save(self.path(), self.note()); self.shown = i; self.load()

    def note(self):
        return nf.build(dict(up=self.up.text(), why_up=self.why.text(), loads=self.loads.rows(), loads_none=self.loads_none.text(),
                             fits=self.fits.rows(), fits_none=self.fits_none.text()), self.old)

    def changed(self):
        if self.busy: return
        import printnote
        p = printnote.problems(self.note()); self.state.setText("Still to do:\n" + "\n".join("• " + x for x in p) if p else "The note is complete.")

    def on_bed(self):
        d = direction(False, self.parts)
        if d: self.up.setText(nf.vector_text(nf.up_from_face(d)))
        else: self.state.setText("Click a flat face on the model first, then this button.")

    def pick_load(self):
        d = direction(True, self.parts); r = self.loads.t.currentRow()
        if not d or r < 0: self.state.setText("Click a row here, then a flat face or a straight edge on the model, then this button."); return
        self.loads.t.item(r, 1).setText(nf.vector_text(nf._clean(d)))

    def accept(self): nf.save(self.path(), self.note()); return self._close()
    def reject(self): return self._close()
    def _close(self): Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel
