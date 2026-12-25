"""The About Your Part panel. It suggests a print direction (chain/orient.py) and draws the layers on the
model; the person decides. What it saves is noteform.build(); what is still missing comes from printnote.problems()."""
import math
import os
import re

import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets as W

from . import noteform as nf, where
from .checkpanel import CheckPanel, swap
from .marks import Layers

CLICK = "To use a different position, click a flat face on the model, then click the button below."


def selected(edge_ok, parts):
    """((x, y, z), "Face4") of the selected flat face (its way out) or straight edge, in the project's own axes; (None, why not)"""
    name = None
    for s in Gui.Selection.getSelectionEx("", 1):
        for sub, name in zip(s.SubObjects, s.SubElementNames):
            if isinstance(sub, Part.Face) and isinstance(sub.Surface, Part.Plane): v = sub.normalAt(0, 0)
            elif edge_ok and isinstance(sub, Part.Edge) and isinstance(sub.Curve, Part.Line): v = sub.valueAt(sub.LastParameter) - sub.valueAt(sub.FirstParameter); v.normalize()
            else: continue
            for body, _ in parts:                       # a feature picked inside a body is in the body's own axes
                if body is not s.Object and s.Object in getattr(body, "Group", []): v = body.Placement.Rotation.multVec(v)
            return tuple(v), name
    return None, (f"{name} isn't flat. " if name and name.startswith("Face") else f"{name} isn't a face. " if name else "") + CLICK


def line(hint, changed):
    """a field for a number or a direction. A sentence goes in a Sentence"""
    e = W.QLineEdit(); e.setPlaceholderText(hint); e.setMinimumWidth(60)
    def new(t): e.setToolTip(t); e.hasFocus() or e.setCursorPosition(0); changed()      # filled in by a button: show its start
    e.textChanged.connect(new); return e


class Sentence(W.QTextEdit):
    """a field that wraps, and is as high as its text (the owner, 2026-12-24: in one line, a long answer hid its start). To the
    rest of the panel it is a QLineEdit: text(), setText(), and never a line break"""

    def __init__(self, hint, changed):
        super().__init__(); self.setPlaceholderText(hint); self.setAcceptRichText(False); self.setTabChangesFocus(True); self.setMinimumWidth(160)      # with less room than this, a form puts the name above the field
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff); self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff); self.setWordWrapMode(QtGui.QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.textChanged.connect(lambda: (self.fit(), self.setToolTip(self.text()), changed()))

    @staticmethod
    def one_line(t): return re.sub(r"\s*[\r\n\u2028\u2029]+\s*", " ", t.strip("\r\n\u2028\u2029"))
    def text(self): return self.one_line(self.document().toRawText())
    def setText(self, t): self.setPlainText(self.one_line(t))

    def fit(self):
        d = self.document(); hint = 0 if self.text() else self.fontMetrics().boundingRect(QtCore.QRect(0, 0, max(self.viewport().width() - 2 * int(d.documentMargin()), 1), 9999), QtCore.Qt.TextWordWrap, self.placeholderText()).height() + 2 * d.documentMargin()
        h = math.ceil(max(d.size().height(), hint)) + self.height() - self.contentsRect().height()
        if h == self.height(): return
        self.setFixedHeight(h)
        if self.hasFocus(): QtCore.QTimer.singleShot(0, self, self.follow)

    def follow(self):
        """the panel scrolls along when the text grows past its edge"""
        a = self.parentWidget()
        while a and not isinstance(a, W.QScrollArea): a = a.parentWidget()
        if a and a.widget(): p = self.viewport().mapTo(a.widget(), self.cursorRect().center()); a.ensureVisible(p.x(), p.y(), 0, 30)

    def resizeEvent(self, e): super().resizeEvent(e); self.fit()
    def wheelEvent(self, e): e.ignore()                     # the panel scrolls, not the field
    def insertFromMimeData(self, m): self.textCursor().insertText(self.one_line(m.text()))
    def keyPressEvent(self, e): e.ignore() if e.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter) else super().keyPressEvent(e)


def note_label():
    l = W.QLabel(); l.setWordWrap(True); l.setMinimumWidth(60); return l


class Rows(W.QWidget):
    """one small block of named fields per row. No table: its headings can't be read in every theme, and it needs a wide panel"""

    def __init__(self, fields, add, changed, pick=None):
        super().__init__(); self.fields, self.changed, self.pick, self.cards = fields, changed, pick, []
        self.box = W.QVBoxLayout(self); self.box.setContentsMargins(0, 0, 0, 0); self.b = W.QPushButton(add); self.b.clicked.connect(lambda *_: self.add()); self.box.addWidget(self.b)

    def add(self, cells=None):
        card = W.QFrame(); card.setFrameShape(W.QFrame.StyledPanel); f = W.QFormLayout(card); f.setContentsMargins(6, 6, 6, 6); f.setRowWrapPolicy(W.QFormLayout.WrapLongRows); edits = []
        for i, (name, hint) in enumerate(self.fields):
            e = (line if i == 1 else Sentence)(hint, self.changed); e.setText(cells[i] if cells else ""); edits.append(e); f.addRow(name, e)
            if self.pick and i == 1:
                b = W.QPushButton("Use the Selected Face or Edge"); b.clicked.connect(lambda *_, e=e: self.pick(e)); f.addRow(b)
        x = W.QPushButton("Remove"); x.clicked.connect(lambda *_: self.remove(card)); f.addRow(x)
        self.cards.append((card, edits)); self.box.insertWidget(self.box.count() - 1, card); self.changed(); return edits

    def remove(self, card):
        self.cards = [c for c in self.cards if c[0] is not card]; self.box.removeWidget(card); card.hide(); card.deleteLater(); self.changed()

    def rows(self): return [tuple(e.text() for e in edits) for _, edits in self.cards]

    def fill(self, rows):
        for c, _ in list(self.cards): self.box.removeWidget(c); c.hide(); c.deleteLater()
        self.cards = []
        for r in rows: self.add(r)


class NotePanel:
    def __init__(self, doc, part=None, back=None, name=None):
        """part: the label to begin with. back: what to do when this form closes, and name: the panel that opens then; without them, OK goes on to Print Check"""
        self.back = back; self.doc, self.parts, self.old, self.busy, self.auto_why = doc, where.chain().parts(doc), {}, True, ""
        self.layers = Layers(doc); self.profile = where.chain().rc.load(where.profile()); self.form = W.QWidget(); self.form.setWindowTitle("About Your Part"); self.form.setWindowIcon(QtGui.QIcon(where.icon("note"))); v = W.QVBoxLayout(self.form); self.layers.form = self.form
        def say(t, box): l = note_label(); l.setText(t); box.addWidget(l)
        say("How will your part be printed and used? Print Check and Export for Printing use your answers to find problems and prepare the files. This panel will not alter your part.", v)
        self.part = W.QComboBox(); self.part.addItems([o.Label for o, _ in self.parts]); self.part.setVisible(len(self.parts) > 1); v.addWidget(self.part)
        self.state = note_label(); v.addWidget(self.state); say(f"Click OK to save and go back to {name}." if back else "Click OK to save and continue to Print Check.", v)
        g = W.QGroupBox("Print Position"); q = W.QVBoxLayout(g); v.addWidget(g); say("The print position sets the direction of the layers and which areas need support. A print is strong along its layers and weak between them.", q)
        self.choice = W.QComboBox(); self.choice.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon); self.choice.setMinimumContentsLength(12); self.choice.activated.connect(self.choose); q.addWidget(self.choice)
        self.facts = note_label(); q.addWidget(self.facts); self.picked = note_label(); q.addWidget(self.picked)
        self.bed = W.QPushButton("Put This Face on the Bed"); self.bed.clicked.connect(lambda *_: self.on_bed()); q.addWidget(self.bed)
        f = W.QFormLayout(); f.setRowWrapPolicy(W.QFormLayout.WrapLongRows); q.addLayout(f); self.up = line("Z, or 0, 0, 1", self.changed); self.why = Sentence("so the hook's shape is in every layer", self.changed)
        f.addRow("Up", self.up); f.addRow("Why", self.why)
        g = W.QGroupBox("Top Edges"); q = W.QVBoxLayout(g); v.addWidget(g)
        self.top = W.QComboBox(); self.top.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon); self.top.setMinimumContentsLength(12); self.tops = nf.top_choices(self.profile); self.top.addItems([t for _, t in self.tops]); q.addWidget(self.top)
        say("This sets the chamfer on the edges that face up. A chamfer removes the sharp edge. If an edge doesn't have enough room, its chamfer will be smaller.", q)
        g = W.QGroupBox("Overhangs"); q = W.QVBoxLayout(g); v.addWidget(g); self.slopes = W.QCheckBox("Add slopes under overhangs"); q.addWidget(self.slopes)
        say("A slope fills in the space under an overhang so it prints without supports. Turn this off if an area has to keep its shape.", q)
        g = W.QGroupBox("Loads"); q = W.QVBoxLayout(g); v.addWidget(g)
        say("A load is anything that pulls, pushes or bends your part when you use it, such as a bag on a hook or a tight screw. A load that pulls the layers apart can split the print.", q)
        say("For the direction, enter the way the plastic stretches. This can differ from the way the load pulls. For example, a bag pulls down on a hook's arm, but the arm stretches along its length.", q)
        say("Write X, Y or Z, or click a face or an edge and use the button. A load that only presses the layers together can't split them: say so in It holds because.", q)
        self.loads = Rows([("What", "a bag hangs on the arm"), ("Direction", "Z, or 0, 0, 1"), ("It holds because", "only if it crosses the layers")], "Add a Load", self.changed, self.pick_load); q.addWidget(self.loads)
        self.loads_why, self.loads_none = self.reason(q, "If your part has no loads, explain why:", "It's a cover, and nothing pushes on it")
        g = W.QGroupBox("Fits"); q = W.QVBoxLayout(g); v.addWidget(g)
        say("A fit is anything that goes in or on your part. Clearance is the extra space around it. For example, a screw needs a hole slightly larger than the screw.", q)
        self.fits = Rows([("What", "M4 screw"), ("Clearance, mm", "0.5"), ("Why", "it slides in")], "Add a Fit", self.changed); q.addWidget(self.fits)
        self.fits_why, self.fits_none = self.reason(q, "If nothing goes in or on your part, explain why:", "It's a solid block without holes"); v.addStretch()
        self.shown = next((i for i, (o, _) in enumerate(self.parts) if o.Label == part), 0); self.part.setCurrentIndex(self.shown); self.part.currentIndexChanged.connect(self.switch); self.load(); Gui.Selection.addObserver(self); self.look()
        QtCore.QTimer.singleShot(0, lambda: self.layers.root and self.layers.look(self.tris, self.drawn))      # again when the form is there: it can cover a part of the view

    def reason(self, box, words, example):
        """a line that stays, and the field below it; changed() shows both only while the list above is empty"""
        l = note_label(); l.setText(words); e = Sentence(example, self.changed); l.setBuddy(e); box.addWidget(l); box.addWidget(e); return l, e

    # --- the selection, as it changes (FreeCAD calls these by name)
    def addSelection(self, *_): self.look()
    def setSelection(self, *_): self.look()
    def removeSelection(self, *_): self.look()
    def clearSelection(self, *_): self.look()

    def look(self):
        try: d, name = selected(False, self.parts); self.bed.setEnabled(bool(d))
        except (RuntimeError, ReferenceError): Gui.Selection.removeObserver(self); return      # the form or its project was closed from outside
        self.bed.setText(f"Put {name} on the Bed" if d else "Put This Face on the Bed"); self.picked.setText(f"Selected: {name}." if d else name)

    # --- one part's note
    def path(self, i=None): return nf.note_path(self.doc.FileName, self.parts[self.shown if i is None else i][0].Label, len(self.parts) == 1)

    def load(self):
        printnote = where.chain().pn
        self.busy = True; self.old = printnote.load(self.path()) if os.path.isfile(self.path()) else {}; f = nf.form(self.old); self.auto_why = ""
        self.top.setCurrentIndex([k for k, _ in self.tops].index(f["top"])); self.slopes.setChecked(f["slopes"]); self.up.setText(f["up"]); self.why.setText(f["why_up"]); self.loads.fill(f["loads"]); self.fits.fill(f["fits"]); self.loads_none.setText(f["loads_none"]); self.fits_none.setText(f["fits_none"])
        o = self.parts[self.shown][0]; own = where.chain().tr.look(o, self.old, self.profile); self.tris = where.orient().triangles(own["shape"] if own else o.Shape); self.found = where.orient().rank(self.tris, **self.how()); self.drawn = None; self.busy = False
        if not f["up"] and self.found: self.set_up(self.found[0]["up"])
        else: self.changed()

    def how(self): return dict(loads=self.stretches(), overhang_deg=float(self.profile["teardrop"]["overhang_deg"]), bed=self.profile.get("bed_mm"), high=self.profile.get("height_mm"))
    def stretches(self): return [d for d in (nf._vector(r[1]) for r in self.loads.rows()) if d and any(d)]
    def switch(self, i): nf.save(self.path(), self.note()); self.shown = i; self.load()

    def note(self):
        return nf.build(dict(top=self.tops[self.top.currentIndex()][0], slopes=self.slopes.isChecked(), up=self.up.text(), why_up=self.why.text(), loads=self.loads.rows(), loads_none=self.loads_none.text(),
                             fits=self.fits.rows(), fits_none=self.fits_none.text()), self.old)

    # --- the direction
    def set_up(self, up): self.up.setText(nf.vector_text(nf._clean(up)))
    def choose(self, i):
        if i < len(self.found): self.set_up(self.found[i]["up"])

    def on_bed(self):
        d, name = selected(False, self.parts)
        if d: self.set_up(nf.up_from_face(d)); self.picked.setText(f"{name} is on the bed.")
        else: self.picked.setText(name)

    def pick_load(self, e):
        d, name = selected(True, self.parts)
        if d: e.setText(nf.vector_text(nf._clean(d)))
        else: self.picked.setText(name); self.state.setText("Click a flat face or a straight edge on the model first. A face means the load pulls straight out of it. An edge means it pulls along the edge.")

    def changed(self):
        if self.busy: return
        for rows, *none in ((self.loads, self.loads_why, self.loads_none), (self.fits, self.fits_why, self.fits_none)):
            for w in none: w.setVisible(not rows.cards)
        printnote = where.chain().pn
        self.busy = True; o = where.orient(); up = printnote._vec(nf._vector(self.up.text()) or ()); loads = self.stretches()
        self.found = o.order([dict(m, across=o.crossing(loads, m["up"])) for m in self.found]); same = lambda a, b: sum(x * y for x, y in zip(a, b)) > 0.9999
        at = next((i for i, m in enumerate(self.found) if up and same(m["up"], up)), None)
        self.choice.clear(); self.choice.addItems([("Suggested: " if i == 0 else f"Position {i + 1}: ") + nf.up_words(m["up"]) for i, m in enumerate(self.found)])
        if at is None: self.choice.addItem("Your own: " + nf.up_words(up) if up else "Not chosen yet"); at = len(self.found)
        self.choice.setCurrentIndex(at); m = None
        if up:
            m = dict(self.found[at], across=o.crossing(loads, up)) if at < len(self.found) else o.measure(self.tris, up, **self.how())
            if up != self.drawn: self.layers.show(self.tris, up, self.profile.get("bed_mm")); self.layers.look(self.tris, up); self.drawn = up
        else: self.layers.clear(); self.drawn = None
        self.facts.setText(nf.facts(m, self.found[0] if self.found else None, loads) if m else "")
        if m and self.why.text() in ("", self.auto_why): self.auto_why = o.why(m, loads); self.why.setText(self.auto_why);
        p = printnote.problems(self.note()); big = o.too_big(self.found, m, self.profile.get("height_mm")) if m else ""; self.state.setText((nf.position(big) + "\n" if big else "") + ("These entries are still missing:\n" + "\n".join("• " + nf.gap(x)[2] for x in p) if p else "Everything is filled in.")); self.busy = False

    def accept(self): nf.save(self.path(), self.note()); return self._close(self.back or (lambda: swap(lambda: CheckPanel(self.doc))))
    def reject(self): return self._close(self.back)
    def _close(self, then):
        self.done(); Gui.Control.closeDialog()
        if then: then()
        return True

    def done(self):
        Gui.Selection.removeObserver(self); self.layers.clear()

    def getStandardButtons(self): return W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel
