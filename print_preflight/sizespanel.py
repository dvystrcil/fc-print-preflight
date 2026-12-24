"""The Printed sizes panel: the printer's own sizes (printnote.sizes) in a spreadsheet of the project, for sketches to use."""
import os
import re

import FreeCADGui as Gui
from PySide import QtWidgets as W

from . import noteform as nf, where

NAME = "Printed"


def sheet(doc):
    """the project's sheet of printed sizes, or None"""
    return next((o for o in doc.Objects if o.TypeId == "Spreadsheet::Sheet" and o.Name.startswith(NAME) and o.getCellFromAlias("LAYER")), None)


def behind(sh, sizes):
    """the names whose size in the sheet isn't the printer's"""
    return [k for k, v in sizes.items() if not sh.getCellFromAlias(k) or not isinstance(sh.get(k), (int, float)) or abs(sh.get(k) - v) > 1e-6]


def put(doc, sizes):
    """add the sheet, or bring its sizes up to the printer's. Every other cell stays. One step to undo"""
    doc.openTransaction("Printed sizes")
    try:
        sh = sheet(doc) or doc.addObject("Spreadsheet::Sheet", NAME); row = max([int(re.sub(r"\D", "", c)) for c in sh.getUsedCells()] or [0])
        for k, v, what in nf.size_rows(sizes):
            cell = sh.getCellFromAlias(k)
            if not cell: row += 1; cell = f"B{row}"; sh.set(f"A{row}", k); sh.set(f"C{row}", what); sh.set(cell, f"{v:g}"); sh.setAlias(cell, k)
            else: sh.set(cell, f"{v:g}")
        doc.recompute(); doc.commitTransaction()
    except Exception: doc.abortTransaction(); raise
    return sh


class SizesPanel:
    def __init__(self, doc):
        self.doc = doc; self.form = W.QWidget(); self.form.setWindowTitle("Printed sizes"); v = W.QVBoxLayout(self.form)
        def text(): l = W.QLabel(); l.setWordWrap(True); l.setMinimumWidth(60); v.addWidget(l); return l
        text().setText("Sizes this printer lays down exactly. Use them in a sketch, and the walls come out as whole lines."); self.rows = text()
        self.b = W.QPushButton(); self.b.clicked.connect(lambda *_: self.add()); v.addWidget(self.b); self.state = text(); self.printer = text(); v.addStretch(); self.look()

    def look(self):
        p = where.profile(); self.sizes = where.chain().pn.sizes(where.chain().rc.load(p)); self.printer.setText(f"Printer settings: {os.path.basename(p)}. To change them: Print check, then Printer..."); self.printer.setToolTip(p)
        self.rows.setText("<table cellspacing=4>" + "".join(f"<tr><td><b>{k}</b></td><td>{v:g} mm</td><td>{what}</td></tr>" for k, v, what in nf.size_rows(self.sizes)) + "</table>")
        sh = sheet(self.doc); old = behind(sh, self.sizes) if sh else []; self.b.setText("Update the project" if sh else "Add them to the project"); self.b.setEnabled(not sh or bool(old))
        self.state.setText("The project doesn't have them yet." if not sh else f"In the project, but not up to date: {', '.join(old)}." if old else
                           f"They are in the project's {sh.Label} sheet. In a sketch dimension, click the f(x) button and type {sh.Name}.WALL4. They have no unit: write {sh.Name}.WALL4 + 1, not + 1 mm.")

    def add(self): put(self.doc, self.sizes); self.look()
    def reject(self): Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
